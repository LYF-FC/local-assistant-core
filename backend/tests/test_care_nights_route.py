"""Spec 141: the night route on SQLite through the real app and real login (synthetic values)."""

import json
import uuid

from sqlalchemy import select
from test_care_journal import PEOPLE, clock, confirm, count, void_body, world  # noqa: F401

from app.models import AuditEvent, CareEntry, CareEntryRevision

# The clock of ``world`` starts on 22 December 2026 at 16:00 in Paris.
ONSET = "2026-12-21T19:30:00Z"  # 20:30 in Paris
WAKE = "2026-12-22T06:00:00Z"


def sleep(at, **values):
    return {
        "type": "sleep",
        "occurrence": {"precision": "exact", "at": at},
        "values": values,
    }


def nights(actor, world):  # noqa: F811
    response = actor.post("/nights", {"journal_id": world.ids["main"]})
    assert response.status_code == 200, response.text
    return response.json()


def test_one_parent_logs_the_evening_and_the_other_the_morning(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    first = sleep(ONSET, phase="started", part="night")
    assert confirm(a, world, [first]).status_code == 201
    world.clock.advance(minutes=1)
    last = sleep(WAKE, phase="ended", part="night")
    awake = sleep("2026-12-22T01:00:00Z", duration_min=40, part="waking")
    assert confirm(b, world, [last, awake]).status_code == 201
    body = nights(a, world)
    (night,) = body["nights"]
    assert {k: night[k] for k in ("wake_date", "span_min", "awake_min", "wakings")} == {
        "wake_date": "2026-12-22",
        "span_min": 630,
        "awake_min": 40,
        "wakings": 1,
    }
    assert (night["start"], night["midpoint"], night["end"]) == (
        ONSET,
        "2026-12-22T00:45:00Z",
        WAKE,
    )
    assert body["to_check"] == [] and body["asleep_since"] is None
    assert len(body["entries"]) == 3 and body == nights(b, world)
    # The other parent saying the same wake is asked about, as for any entry.
    world.clock.advance(minutes=1)
    assert confirm(a, world, [last]).json()["code"] == "decision_required"


def test_a_start_told_by_both_parents_is_one_night(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    ends = [sleep(ONSET, phase="started", part="night"), sleep(WAKE, phase="ended", part="night")]
    kept = confirm(a, world, ends).json()["entries"][0]
    world.clock.advance(minutes=1)
    again = sleep("2026-12-21T19:33:00Z", phase="started", part="night")
    again["duplicate_decision"] = {
        "decision": "different",
        "candidate_id": kept["id"],
        "candidate_revision": 1,
    }
    assert confirm(b, world, [again]).status_code == 201
    body = nights(a, world)
    (found,) = body["nights"]
    assert found["span_min"] == 630 and len(found["entry_ids"]) == len(body["entries"]) == 3
    assert body["to_check"] == []


def test_a_correction_and_a_void_change_the_night_at_once(world):  # noqa: F811
    a = world.actor("parent-a")
    ends = [sleep(ONSET, phase="started", part="night"), sleep(WAKE, phase="ended", part="night")]
    wake = confirm(a, world, ends).json()["entries"][1]
    fix = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "occurrence": {"precision": "exact", "at": "2026-12-22T06:30:00Z"},
    }
    assert a.post(f"/entries/{wake['id']}/correct", fix).status_code == 200
    assert nights(a, world)["nights"][0]["span_min"] == 660
    assert a.post(f"/entries/{wake['id']}/void", void_body(world, 2)).status_code == 200
    body = nights(a, world)
    assert body["nights"] == [] and [p["reason"] for p in body["to_check"]] == ["no_wake"]


def test_an_imported_night_is_never_typical_even_after_a_correction(world):  # noqa: F811
    """An import writes the source ``typed_entry`` too: only the first revision's provenance shows it."""
    a = world.actor("parent-a")
    ends = [sleep(ONSET, phase="started", part="night"), sleep(WAKE, phase="ended", part="night")]
    wake = confirm(a, world, ends).json()["entries"][1]
    assert nights(a, world)["trends"]["periods"][0]["nights"] == 1
    with world.store.begin() as db:
        for rev in db.scalars(select(CareEntryRevision)):
            rev.snapshot = {**rev.snapshot, "provenance": {"kind": "note_import"}}
    assert nights(a, world)["trends"]["periods"][0]["nights"] == 0
    fix = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "occurrence": {"precision": "exact", "at": "2026-12-22T06:30:00Z"},
    }
    assert a.post(f"/entries/{wake['id']}/correct", fix).status_code == 200
    assert nights(a, world)["trends"]["periods"][0]["nights"] == 0


def test_an_imported_night_that_overlaps_is_shown_and_the_typed_one_still_counts(world):  # noqa: F811
    a = world.actor("parent-a")
    ends = [sleep(ONSET, phase="started", part="night"), sleep(WAKE, phase="ended", part="night")]
    assert confirm(a, world, ends).status_code == 201
    old = sleep("2026-12-21T21:30:00Z", phase="slept", part="night", duration_min=600)
    saved = confirm(a, world, [old]).json()["entries"][0]
    with world.store.begin() as db:
        rev = db.scalars(
            select(CareEntryRevision).where(CareEntryRevision.entry_id == uuid.UUID(saved["id"]))
        ).one()
        rev.snapshot = {**rev.snapshot, "provenance": {"kind": "note_import"}}
    fix = {"journal_id": world.ids["main"], "expected_revision": 1, "values": {"duration_min": 590}}
    assert a.post(f"/entries/{saved['id']}/correct", fix).status_code == 200
    body = nights(a, world)
    assert body["nights"] == [] and "overlap" in {p["reason"] for p in body["to_check"]}
    assert body["trends"]["periods"][0]["nights"] == 1


def test_sleep_nobody_marked_makes_no_night(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [sleep(ONSET, phase="started"), sleep(WAKE, phase="ended")])
    body = nights(a, world)
    assert body["nights"] == [] and body["to_check"] == [] and body["entries"] == []
    assert [p["typical"] for p in body["trends"]["periods"]] == [None, None]


def test_everyone_else_is_refused(world):  # noqa: F811
    confirm(world.actor("parent-a"), world, [sleep(ONSET, phase="started", part="night")])
    for slug in set(PEOPLE) - {"parent-a", "parent-b", "parent-r"}:
        refused = world.actor(slug).post("/nights", {"journal_id": world.ids["main"]})
        assert (refused.status_code, refused.json()) == (403, {"detail": "Access denied"}), slug


def test_reading_the_nights_stores_nothing_and_the_audit_holds_no_time(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [sleep(ONSET, phase="started", part="night")])
    before = count(world, CareEntry)
    nights(a, world)
    assert count(world, CareEntry) == before
    with world.store() as db:
        rows = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "care.nights_read")
        ).all()
        assert len(rows) == 1
        assert ONSET[:10] not in json.dumps(
            [rows[0].before_json, rows[0].after_json, rows[0].metadata_json]
        )
