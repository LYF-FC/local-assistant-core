"""Spec 140: the plan, reminder and dose routes on SQLite through the real app and real login (synthetic values)."""

import json
import uuid
from datetime import timedelta

from sqlalchemy import select
from test_care_journal import (  # noqa: F401
    PEOPLE,
    Actor,
    clock,
    confirm,
    count,
    void_body,
    world,
)

from app import care_reminders, identity
from app.models import (
    AuditEvent,
    CareEntry,
    CareEntryRevision,
    CareMedicinePlan,
    CareReminderMark,
)

# The clock of ``world`` starts on 22 December 2026 at 16:00 in Paris.
SYRUP = {
    "kind": "medicine",
    "name": "synthetic-syrup",
    "amount": "2.5",
    "unit": "mL",
    "when": "times",
    "times": ["17:00", "23:30"],
    "starts_on": "2026-12-22",
    "ends_on": "2026-12-24",
}
VITAMIN = {"kind": "vitamin", "name": "Vitamin D", "when": "daily", "starts_on": "2026-12-01"}
CHECKED = {"source": "leaflet", "min_interval_min": 360}


def later(world, **delta):  # noqa: F811
    """Both parents signed in again after some time: a session ends after 30 idle minutes."""
    world.clock.advance(**delta)
    return Actor("parent-a"), Actor("parent-b")


def write(actor, world, content, plan_id=None, expected=0, active=True, **extra):  # noqa: F811
    body = {
        "journal_id": world.ids["main"],
        "plan_id": plan_id or str(uuid.uuid4()),
        "expected_revision": expected,
        "active": active,
        "content": content,
        **extra,
    }
    return actor.post("/plans", body)


def seen(actor, world, journal="main"):  # noqa: F811
    response = actor.post("/reminders", {"journal_id": world.ids[journal]})
    assert response.status_code == 200, response.text
    return response.json()


def states(actor, world):  # noqa: F811
    return {(r["day"], r["slot"]): r["status"] for r in seen(actor, world)["reminders"]}


def mark(actor, world, subject_id, day, slot, action="cleared", expected=1, subject="plan"):  # noqa: F811
    return actor.post(
        "/reminders/mark",
        {
            "journal_id": world.ids["main"],
            "subject": subject,
            "subject_id": subject_id,
            "day": day,
            "slot": slot,
            "action": action,
            "expected_revision": expected,
        },
    )


def given(name="synthetic-syrup", at=None, **values):
    item = {"type": "medicine", "values": {"kind": "medicine", "name": name, **values}}
    if at:
        item["occurrence"] = {"precision": "exact", "at": at}
    return item


