"""Spec 140: the plan, reminder and dose routes on SQLite through the real app and real login (synthetic values)."""

import json
import uuid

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

from app.models import AuditEvent, CareEntry, CareMedicinePlan, CareReminderMark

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


def write(actor, world, content, plan_id=None, expected=0, active=True):  # noqa: F811
    body = {
        "journal_id": world.ids["main"],
        "plan_id": plan_id or str(uuid.uuid4()),
        "expected_revision": expected,
        "active": active,
        "content": content,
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
    write(a, world, needed)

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
