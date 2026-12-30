"""Spec 136, slice B: a reviewed file into the journal, on SQLite through the real app and login (synthetic values)."""

import json
import uuid

import pytest
from sqlalchemy import select
from test_care_journal import PEOPLE, Actor, clock, confirm, count, world  # noqa: F401

from app.models import AuditEvent, CareConfirmationReceipt, CareEntry, CareEntryRevision

SOURCE = "a" * 64
# The clock of ``world`` starts on 22 December 2026 at 16:00 in Paris.
FILE = [
    {
        "ref": "L001-1",
        "line": 12,
        "type": "feeding",
        "occurrence": {"precision": "exact", "at": "2026-03-01T07:00:00Z"},
        "values": {"kind": "bottle", "amount_ml": 120},
    },
    {
        "ref": "L001-2",
        "line": 12,
        "type": "feeding",
        "occurrence": {"precision": "exact", "at": "2026-03-01T07:10:00Z"},
        "values": {"kind": "bottle", "amount_ml": 30},
        "note": "the rest of the bottle",
    },
    {
        "ref": "D2026-03-01",
        "type": "mood",
        "occurrence": {"precision": "date_only", "on": "2026-03-01"},
        "values": {"day_emoji": "\U0001f60a"},
    },
]


def send(actor, world, step, items=FILE, **extra):  # noqa: F811
    body = {"journal_id": world.ids["main"], "source_sha256": SOURCE, "items": items, **extra}
    if step == "confirm":
        body.setdefault("submission_key", uuid.uuid4().hex)
    return actor.post(f"/import/reviewed/{step}", body)


def test_a_check_writes_nothing_and_a_save_keeps_every_value(world):  # noqa: F811
    a = world.actor("parent-a")
    seen = send(a, world, "preview")
    assert seen.status_code == 200, seen.text
    assert seen.json()["counts"] == {
        "new": 3,
        "already_imported": 0,
        "changed": 0,
        "possible_duplicate": 0,
        "future": 0,
    }
    assert seen.json()["questions"] == [] and count(world, CareEntry) == 0
    done = send(a, world, "confirm")
    assert done.status_code == 201, done.text
    assert (done.json()["imported"], done.json()["already_imported"]) == (3, 0)
    day = a.post("/timeline", {"journal_id": world.ids["main"], "day": "2026-03-01"}).json()
    assert sorted(e["values"]["amount_ml"] for e in day["entries"]) == ["120", "30"]
    assert day["day_emoji"]["emoji"] == "\U0001f60a"
    second = next(e for e in day["entries"] if e["values"]["amount_ml"] == "30")
    assert second["note"] == "the rest of the bottle"
    history = a.post(f"/entries/{second['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert history["revisions"][0]["provenance"] == {
        "kind": "note_import",
        "paragraph": 12,
        "reading": "as_written",
    }