def test_both_parents_share_one_plan_and_its_reminders(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = write(a, world, SYRUP)
    assert (saved.status_code, saved.json()["revision"]) == (201, 1), saved.text
    body = seen(b, world)
    assert body == {**seen(a, world), "now": body["now"]}
    (plan,) = body["plans"]
    assert plan["content"] == SYRUP and plan["written_by"]["display_name"] == "Synthetic parent-a"
    assert plan["course"]["days_left"] == 2 and plan["course"]["total"] == 6
    assert plan["next"] is None and plan["checked"] is None
    assert states(b, world) == {("2026-12-22", "17:00"): "later", ("2026-12-22", "23:30"): "later"}
    a, b = later(world, hours=1, minutes=5)
    assert states(b, world)[("2026-12-22", "17:00")] == "due"


def test_a_given_dose_clears_the_reminder_for_both_and_voiding_it_brings_it_back(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, b = later(world, hours=1)
    linked = given(plan=plan_id, slot="2026-12-22 17:00")
    entry = confirm(b, world, [linked]).json()["entries"][0]
    shown = seen(a, world)
    assert shown["reminders"][0]["status"] == "given"
    assert shown["reminders"][0]["entry_ids"] == [entry["id"]]
    assert [e["actor"]["display_name"] for e in shown["entries"]] == ["Synthetic parent-b"]
    # The other parent pressing "Given" too is asked whether it is the same dose.
    world.clock.advance(minutes=1)
    again = confirm(a, world, [linked])
    assert again.status_code == 409 and again.json()["code"] == "decision_required"
    assert mark(a, world, plan_id, "2026-12-22", "17:00").json()["code"] == "already_given"
    assert b.post(f"/entries/{entry['id']}/void", void_body(world, 1)).status_code == 200
    assert states(a, world)[("2026-12-22", "17:00")] == "due"


def test_a_typed_dose_answers_the_one_reminder_near_it_and_otherwise_is_asked(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, _ = later(world, hours=1)
    confirm(a, world, [given()])
    assert states(a, world)[("2026-12-22", "17:00")] == "given"
    a, _ = later(world, hours=4, minutes=30)  # 21:30: near neither
    entry = confirm(a, world, [given()]).json()["entries"][0]
    (asked,) = seen(a, world)["unclear"]
    assert asked["entry_id"] == entry["id"]
    assert [c["slot"] for c in asked["choices"]] == ["2026-12-22 17:00", "2026-12-22 23:30"]
    answer = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "values": {"plan": plan_id, "slot": "extra"},
    }
    assert a.post(f"/entries/{entry['id']}/correct", answer).status_code == 200
    after = seen(a, world)
    assert after["unclear"] == [] and after["reminders"][1]["status"] == "later"


def test_clearing_hides_a_reminder_for_both_records_no_dose_and_can_be_undone(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    plan_id = write(a, world, {**VITAMIN}).json()["plan_id"]
    today = ("2026-12-22", "day")
    assert mark(b, world, plan_id, *today).status_code == 201
    assert mark(a, world, plan_id, *today).json() == {"action": "cleared", "replayed": True}
    shown = seen(a, world)["reminders"][-1]
    assert shown["status"] == "cleared"
    assert shown["cleared_by"]["display_name"] == "Synthetic parent-b"
    assert count(world, CareEntry) == 0 and count(world, CareReminderMark) == 1
    assert mark(a, world, plan_id, *today, "restored").status_code == 201
    assert states(b, world)[today] == "due"
    # A dose recorded after a clear is a dose, and says so.
    mark(a, world, plan_id, *today)
    confirm(b, world, [given("vitamin D")])
    assert states(a, world)[today] == "given"


def test_an_old_view_of_a_plan_can_neither_change_it_nor_clear_its_reminders(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    later = {**SYRUP, "times": ["18:00"]}
    assert write(b, world, later, plan_id, 1).status_code == 201
    assert write(b, world, later, plan_id, 1).json()["replayed"] is True
    stale = write(a, world, {**SYRUP, "ends_on": "2026-12-30"}, plan_id, 1)
    assert (stale.status_code, stale.json()["code"]) == (409, "plan_changed")
    assert mark(a, world, plan_id, "2026-12-22", "17:00").json()["code"] == "reminder_changed"
    assert mark(a, world, plan_id, "2026-12-22", "17:00", expected=2).status_code == 409
    assert mark(a, world, plan_id, "2026-12-25", "18:00", expected=2).status_code == 409
    assert write(a, world, later, plan_id, 2).status_code == 422  # nothing changed
    assert write(a, world, later, plan_id, 2, active=False).status_code == 201
    assert seen(b, world)["reminders"] == []
    history = a.post("/plans/history", {"journal_id": world.ids["main"], "plan_id": plan_id})
    assert [(v["revision"], v["active"]) for v in history.json()["versions"]] == [
        (1, True),
        (2, True),
        (3, False),
    ]


def test_the_next_possible_time_follows_both_parents_and_every_correction(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    needed = {
        "kind": "medicine",
        "name": "Doliprane",
        "when": "needed",
        "starts_on": "2026-12-22",
        "instruction": CHECKED,
    }
    assert write(a, world, needed, instruction_checked=True).status_code == 201

    def next_time():
        return seen(a, world)["plans"][0]["next"]

    assert next_time() == {"state": "no_dose"}
    assert seen(a, world)["plans"][0]["checked"]["on"] == "2026-12-22"
    confirm(a, world, [given("Doliprane", "2026-12-22T09:30:00Z")])
    assert (next_time()["state"], next_time()["at"]) == ("waiting", "2026-12-22T15:30:00Z")
    entry = confirm(b, world, [given("Efferalgan", "2026-12-22T14:00:00Z")]).json()["entries"][0]
    assert next_time()["at"] == "2026-12-22T20:00:00Z"
    body = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "occurrence": {"precision": "exact", "at": "2026-12-22T14:30:00Z"},
    }
    assert b.post(f"/entries/{entry['id']}/correct", body).status_code == 200
    assert next_time()["at"] == "2026-12-22T20:30:00Z"
    assert b.post(f"/entries/{entry['id']}/void", void_body(world, 2)).status_code == 200
    assert next_time()["at"] == "2026-12-22T15:30:00Z"
    # A recent dose without a name: no time, and the entry to look at.
    world.clock.advance(minutes=1)
    unnamed = {"type": "medicine", "occurrence": {"precision": "unknown"}, "values": {}}
    saved = confirm(b, world, [unnamed]).json()["entries"][0]
    assert next_time() == {"state": "unclear", "entry_ids": [saved["id"]]}


def test_an_instruction_is_refused_until_a_parent_says_it_was_checked(world):  # noqa: F811
    """Not only the page asks: without the parent's statement the server saves nothing and shows no time."""
    a, b = world.actor("parent-a"), world.actor("parent-b")
    body = {**SYRUP, "name": "Doliprane", "instruction": CHECKED}
    plan_id = str(uuid.uuid4())
    for extra in ({}, {"instruction_checked": False}):
        refused = write(a, world, body, plan_id, **extra)
        assert (refused.status_code, refused.json()["code"]) == (422, "instruction_not_checked")
    assert write(a, world, body, plan_id, instruction_checked="yes").status_code == 422
    assert count(world, CareMedicinePlan) == 0 and seen(a, world)["plans"] == []
    assert write(a, world, body, plan_id, instruction_checked=True).status_code == 201

    revision = 1
    for change in (
        {"name": "Efferalgan"},
        {"amount": "5"},
        {"unit": "mg"},
        {"instruction": {**CHECKED, "min_interval_min": 240}},
    ):
        refused = write(b, world, {**body, **change}, plan_id, revision)
        assert (refused.status_code, refused.json()["code"]) == (422, "instruction_not_checked")
    (plan,) = seen(b, world)["plans"]
    assert plan["revision"] == 1 and plan["checked"]["by"]["display_name"] == "Synthetic parent-a"

    # A new schedule, a stop and a new start keep the check that was made.
    moved = {**body, "times": ["18:00"]}
    assert write(b, world, moved, plan_id, 1).status_code == 201
    assert write(b, world, moved, plan_id, 2, active=False).status_code == 201
    assert write(b, world, moved, plan_id, 3).status_code == 201
    assert seen(a, world)["plans"][0]["checked"]["by"]["display_name"] == "Synthetic parent-a"
    changed = {**moved, "amount": "5"}
    assert write(b, world, changed, plan_id, 4, instruction_checked=True).status_code == 201
    assert seen(a, world)["plans"][0]["checked"]["by"]["display_name"] == "Synthetic parent-b"
    # Without an instruction there is nothing to check.
    plain = {k: v for k, v in changed.items() if k != "instruction"}
    assert write(b, world, plain, plan_id, 5).status_code == 201
    assert seen(a, world)["plans"][0]["checked"] is None


def test_a_change_of_product_or_amount_leaves_the_reminders_already_due_as_they_were(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, b = later(world, hours=1, minutes=10)  # 17:10
    confirm(a, world, [given(plan=plan_id, slot="2026-12-22 17:00", amount="2.5", unit="ml")])
    changed = {**SYRUP, "name": "synthetic-drops", "amount": "4", "unit": "drops"}
    assert write(b, world, changed, plan_id, 1).status_code == 201
    first, second = seen(a, world)["reminders"]
    assert (first["status"], first["name"], first["amount"], first["unit"]) == (
        "given",
        "synthetic-syrup",
        "2.5",
        "mL",
    )
    assert (second["name"], second["amount"], second["unit"]) == ("synthetic-drops", "4", "drops")
    # The dose history of the plan keeps the doses of the product it named before.
    span = {"first": "2026-12-22", "last": "2026-12-22", "plan_id": plan_id}
    body = a.post("/doses", {"journal_id": world.ids["main"], **span}).json()
    assert [e["values"]["name"] for e in body["given"]] == ["synthetic-syrup"]


def test_a_later_change_of_product_does_not_turn_an_earlier_dose_into_an_answer(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, _ = later(world, hours=1, minutes=5)  # 17:05
    link = {"plan": plan_id, "slot": "2026-12-22 17:00"}
    entry = confirm(a, world, [given("synthetic-drops", **link)]).json()["entries"][0]
    evening = ("2026-12-22", "17:00")
    assert states(a, world)[evening] == "due"
    world.clock.advance(minutes=5)
    drops = {**SYRUP, "name": "synthetic-drops"}
    assert write(a, world, drops, plan_id, 1).status_code == 201
    assert states(a, world)[evening] == "due"
    # Editing something else in the entry is no new link. Linking it again is.
    path = f"/entries/{entry['id']}/correct"

    def edit(revision, **change):
        world.clock.advance(minutes=1)
        body = {"journal_id": world.ids["main"], "expected_revision": revision, **change}
        assert a.post(path, body).status_code == 200
        return states(a, world)[evening]

    assert edit(1, note="synthetic note") == "due"
    assert edit(2, values={"amount": "3", "unit": "ml"}) == "due"
    assert edit(3, values={**link, "slot": "extra"}) == "due"
    assert edit(4, values=link) == "given"
    assert edit(5, note="another synthetic note") == "given"
    # Without a link it is asked, and the parent's answer after the change counts.
    void = a.post(f"/entries/{entry['id']}/void", void_body(world, 6))
    assert void.status_code == 200
    typed = confirm(a, world, [given("synthetic-drops", "2026-12-22T16:05:00Z")])
    (asked,) = seen(a, world)["unclear"]
    assert asked["entry_id"] == typed.json()["entries"][0]["id"]
    assert states(a, world)[evening] == "due"
    answer = {"journal_id": world.ids["main"], "expected_revision": 1, "values": link}
    assert a.post(f"/entries/{asked['entry_id']}/correct", answer).status_code == 200
    assert states(a, world)[evening] == "given"


def test_a_link_changed_while_the_list_is_read_lends_no_newer_time(world):  # noqa: F811
    """The list reads the entries first and their history after. A change saved in between belongs to the next read."""
    a = world.actor("parent-a")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, _ = later(world, hours=1, minutes=5)
    link = {"plan": plan_id, "slot": "2026-12-22 17:00"}
    entry = confirm(a, world, [given(**link)]).json()["entries"][0]
    journal = uuid.UUID(world.ids["main"])
    with world.store() as db:
        now = identity.now_utc()
        rows = list(care_reminders.recent_doses(db, journal, now, now.date()).values())
        db.expunge_all()
    ((_, read),) = rows
    for revision, slot in ((1, "extra"), (2, link["slot"])):
        world.clock.advance(minutes=1)
        body = {"journal_id": world.ids["main"], "expected_revision": revision}
        change = {**body, "values": {**link, "slot": slot}}
        assert a.post(f"/entries/{entry['id']}/correct", change).status_code == 200
        with world.store() as db:
            (dose,) = care_reminders.as_doses(db, journal, rows)
        assert (dose.slot, dose.linked_at) == (link["slot"], identity.aware(read.revised_at))
    with world.store() as db:
        fresh = list(care_reminders.recent_doses(db, journal, now, now.date()).values())
        (dose,) = care_reminders.as_doses(db, journal, fresh)
    assert dose.linked_at == identity.aware(read.revised_at) + timedelta(minutes=2)


def test_an_imported_dose_answers_no_reminder_but_still_delays_the_next_time(world):  # noqa: F811
    a = world.actor("parent-a")
    body = {**SYRUP, "instruction": CHECKED}
    assert write(a, world, body, instruction_checked=True).status_code == 201
    a, _ = later(world, hours=1, minutes=5)
    entry = confirm(a, world, [given(at="2026-12-22T16:00:00Z")]).json()["entries"][0]
    assert states(a, world)[("2026-12-22", "17:00")] == "given"
    with world.store.begin() as db:
        for rev in db.scalars(select(CareEntryRevision)):
            rev.snapshot = {**rev.snapshot, "provenance": {"kind": "note_import"}}
    for step in ("imported", "corrected"):
        shown = seen(a, world)
        assert (shown["reminders"][0]["status"], shown["unclear"]) == ("due", []), step
        assert shown["plans"][0]["next"]["at"] == "2026-12-22T22:00:00Z"
        fix = {"journal_id": world.ids["main"], "expected_revision": 1, "note": "synthetic note"}
        if step == "imported":
            assert a.post(f"/entries/{entry['id']}/correct", fix).status_code == 200


def test_an_open_reminder_that_was_due_before_the_change_keeps_its_own_amount(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, SYRUP).json()["plan_id"]
    a, _ = later(world, hours=1, minutes=10)
    assert write(a, world, {**SYRUP, "amount": "5"}, plan_id, 1).status_code == 201
    first, second = seen(a, world)["reminders"]
    assert (first["status"], first["amount"], first["revision"]) == ("due", "2.5", 2)
    assert second["amount"] == "5"
    mark(a, world, plan_id, "2026-12-22", "17:00", expected=2)
    # Moved away and still cleared: it is shown as cleared, under the name it had.
    moved = {**SYRUP, "name": "synthetic-drops", "times": ["23:30"]}
    assert write(a, world, moved, plan_id, 2).status_code == 201
    first = seen(a, world)["reminders"][0]
    assert (first["slot"], first["status"], first["name"]) == (
        "17:00",
        "cleared",
        "synthetic-syrup",
    )
    span = {"first": "2026-12-22", "last": "2026-12-22", "plan_id": plan_id}
    body = a.post("/doses", {"journal_id": world.ids["main"], **span}).json()
    assert [c["name"] for c in body["cleared"]] == ["synthetic-syrup"]


def test_a_late_reminder_is_answered_after_midnight_and_otherwise_stays_not_recorded(world):  # noqa: F811
    a = world.actor("parent-a")
    write(a, world, SYRUP)
    a, _ = later(world, hours=8, minutes=15)  # 00:15 on 23 December
    late = ("2026-12-22", "23:30")
    assert states(a, world)[late] == "not_recorded"
    confirm(a, world, [given()])
    assert states(a, world)[late] == "given"
    assert states(a, world)[("2026-12-22", "17:00")] == "not_recorded"


def test_a_planned_vaccine_is_listed_two_weeks_before_and_can_be_cleared(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    soon, later = [
        {
            "type": "vaccine",
            "values": {"name": name, "status": "planned"},
            "occurrence": {"precision": "date_only", "on": on},
        }
        for name, on in (("synthetic-soon", "2027-01-05"), ("synthetic-later", "2027-01-06"))
    ]
    entry = confirm(a, world, [soon, later]).json()["entries"][0]
    (due,) = seen(b, world)["vaccines"]
    assert (due["entry_id"], due["day"], due["status"]) == (entry["id"], "2027-01-05", "due")
    cleared = mark(b, world, entry["id"], "2027-01-05", "day", subject="vaccine")
    assert cleared.status_code == 201, cleared.text
    assert seen(a, world)["vaccines"][0]["status"] == "cleared"
    assert mark(b, world, entry["id"], "2027-01-06", "day", subject="vaccine").status_code == 409
    fix = {"journal_id": world.ids["main"], "expected_revision": 1}
    done = {
        "values": {"status": "given"},
        "occurrence": {"precision": "date_only", "on": "2026-12-22"},
    }
    assert a.post(f"/entries/{entry['id']}/correct", {**fix, **done}).status_code == 200
    assert seen(b, world)["vaccines"] == []


def test_the_dose_history_is_filtered_by_plan_and_dates(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, VITAMIN).json()["plan_id"]
    confirm(
        a,
        world,
        [
            given("Vitamine D", "2026-12-20T08:00:00Z"),
            given("synthetic-other", "2026-12-20T08:00:00Z"),
            given("vitamin D", "2026-12-10T08:00:00Z"),
        ],
    )
    mark(a, world, plan_id, "2026-12-22", "day")
    span = {"journal_id": world.ids["main"], "first": "2026-12-15", "last": "2026-12-22"}
    body = a.post("/doses", {**span, "plan_id": plan_id}).json()
    assert [e["values"]["name"] for e in body["given"]] == ["Vitamine D"]
    assert [(c["name"], c["day"], c["slot"]) for c in body["cleared"]] == [
        ("Vitamin D", "2026-12-22", "day")
    ]
    assert len(a.post("/doses", span).json()["given"]) == 2
    assert a.post("/doses", {**span, "last": "2026-12-01"}).status_code == 422
    assert a.post("/doses", {**span, "plan_id": str(uuid.uuid4())}).status_code == 404


def test_everyone_else_is_refused_every_reminder_route(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, VITAMIN).json()["plan_id"]
    journal = {"journal_id": world.ids["main"]}
    calls = {
        "/reminders": journal,
        "/plans/history": {**journal, "plan_id": plan_id},
        "/doses": {**journal, "first": "2026-12-01", "last": "2026-12-22"},
        "/plans": {
            **journal,
            "plan_id": plan_id,
            "expected_revision": 1,
            "active": False,
            "content": VITAMIN,
        },
        "/reminders/mark": {
            **journal,
            "subject": "plan",
            "subject_id": plan_id,
            "day": "2026-12-22",
            "slot": "day",
            "action": "cleared",
            "expected_revision": 1,
        },
    }
    for slug in set(PEOPLE) - {"parent-a", "parent-b", "parent-r"}:
        for path, body in calls.items():
            refused = world.actor(slug).post(path, body)
            assert (refused.status_code, refused.json()) == (403, {"detail": "Access denied"}), path
    # A parent of the main journal reaches nothing of it through another journal's id.
    other = {**calls["/plans/history"], "journal_id": world.ids["other"]}
    assert a.post("/plans/history", other).status_code == 403
    assert world.actor("parent-x").post("/plans/history", other).status_code == 404
    assert count(world, CareMedicinePlan) == 1 and count(world, CareReminderMark) == 0


def test_the_export_holds_plans_and_marks_and_the_audit_names_no_medicine(world):  # noqa: F811
    a = world.actor("parent-a")
    plan_id = write(a, world, {**VITAMIN, "name": "synthetic-secret"}).json()["plan_id"]
    mark(a, world, plan_id, "2026-12-22", "day")
    seen(a, world)
    document = a.post("/export", {"journal_id": world.ids["main"]}).json()
    assert document["medicine_plans"][0]["content"]["name"] == "synthetic-secret"
    assert document["reminder_marks"][0]["subject_id"] == plan_id
    with world.store() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))).all()
        assert {"care.plan_written", "care.reminder_marked"} <= {r.event_type for r in rows}
        assert "synthetic-secret" not in json.dumps(
            [[r.before_json, r.after_json, r.metadata_json] for r in rows]
        )
