"""Spec 121: the deterministic local proposer (no database, no model)."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals
from app import care_types as t

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # 16:00 in Paris


def run(text):
    return proposals.propose(text, NOW, PARIS)


def test_one_sentence_with_several_events_is_split_and_typed():
    result = run("Bottle 120 ml at 14:30, wet diaper. Slept 90 min")
    assert [p["type"] for p in result] == ["feeding", "diaper", "sleep"]
    assert all(p["status"] == "clear" for p in result)
    feeding, diaper, sleep = result
    assert feeding["values"] == {"kind": "bottle", "amount_ml": "120"}
    assert feeding["occurrence"] == {"precision": "exact", "at": "2026-12-22T13:30:00Z"}
    assert diaper["values"] == {"kind": "wet"} and diaper["occurrence"] == {"precision": "exact"}
    assert sleep["values"] == {"duration_min": 90}


def test_nothing_is_invented_and_followups_are_optional_questions():
    (milk,) = run("milk")
    assert milk["type"] == "feeding" and milk["values"] == {}
    assert [f["field"] for f in milk["followups"]] == ["amount_ml"]
    (diaper,) = run("diaper")
    assert diaper["values"] == {} and diaper["followups"][0]["options"] == ["wet", "dirty", "both"]
    (vitamin,) = run("gave vitamin D")
    assert vitamin["type"] == "medicine"
    assert vitamin["values"] == {"kind": "vitamin", "name": "vitamin D"}
    assert "amount" not in vitamin["values"]


def test_a_bare_temperature_number_without_a_unit_stays_unknown():
    (unit,) = run("temperature 38.5°C")
    assert unit["values"] == {"value": "38.5", "unit": "C"}
    (bare,) = run("fever 39")
    assert bare["type"] == "temperature" and bare["values"] == {}


def test_french_and_spanish_are_recognised_with_accents_and_comma_decimals():
    fr = run("Biberon 90 ml à 9h30")
    assert fr[0]["type"] == "feeding" and fr[0]["values"]["amount_ml"] == "90"
    assert fr[0]["occurrence"]["at"] == "2026-12-22T08:30:00Z"
    es = run("Pañal sucio a las 10:15")
    assert es[0]["type"] == "diaper" and es[0]["values"] == {"kind": "dirty"}
    assert es[0]["occurrence"]["at"] == "2026-12-22T09:15:00Z"
    assert run("Fièvre 38,5 °C")[0]["values"] == {"value": "38.5", "unit": "C"}


def test_yesterday_moves_an_explicit_time_back_one_day():
    (p,) = run("wet diaper yesterday at 21:00")
    assert p["occurrence"]["at"] == "2026-12-21T20:00:00Z" and p["status"] == "clear"


def test_a_clock_time_later_than_now_asks_instead_of_guessing():
    (p,) = run("bottle at 20:00")
    assert p["status"] == "needs_decision" and p["question"]["kind"] == "choose_occurrence"
    labels = [o["label"] for o in p["question"]["options"]]
    assert labels == ["Yesterday at that time", "Now (entry time)"]
    assert p["question"]["options"][0]["occurrence"]["at"] == "2026-12-21T19:00:00Z"
    (appointment,) = run("appointment at 20:00")
    assert appointment["status"] == "clear"


def test_unrecognised_and_ambiguous_fragments_ask_which_type():
    (odd,) = run("She looked at the snow")
    assert odd["type"] is None and odd["status"] == "needs_decision"
    assert odd["question"] == {
        "kind": "choose_type",
        "prompt": "What should this be saved as?",
        "options": ["observation"],
    }
    (mixed,) = run("slept after the bottle")
    assert mixed["status"] == "needs_decision"
    assert mixed["question"]["options"] == ["feeding", "sleep", "observation"]


def test_a_batch_can_mix_clear_and_unresolved_items():
    result = run("Wet diaper. She looked at the snow")
    assert [p["status"] for p in result] == ["clear", "needs_decision"]


def test_a_24_hour_looking_duration_is_not_taken_for_a_clock_time():
    (p,) = run("slept 2h30")
    assert p["occurrence"] == {"precision": "exact"}


def test_every_proposal_validates_as_a_confirmation_item():
    for text in (
        "Bottle 120 ml at 14:30",
        "wet diaper",
        "vitamin D 2 drops",
        "fever 38.5 C",
        "weighs 7.2 kg 65 cm",
    ):
        for p in run(text):
            if p["status"] == "clear":
                t.ConfirmItem.model_validate(
                    {"type": p["type"], "occurrence": p["occurrence"], "values": p["values"]}
                )


@pytest.mark.parametrize("text", ["", "   ", ".;.", "a" * 1000])
def test_degenerate_text_never_raises(text):
    assert isinstance(run(text), list)