def test_the_same_file_twice_and_a_changed_one_write_nothing_more(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    assert send(a, world, "confirm", submission_key="same-key-1").status_code == 201
    again = send(a, world, "confirm", submission_key="same-key-1")
    assert again.status_code == 200 and again.json()["replayed"] is True
    forced = send(b, world, "confirm")
    assert (forced.status_code, forced.json()["already_imported"]) == (200, 3)
    changed = [{**FILE[0], "values": {"kind": "bottle", "amount_ml": 150}}, *FILE[1:]]
    counts = send(b, world, "preview", changed).json()["counts"]
    assert (counts["already_imported"], counts["changed"], counts["new"]) == (2, 1, 0)
    assert send(b, world, "confirm", changed).json()["imported"] == 0
    assert count(world, CareEntry) == 3 and count(world, CareConfirmationReceipt) == 1


def test_an_interrupted_import_carries_on_without_questions_about_itself(world):  # noqa: F811
    """The second feeding is ten minutes from the first, saved in an earlier batch of the same file."""
    a = world.actor("parent-a")
    assert send(a, world, "confirm", FILE[:1]).status_code == 201
    seen = send(a, world, "preview").json()
    assert seen["counts"]["new"] == 2 and seen["questions"] == []
    done = send(a, world, "confirm")
    assert done.status_code == 201 and done.json()["imported"] == 2


def test_another_note_with_the_same_references_is_checked_and_never_skipped(world):  # noqa: F811
    """The same content under another source is a question, and a reused reference is a new entry."""
    a, other = world.actor("parent-a"), {"source_sha256": "b" * 64}
    assert send(a, world, "confirm").status_code == 201
    seen = send(a, world, "preview", **other).json()
    assert seen["counts"]["already_imported"] == seen["counts"]["changed"] == 0
    assert seen["counts"]["possible_duplicate"] == 3
    assert [q["ref"] for q in seen["questions"]] == [i["ref"] for i in FILE]
    refused = send(a, world, "confirm", **other)
    assert (refused.status_code, refused.json()["code"]) == (409, "decision_required")
    assert count(world, CareEntry) == 3
    # The same reference for something else, far from every saved entry, is saved.
    moved = [{**FILE[0], "occurrence": {"precision": "exact", "at": "2026-04-01T07:00:00Z"}}]
    assert send(a, world, "preview", moved, **other).json()["counts"]["new"] == 1
    assert send(a, world, "confirm", moved, **other).json()["imported"] == 1
    assert count(world, CareEntry) == 4
    # An interrupted import of the second note carries on without questions about itself.
    near = {**FILE[1], "occurrence": {"precision": "exact", "at": "2026-04-01T07:10:00Z"}}
    both = send(a, world, "preview", [*moved, near], **other).json()
    assert (both["counts"]["already_imported"], both["counts"]["new"]) == (1, 1)
    assert send(a, world, "confirm", [*moved, near], **other).json()["imported"] == 1


def test_a_corrected_or_cancelled_import_is_not_written_again(world):  # noqa: F811
    a = world.actor("parent-a")
    first, second, _ = send(a, world, "confirm").json()["entries"]
    fix = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "values": {"kind": "bottle", "amount_ml": 90},
    }
    assert a.post(f"/entries/{first['id']}/correct", fix).status_code == 200
    void = {"journal_id": world.ids["main"], "expected_revision": 1, "reason": "wrong day"}
    assert a.post(f"/entries/{second['id']}/void", void).status_code == 200
    assert send(a, world, "confirm").json()["already_imported"] == 3
    assert count(world, CareEntry) == 3


def test_an_entry_typed_in_butler_is_asked_about_and_kept_apart_on_request(world):  # noqa: F811
    a = world.actor("parent-a")
    typed = {k: FILE[0][k] for k in ("type", "occurrence", "values")}
    assert confirm(a, world, [typed]).status_code == 201
    seen = send(a, world, "preview", FILE[:1]).json()
    (question,) = seen["questions"]
    assert (question["ref"], question["reason"]) == ("L001-1", "possible_duplicate")
    refused = send(a, world, "confirm", FILE[:1])
    assert refused.status_code == 409 and count(world, CareEntry) == 1
    answer = {
        "decision": "different",
        "candidate_id": question["candidate"]["id"],
        "candidate_revision": question["candidate"]["revision"],
    }
    kept = send(a, world, "confirm", [{**FILE[0], "duplicate_decision": answer}])
    assert kept.status_code == 201 and count(world, CareEntry) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"occurrence": {"precision": "exact"}},
        {"occurrence": {"precision": "unknown"}},
        {"values": {"kind": "bottle", "amount_ml": 120, "secret": "x"}},
        {"ref": "not a reference"},
        {"ref": None},
        {"line": 0},
        {"text": "the original line"},
    ],
)
def test_an_entry_that_is_not_complete_refuses_the_batch(world, change):  # noqa: F811
    a = world.actor("parent-a")
    items = [{**FILE[0], **change}, FILE[1]]
    assert send(a, world, "preview", items).status_code == 422
    assert send(a, world, "confirm", items).status_code == 422
    assert count(world, CareEntry) == 0


def test_batches_are_bounded_and_references_distinct(world):  # noqa: F811
    a = world.actor("parent-a")
    many = [{**FILE[0], "ref": f"L{i}"} for i in range(201)]
    assert send(a, world, "preview", many).status_code == 422
    assert send(a, world, "preview", [FILE[0], FILE[0]]).status_code == 422
    assert send(a, world, "preview", many[:200]).status_code == 200


