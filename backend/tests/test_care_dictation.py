"""Spec 137, dictated sentences: what a parent says to the phone's keyboard, read by the local proposer."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # 16:00 in Paris


def run(text):
    return proposals.propose(text, NOW, PARIS)


def one(text):
    (p,) = run(text)
    return p


@pytest.mark.parametrize(
    "text, minutes",
    [
        ("Sieste de 13h à 14h20", 80),
        ("He slept from 1 PM to 2:20 PM", 80),
        ("nap 13:00 - 14:20", 80),
        ("Durmió de 13:00 a 14:20", 80),
        ("dodo de 13 h à 14 h", 60),
    ],
)
def test_a_nap_from_one_time_to_another_starts_then_and_lasts_that_long(text, minutes):
    p = one(text)
    assert p["values"].pop("part", "nap") == "nap"
    assert (p["type"], p["status"], p["values"]) == ("sleep", "clear", {"duration_min": minutes})
    assert p["occurrence"] == {"precision": "exact", "at": "2026-12-22T12:00:00Z"}
    assert p["source_text"] == text


def test_a_bottle_can_have_a_start_and_an_end():
    p = one("biberon 120 ml de 14h à 14h15")
    assert p["values"] == {"kind": "bottle", "amount_ml": "120", "duration_min": 15}
    assert p["occurrence"]["at"] == "2026-12-22T13:00:00Z"


def test_a_night_belongs_to_the_day_before_and_a_sleep_that_has_not_ended_is_asked():
    night = one("dodo de 20h à 7h")
    assert night["values"] == {"duration_min": 660}
    assert night["question"]["options"][0]["occurrence"]["at"] == "2026-12-21T19:00:00Z"
    ahead = one("slept from 15h to 17h")
    assert "end later than now" in ahead["question"]["prompt"]
    assert ahead["question"]["options"][0]["occurrence"]["at"] == "2026-12-21T14:00:00Z"


def test_a_length_at_a_time_is_not_a_start_and_an_end():
    p = one("sieste de 1h30 à 14h")
    assert p["values"] == {"duration_min": 90, "part": "nap"} and p["status"] == "clear"
    assert p["occurrence"]["at"] == "2026-12-22T13:00:00Z"
    # "1h à 2h20" can be both, so it is never saved without a look.
    assert "read as the length" in one("sieste de 1h à 2h20")["question"]["prompt"]


@pytest.mark.parametrize(
    "text",
    [
        "slept until 14h",
        "slept since 11h",
        "slept from 2h to 4h",
        "slept 40 min from 13h to 14h20",
        "sieste 13h20 - 13h45 + 13h55 - 14h50",
    ],
)
def test_a_time_of_day_never_becomes_a_length_and_what_is_unclear_is_asked(text):
    p = one(text)
    assert p["status"] == "needs_decision" and "duration_min" not in p["values"]


@pytest.mark.parametrize(
    "text, at", [("sieste 13h", "12:00"), ("dodo 02h30", "01:30"), ("nap 14h30", "13:30")]
)
def test_an_hour_that_can_be_no_length_is_the_time_also_without_at(text, at):
    p = one(text)
    assert p["status"] == "clear" and "duration_min" not in p["values"]
    assert p["occurrence"]["at"] == f"2026-12-22T{at}:00Z"


@pytest.mark.parametrize(
    "text", ["s'est réveillé à 2h et rendormi à 2h40", "woke at 2h, asleep again at 2h40"]
)
def test_awake_and_asleep_again_is_the_time_awake_and_no_sleep(text):
    p = one(text)
    assert p["values"] == {"duration_min": 40, "part": "waking"} and p["status"] == "clear"
    assert p["occurrence"]["at"] == "2026-12-22T01:00:00Z"


@pytest.mark.parametrize("text, minutes", [("slept 2h30", 150), ("slept 11h", 660)])
def test_a_plain_length_is_still_read(text, minutes):
    assert one(text)["values"] == {"duration_min": minutes}


def test_a_line_that_starts_with_its_time_is_read():
    p = one("12h05 : câlin maman + dodo")
    assert (p["type"], p["values"], p["status"]) == ("sleep", {}, "clear")
    assert p["occurrence"]["at"] == "2026-12-22T11:05:00Z"
    assert one("14h20 : biberon 120 ml")["occurrence"]["at"] == "2026-12-22T13:20:00Z"


@pytest.mark.parametrize(
    "text", ["biberon à midi", "bottle at noon", "biberón al mediodía", "bottle at midday"]
)
def test_noon_is_twelve(text):
    p = one(text)
    assert p["occurrence"] == {"precision": "exact", "at": "2026-12-22T11:00:00Z"}
    assert p["source_text"] == text


@pytest.mark.parametrize(
    "text",
    ["sieste à midi et demi", "repas de midi", "biberon cet après-midi", "bottle at midnight"],
)
def test_words_near_noon_are_asked(text):
    assert one(text)["status"] == "needs_decision"


@pytest.mark.parametrize(
    "text", ["il a bu 120 millilitres à 14h30", "He drank 120 milliliters at 2:30 PM"]
)
def test_spoken_millilitres_and_drinking_are_a_feeding(text):
    p = one(text)
    assert (p["type"], p["values"]) == ("feeding", {"amount_ml": "120"})


@pytest.mark.parametrize(
    "text, kind",
    [("couche mouillée", "wet"), ("couche sale", "dirty"), ("pañal mojado y sucio", "both")],
)
def test_a_nappy_described_in_words_has_its_kind(text, kind):
    assert one(text)["values"] == {"kind": kind}


@pytest.mark.parametrize("text", ["température 37,8 degrés", "temperature 37.8 degrees"])
def test_spoken_degrees_are_celsius_after_one_look(text):
    p = one(text)
    assert p["values"] == {"value": "37.8", "unit": "C"}
    assert "is read as °C" in p["question"]["prompt"]


@pytest.mark.parametrize(
    "text, foods",
    [
        ("ate carrots, chicken and pasta at 12:15", ["carrots", "chicken", "pasta"]),
        ("il a mangé carotte, poulet et riz au déjeuner", ["carotte", "poulet", "riz"]),
        ("comió pera, arroz y pollo al mediodía", ["pera", "arroz", "pollo"]),
    ],
)
def test_foods_listed_with_commas_are_one_meal(text, foods):
    assert one(text)["values"]["foods"] == foods


def test_other_words_after_a_comma_are_not_foods():
    for text in ("ate carrots, went to the park and played", "ate carrots, wet diaper and slept"):
        assert run(text)[0]["values"]["foods"] == ["carrots"]
        assert len(run(text)) > 1


def test_a_saved_text_keeps_the_parents_own_words():
    p = one("first steps in the midday sun")
    assert p["type"] == "milestone"
    assert p["values"]["text"] == "first steps in the midday sun"
