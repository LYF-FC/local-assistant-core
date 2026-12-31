"""Spec 146 through the real application on SQLite (synthetic values)."""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import uuid

import pytest
from sqlalchemy import select
from test_care_journal import clock, confirm, count, void_body, world  # noqa: F401

from app import care_model
from app.config import settings
from app.models import AuditEvent, CareEntryRevision

# The clock of ``world`` starts on 22 December 2026 at 16:00 in Paris.
MILK = {
    "type": "feeding",
    "occurrence": {"precision": "exact", "at": "2026-12-22T14:50:00Z"},
    "values": {"kind": "bottle", "amount_ml": 180},
}
DOSE = {
    "type": "medicine",
    "occurrence": {"precision": "exact", "at": "2026-12-22T14:40:00Z"},
    "values": {"kind": "medicine", "name": "Doliprane", "amount": 2.5, "unit": "ml"},
}


def say(actor, world, text, **more):
    body = {"journal_id": world.ids["main"], "text": text, "language": "en", **more}
    response = actor.post("/draft", body)
    assert response.status_code == 200, response.text
    return response.json()


def save(actor, world, item):
    response = confirm(actor, world, [item])
    assert response.status_code == 201, response.text
    return response.json()["entries"][0]


def test_a_spoken_correction_is_shown_first_and_changes_only_after_the_parent_confirms(world):
    a = world.actor("parent-a")
    entry = save(a, world, MILK)
    body = say(a, world, "No, it was 150")
    (option,) = body["change"]["options"]
    assert body["proposals"] == [] and body["change"]["action"] == "correct"
    assert (
        option["entry"]["values"]["amount_ml"] == "180" and option["values"]["amount_ml"] == "150"
    )
    assert option["occurrence"] is None and body["change"]["text"] == "Change this entry?"
    assert count(world, CareEntryRevision) == 1
    path = f"/entries/{entry['id']}/correct"
    change = {
        "journal_id": world.ids["main"],
        "expected_revision": option["entry"]["revision"],
        "values": option["values"],
    }
    assert a.post(path, change).json()["values"]["amount_ml"] == "150"
    # The other parent's older page cannot apply the same correction to what it no longer is.
    assert world.actor("parent-b").post(path, change).status_code == 409
    with world.store() as db:
        (row,) = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "care.change_proposed")
        )
    assert row.metadata_json == {"entry_ids": [entry["id"]], "action": "correct"}


def test_it_was_never_means_the_other_parents_save_or_an_older_one(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    save(b, world, MILK)
    assert say(a, world, "no, it was 150")["change"]["options"] == []
    assert len(say(b, world, "no, it was 150")["change"]["options"]) == 1
    world.clock.advance(minutes=11)
    told = say(b, world, "no, it was 150")["change"]
    assert told["options"] == [] and "Say which entry" in told["text"]
    # Named, it can be anyone's.
    assert len(say(a, world, "the last bottle was 150")["change"]["options"]) == 1


def test_a_corrected_dose_repeats_the_question_about_another_dose(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    first = save(
        b, world, {**DOSE, "occurrence": {"precision": "exact", "at": "2026-12-22T09:00:00Z"}}
    )
    save(a, world, DOSE)
    (option,) = say(a, world, "no, it was at 11:30")["change"]["options"]
    assert option["again"]["id"] == first["id"] and option["entry"]["values"]["amount"] == "2.5"
    (option,) = say(a, world, "no, it was 5 ml")["change"]["options"]
    assert option["again"] is None and option["values"]["amount"] == "5"


def test_an_entry_can_be_named_for_removal_and_a_voided_one_is_gone(world):
    a = world.actor("parent-a")
    entry = save(a, world, MILK)
    told = say(a, world, "delete the last bottle")["change"]
    assert told["action"] == "remove" and told["options"][0]["entry"]["id"] == entry["id"]
    assert a.post(f"/entries/{entry['id']}/void", void_body(world, 1)).status_code == 200
    told = say(a, world, "delete the last bottle")["change"]
    assert told["options"] == [] and "Nothing was changed" in told["text"]


def test_two_times_in_one_request_change_and_remove_nothing(world):
    """Through the normal entry point: the first matching entry is not offered in place of a question."""
    a = world.actor("parent-a")
    save(a, world, MILK)  # 15:50 in Paris
    other = {**MILK, "occurrence": {"precision": "exact", "at": "2026-12-22T11:00:00Z"}}
    second = save(a, world, other)  # 12:00
    for text in (
        "delete the bottle at 15:50 and at 12:00",
        "change the bottle at 15:50 at 12:00 to 160 ml",
        "delete the bottle from Monday",
        "delete the lunch dinner bottle",
        "change the lunch dinner bottle to 160 ml",
    ):
        told = say(a, world, text)["change"]
        assert told["options"] == [] and told["understood"] is False, text
        assert "which entry you mean" in told["text"] and "nothing was changed" in told["text"]
    assert count(world, CareEntryRevision) == 2
    # One time is one entry.
    (option,) = say(a, world, "delete the bottle at 12:00")["change"]["options"]
    assert option["entry"]["id"] == second["id"]
    (option,) = say(a, world, "change the bottle at 12:00 to 160 ml")["change"]["options"]
    assert option["entry"]["id"] == second["id"] and option["values"]["amount_ml"] == "160"


def test_the_same_again_goes_through_the_usual_review_without_the_note(world):
    a = world.actor("parent-a")
    save(a, world, {**MILK, "note": "synthetic note"})
    (proposal,) = say(a, world, "same bottle again")["proposals"]
    assert proposal["values"] == {"kind": "bottle", "amount_ml": "180"} and proposal["note"] is None
    assert proposal["occurrence"] == {"precision": "exact"} and proposal["at_once"] is False
    assert "Nothing was copied" in say(a, world, "same bath again")["change"]["text"]


def test_a_value_that_was_not_understood_shows_the_entry_and_says_so(world):
    a = world.actor("parent-a")
    save(a, world, MILK)
    told = say(a, world, "no, 5 kg")["change"]
    assert told["understood"] is False and told["options"][0]["values"] is None
    # The parent can always say that it was an entry after all.
    body = say(a, world, "no, 5 kg", as_entry=True)
    assert "change" not in body and body["proposals"]


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("no, 150 ml bottle at 15:40", ["150 ml bottle at 15:40"]),
        ("sorry, wet diaper at 15:40, bottle 150 ml", ["wet diaper at 15:40", "bottle 150 ml"]),
        ("no", ["no"]),
    ],
)
def test_a_text_kept_as_an_entry_has_no_card_for_its_opening_word(world, text, kept):
    a = world.actor("parent-a")
    proposals = say(a, world, text, as_entry=True)["proposals"]
    assert [p["source_text"] for p in proposals] == kept
    # It read like a correction, so the parent sees it before anything is saved.
    assert not any(p["at_once"] for p in proposals)


def test_a_correction_never_reaches_the_model(world, monkeypatch):
    monkeypatch.setattr(settings, "childcare_model_enabled", True)
    monkeypatch.setattr(care_model, "ask", lambda *_: pytest.fail("the model was asked"))
    a = world.actor("parent-a")
    save(a, world, MILK)
    assert say(a, world, "no, it was 150")["change"]["understood"] is True


def test_strangers_are_refused_alike(world):
    body = {"journal_id": world.ids["main"], "text": "no, it was 150", "language": "en"}
    for slug in ("household", "admin", "parent-c", "parent-x"):
        assert world.actor(slug).post("/draft", body).status_code == 403
    a = world.actor("parent-a")
    assert a.post("/draft", {**body, "journal_id": str(uuid.uuid4())}).status_code == 403