def test_only_a_plan_may_lie_ahead(world):  # noqa: F811
    a = world.actor("parent-a")
    ahead = {**FILE[0], "occurrence": {"precision": "exact", "at": "2027-03-01T07:00:00Z"}}
    seen = send(a, world, "preview", [ahead]).json()
    assert seen["counts"]["future"] == 1 and seen["questions"][0]["reason"] == "future"
    assert send(a, world, "confirm", [ahead]).status_code == 422
    plan = {
        "ref": "L009-1",
        "line": 9,
        "type": "vaccine",
        "occurrence": {"precision": "date_only", "on": "2027-04-01"},
        "values": {"name": "Synthetic vaccine", "status": "planned"},
    }
    assert send(a, world, "confirm", [plan]).status_code == 201


def test_only_current_parent_members_can_check_or_save_a_reviewed_file(world):  # noqa: F811
    for slug in PEOPLE:
        if slug in {"parent-a", "parent-b", "parent-r"}:
            continue
        for step in ("preview", "confirm"):
            denied = send(world.actor(slug), world, step)
            assert denied.status_code == 403 and denied.json() == {"detail": "Access denied"}
    a = world.actor("parent-a")
    assert send(a, world, "preview").status_code == 200
    a.headers = {}
    assert send(a, world, "confirm").status_code == 403
    assert count(world, CareEntry) == 0


def test_the_audit_trail_holds_counts_and_never_contents(world):  # noqa: F811
    a = world.actor("parent-a")
    send(a, world, "preview")
    send(a, world, "confirm")
    with world.store() as db:
        found = db.scalars(
            select(AuditEvent).where(
                AuditEvent.event_type.in_(["care.import_previewed", "care.import_confirmed"])
            )
        ).all()
        trail = " ".join(f"{e.metadata_json} {e.before_json} {e.after_json}" for e in found)
        proofs = [s["provenance"] for s in db.scalars(select(CareEntryRevision.snapshot))]
    assert len(found) == 2 and len(proofs) == 3
    for private in ("rest of the bottle", "L001", SOURCE, "\U0001f60a"):
        assert private not in trail


def test_an_imported_dose_and_night_stay_history(world):  # noqa: F811
    """Specs 140 and 141: through the real import, a dose answers no reminder and a night is not typical."""
    a, journal = world.actor("parent-a"), {"journal_id": world.ids["main"]}
    plan = {
        "kind": "vitamin",
        "name": "synthetic-vitamin",
        "when": "daily",
        "starts_on": "2026-12-20",
    }
    body = {**journal, "plan_id": str(uuid.uuid4()), "expected_revision": 0, "active": True}
    assert a.post("/plans", {**body, "content": plan}).status_code == 201
    items = [
        {
            "ref": "L100-1",
            "line": 100,
            "type": "medicine",
            "occurrence": {"precision": "exact", "at": "2026-12-22T08:00:00Z"},
            "values": {"kind": "vitamin", "name": "synthetic-vitamin"},
        },
        {
            "ref": "L101-1",
            "line": 101,
            "type": "sleep",
            "occurrence": {"precision": "exact", "at": "2026-12-20T19:30:00Z"},
            "values": {"phase": "slept", "part": "night", "duration_min": 630},
        },
    ]
    saved = send(a, world, "confirm", items)
    assert saved.status_code == 201, saved.text
    seen = a.post("/reminders", journal).json()
    today = [r for r in seen["reminders"] if r["day"] == "2026-12-22"]
    assert [r["status"] for r in today] == ["due"] and seen["unclear"] == []
    nights = a.post("/nights", journal).json()
    assert [n["span_min"] for n in nights["nights"]] == [630]
    assert nights["trends"]["periods"][0]["nights"] == 0


def planned(ref, on):
    return {
        "ref": ref,
        "line": 1,
        "type": "vaccine",
        "occurrence": {"precision": "date_only", "on": on},
        "values": {"name": f"synthetic-{ref}", "status": "planned"},
    }


