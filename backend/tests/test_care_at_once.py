"""Spec 145: everyday entries saved without a tap, through the real application on SQLite (synthetic values)."""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from test_care_journal import clock, confirm, count, void_body, world  # noqa: F401

from app import care_journal, care_model
from app.config import settings
from app.models import AuditEvent, CareEntry

NOW = {"precision": "exact"}
WET = {"type": "diaper", "occurrence": NOW, "values": {"kind": "wet"}}


def at_once(actor, world, items, key=None, save_by=None, **more):
    body = {
        "journal_id": world.ids["main"],
        "submission_key": key or uuid.uuid4().hex,
        "items": items,
        "at_once": True,
        "save_by": save_by or care_journal.iso(world.clock.now + timedelta(seconds=30)),
        **more,
    }
    return actor.post("/confirm", body)


def draft(actor, world, text):
    body = {"journal_id": world.ids["main"], "text": text, "language": "en"}
    return actor.post("/draft", body).json()["proposals"]


def test_an_everyday_entry_is_saved_marked_and_can_be_undone(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    response = at_once(a, world, [WET])
    assert response.status_code == 201
    entry = response.json()["entries"][0]
    history = a.post(f"/entries/{entry['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert history["revisions"][0]["provenance"] == {"kind": "saved_at_once"}
    with world.store() as db:
        # It was typed by a parent: nothing may take it for an imported entry.
        assert (
            care_journal.imported_among(db, uuid.UUID(world.ids["main"]), [uuid.UUID(entry["id"])])
            == set()
        )
        row = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "care.entries_confirmed"))
        assert row.metadata_json["at_once"] is True
    undone = b.post(f"/entries/{entry['id']}/void", void_body(world, 1, "Undone"))
    assert undone.status_code == 200
    assert b.post(f"/entries/{entry['id']}/void", void_body(world, 1, "Undone")).status_code != 200
    timeline = a.post("/timeline", {"journal_id": world.ids["main"]}).json()
    assert timeline["entries"] == [] and len(timeline["voided"]) == 1


@pytest.mark.parametrize(
    "item",
    [
        {
            "type": "medicine",
            "occurrence": NOW,
            "values": {"kind": "medicine", "name": "synthetic", "amount": 1, "unit": "ml"},
        },
        {"type": "medicine", "occurrence": NOW, "values": {"kind": "vitamin", "name": "vitamin D"}},
        {"type": "temperature", "occurrence": NOW, "values": {"value": 38.2, "unit": "C"}},
        {"type": "symptom", "occurrence": NOW, "values": {"name": "cough"}},
        {"type": "vaccine", "occurrence": NOW, "values": {"name": "synthetic"}},
        {"type": "growth", "occurrence": NOW, "values": {"weight_g": 9000}},
        {"type": "appointment", "occurrence": NOW, "values": {"title": "synthetic"}},
        {"type": "observation", "occurrence": NOW, "values": {"text": "synthetic"}},
        {"type": "mood", "occurrence": NOW, "values": {"mood": "calm"}},
        {**WET, "occurrence": {"precision": "exact", "at": "2026-12-21T14:00:00Z"}},
        {**WET, "occurrence": {"precision": "date_only", "on": "2026-12-22"}},
        {**WET, "occurrence": {"precision": "unknown"}},
        {**WET, "note": "synthetic note"},
    ],
)
def test_everything_else_has_to_be_checked_and_nothing_is_saved(world, item):
    a = world.actor("parent-a")
    response = at_once(a, world, [WET, item])
    assert response.status_code == 422 and response.json()["code"] == "check_first"
    assert response.json()["index"] == 1 and count(world, CareEntry) == 0


def test_the_other_parents_event_is_asked_about_not_saved_twice(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    assert confirm(b, world, [WET]).status_code == 201
    (proposal,) = draft(a, world, "wet diaper")
    assert proposal["possible_duplicate"] and proposal["at_once"] is False
    assert at_once(a, world, [WET]).status_code == 409
    assert count(world, CareEntry) == 1


def test_a_lost_answer_does_not_save_twice(world):
    a, key = world.actor("parent-a"), uuid.uuid4().hex
    first = at_once(a, world, [WET], key)
    again = at_once(a, world, [WET], key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["replayed"] is True and count(world, CareEntry) == 1


def test_a_save_can_be_looked_up_by_its_key_and_only_by_who_made_it(world):
    a, b, key = world.actor("parent-a"), world.actor("parent-b"), uuid.uuid4().hex
    until = care_journal.iso(world.clock.now + timedelta(seconds=30))
    body = {"journal_id": world.ids["main"], "submission_key": key, "save_by": until}
    saved = at_once(a, world, [WET], key).json()
    found = a.post("/receipt", body)
    assert found.status_code == 200 and found.json()["entries"] == saved["entries"]
    assert found.json()["receipt"] == saved["receipt"] and count(world, CareEntry) == 1
    assert b.post("/receipt", body).json() == {"saved": False, "wait_seconds": 31}
    for slug in ("household", "admin", "parent-c", "parent-x"):
        assert world.actor(slug).post("/receipt", body).status_code == 403


@pytest.mark.parametrize(
    ("text", "ready"),
    [
        ("bottle 120 ml at 15:00", True),
        ("wet diaper", True),
        ("doliprane 2.5 ml at 15:00", False),
        ("temperature 38.2 C", False),
        ("bottle 120 ml at 23:00", False),
        ("bottle 800 ml", False),
        ("she refused her bottle", False),
    ],
)
def test_the_draft_says_what_may_be_saved_at_once(world, text, ready):
    (proposal,) = draft(world.actor("parent-a"), world, text)
    assert proposal["at_once"] is ready and "model_only" not in proposal


def test_a_number_only_the_model_read_waits_for_the_parent(world, monkeypatch):
    def relay(method, path, payload, limit, seconds):
        event = {
            "quote": payload["text"],
            "type": "feeding",
            "happened": "yes",
            "kind": "bottle",
            "amount": 120,
        }
        return {"model": "qwen4:synthetic", "events": [event], "seconds": 1}

    monkeypatch.setattr(settings, "childcare_model_enabled", True)
    monkeypatch.setattr(care_model, "ask", relay)
    a = world.actor("parent-a")
    (proposal,) = draft(a, world, "bottle of 120")
    assert proposal["status"] == "clear" and proposal["at_once"] is False
    (proposal,) = draft(a, world, "bottle 120 ml")
    assert proposal["at_once"] is True


def test_a_request_that_arrives_after_the_question_is_never_told_wrongly(world):
    """The page asks first, the save comes later: "not yet" while it can still be made, "not saved" only afterwards."""
    a, key = world.actor("parent-a"), uuid.uuid4().hex
    until = care_journal.iso(world.clock.now + timedelta(seconds=30))
    body = {"journal_id": world.ids["main"], "submission_key": key, "save_by": until}
    assert a.post("/receipt", body).json()["wait_seconds"] > 0
    assert at_once(a, world, [WET], key, until).status_code == 201  # the delayed request
    assert a.post("/receipt", body).json()["receipt"]["submission_key"] == key

    late = {**body, "submission_key": uuid.uuid4().hex}
    world.clock.advance(seconds=31)
    assert a.post("/receipt", late).json() == {"saved": False, "wait_seconds": 0}
    refused = at_once(a, world, [WET], late["submission_key"], until)
    assert refused.status_code == 422 and refused.json()["code"] == "too_late"
    assert a.post("/receipt", late).json() == {"saved": False, "wait_seconds": 0}
    assert count(world, CareEntry) == 1
    # A save that was done is still told, and repeated safely, long after.
    assert a.post("/receipt", body).json()["replayed"] is True
    assert at_once(a, world, [WET], key, until).status_code == 200


def test_the_end_comes_with_the_draft_and_cannot_be_moved_away(world):
    a = world.actor("parent-a")
    body = {"journal_id": world.ids["main"], "text": "wet diaper", "language": "en"}
    given = a.post("/draft", body).json()["save_by"]
    assert at_once(a, world, [WET], save_by=given).status_code == 201
    far = care_journal.iso(world.clock.now + timedelta(hours=1))
    assert at_once(a, world, [WET], save_by=far).json()["code"] == "too_late"
    open_ended = {
        "journal_id": world.ids["main"],
        "submission_key": uuid.uuid4().hex,
        "items": [WET],
    }
    assert a.post("/confirm", {**open_ended, "at_once": True}).status_code == 422
    assert a.post("/confirm", {**open_ended, "save_by": given}).status_code == 422


def test_only_members_can_save_at_once(world):
    for slug in ("household", "admin", "parent-c", "parent-x"):
        assert at_once(world.actor(slug), world, [WET]).status_code == 403