def vaccines_listed(actor, world):  # noqa: F811
    seen = actor.post("/reminders", {"journal_id": world.ids["main"]}).json()["vaccines"]
    return {v["entry_id"]: (v["day"], v["status"]) for v in seen}


def corrected(actor, world, entry, revision, **change):  # noqa: F811
    body = {"journal_id": world.ids["main"], "expected_revision": revision, **change}
    done = actor.post(f"/entries/{entry['id']}/correct", body)
    assert done.status_code == 200, done.text


def test_an_imported_vaccine_still_to_come_is_listed_and_a_past_plan_is_history(world):  # noqa: F811
    """The owner's decision of 30 December 2026. The clock says 22 December 2026."""
    a = world.actor("parent-a")
    days = {
        "past": "2026-12-21",
        "today": "2026-12-22",
        "in14": "2027-01-05",
        "in15": "2027-01-06",
        "far": "2027-04-01",
    }
    saved = send(a, world, "confirm", [planned(ref, on) for ref, on in days.items()])
    assert saved.status_code == 201, saved.text
    past, now, in14, _, _ = saved.json()["entries"]
    due = {now["id"]: (days["today"], "due"), in14["id"]: (days["in14"], "due")}
    assert vaccines_listed(a, world) == due
    # A correction of anything but the date changes nothing, and the past plan is still in the journal.
    corrected(a, world, past, 1, note="synthetic note")
    corrected(a, world, in14, 1, note="synthetic note")
    assert vaccines_listed(a, world) == due
    day = a.post("/timeline", {"journal_id": world.ids["main"], "day": days["past"]}).json()
    assert past["id"] in json.dumps(day)
    # Given: no longer listed.
    on = {"precision": "date_only", "on": days["today"]}
    corrected(a, world, in14, 2, values={"status": "given"}, occurrence=on)
    assert set(vaccines_listed(a, world)) == {now["id"]}


def test_a_past_plan_moved_to_another_past_day_stays_history_until_it_lies_ahead(world):  # noqa: F811
    a = world.actor("parent-a")
    (entry,) = send(a, world, "confirm", [planned("past", "2026-12-20")]).json()["entries"]
    world.clock.advance(days=6)  # 28 December
    a = Actor("parent-a")
    # The new day is after the import, but had passed when the parent wrote it.
    corrected(a, world, entry, 1, occurrence={"precision": "date_only", "on": "2026-12-24"})
    corrected(a, world, entry, 2, note="synthetic note")
    assert vaccines_listed(a, world) == {}
    corrected(a, world, entry, 3, occurrence={"precision": "date_only", "on": "2027-01-02"})
    corrected(a, world, entry, 4, note="another synthetic note")
    assert vaccines_listed(a, world) == {entry["id"]: ("2027-01-02", "due")}


def test_taking_given_back_does_not_revive_a_past_plan_but_a_new_date_does(world):  # noqa: F811
    a = world.actor("parent-a")
    (entry,) = send(a, world, "confirm", [planned("past", "2026-12-20")]).json()["entries"]
    on = {"precision": "date_only", "on": "2026-12-22"}
    corrected(a, world, entry, 1, values={"status": "given"}, occurrence=on)
    assert vaccines_listed(a, world) == {}
    corrected(a, world, entry, 2, values={"status": "planned"})
    assert vaccines_listed(a, world) == {}
    corrected(a, world, entry, 3, occurrence={"precision": "date_only", "on": "2026-12-29"})
    assert vaccines_listed(a, world) == {entry["id"]: ("2026-12-29", "due")}


def test_the_day_of_an_import_is_the_journals_own_day(world):  # noqa: F811
    """23:45 and 00:15 in Paris are one UTC day. A plan for 22 December is history only after midnight there."""
    world.clock.advance(hours=7, minutes=45)
    before = send(Actor("parent-a"), world, "confirm", [planned("before", "2026-12-22")])
    world.clock.advance(minutes=30)
    a = Actor("parent-a")
    after = send(a, world, "confirm", [planned("after", "2026-12-22")])
    assert before.status_code == after.status_code == 201, after.text
    (kept,) = before.json()["entries"]
    assert vaccines_listed(a, world) == {kept["id"]: ("2026-12-22", "due")}
