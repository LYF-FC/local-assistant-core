"""Spec 137, dictated sentences: what a parent says to the phone's keyboard, read by the local proposer."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals

PARIS = ZoneInfo("Europe/Paris")
NEW_YORK = ZoneInfo("America/New_York")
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


# In Paris the clocks went forward on 29 March 2026 (02:00 to 03:00) and back on 25 October 2026 (03:00 to 02:00).
SPRING = datetime(2026, 3, 29, 10, 0, tzinfo=UTC)
AUTUMN = datetime(2026, 10, 25, 11, 0, tzinfo=UTC)


def told(text, now, zone=PARIS):
    (p,) = proposals.propose(text, now, zone)
    return p


@pytest.mark.parametrize(
    "now, text, minutes, start",
    [
        (SPRING, "slept from 20:30 to 7:00 yesterday", 570, "2026-03-28T19:30:00Z"),
        (AUTUMN, "slept from 20:30 to 7:00 yesterday", 690, "2026-10-24T18:30:00Z"),
        (SPRING, "nap from 1:45 to 3:15 today", 30, "2026-03-29T00:45:00Z"),
        (AUTUMN, "nap from 1:45 to 3:15 today", 150, "2026-10-24T23:45:00Z"),
        (AUTUMN, "biberon de 01:50 à 03:10 aujourd'hui", 140, "2026-10-24T23:50:00Z"),
        (NOW, "slept from 20:30 to 7:00 yesterday", 630, "2026-12-21T19:30:00Z"),
    ],
)
def test_a_range_over_a_clock_change_lasts_the_time_that_passed(now, text, minutes, start):
    p = told(text, now)
    assert p["occurrence"] == {"precision": "exact", "at": start}
    assert (p["status"], p["values"]["duration_min"]) == ("clear", minutes)


def test_a_zone_without_clock_changes_is_untouched():
    p = told("slept from 20:30 to 7:00 yesterday", SPRING, ZoneInfo("UTC"))
    assert p["values"]["duration_min"] == 630


@pytest.mark.parametrize("now", [SPRING, AUTUMN])
def test_an_end_in_the_changed_hour_is_asked_and_the_length_never_guessed(now):
    p = told("slept from 20:30 to 2:30 yesterday", now)
    assert "duration_min" not in p["values"] and p["status"] == "needs_decision"
    assert "The clocks changed then" in p["question"]["prompt"]
    assert [f["field"] for f in p["followups"]][-1] == "duration_min"
    (keep,) = p["question"]["options"]
    assert keep["label"] == "Save without the length" and keep["occurrence"] == p["occurrence"]


def test_a_start_in_the_repeated_hour_is_asked_with_both_times():
    p = told("slept from 2:30 to 7:00 today", AUTUMN)
    assert "came twice" in p["question"]["prompt"] and "duration_min" not in p["values"]
    assert [(o["label"], o["occurrence"]["at"]) for o in p["question"]["options"]] == [
        ("The first 02:30", "2026-10-25T00:30:00Z"),
        ("The second 02:30", "2026-10-25T01:30:00Z"),
    ]


def test_a_start_in_the_skipped_hour_is_asked():
    p = told("slept from 2:30 to 7:00 today", SPRING)
    assert "did not exist" in p["question"]["prompt"] and "duration_min" not in p["values"]
    assert p["question"]["options"][0]["label"] == "03:30"


def test_a_single_time_in_the_changed_hour_is_asked_too():
    assert "came twice" in told("bottle 120 ml at 2:30", AUTUMN)["question"]["prompt"]
    assert "did not exist" in told("bottle 120 ml at 2:30", SPRING)["question"]["prompt"]
    assert told("bottle 120 ml at 3:30", AUTUMN)["question"] is None


def test_the_day_before_keeps_its_own_length():
    """Told at 21:00: the night began the day before, across the change."""
    p = told("slept from 20:00 to 7:00", datetime(2026, 3, 29, 19, 0, tzinfo=UTC))
    assert "end later than now" in p["question"]["prompt"]
    assert p["values"]["duration_min"] == 600


def instants(p):
    return [o["occurrence"].get("at") for o in p["question"]["options"]]


# Tuesday 27 October and Tuesday 31 March 2026: "Sunday" is the day the clocks changed.
AFTER_AUTUMN = datetime(2026, 10, 27, 11, 0, tzinfo=UTC)
AFTER_SPRING = datetime(2026, 3, 31, 10, 0, tzinfo=UTC)
TWICE = ["2026-10-25T00:30:00Z", "2026-10-25T01:30:00Z"]


@pytest.mark.parametrize(
    "now, text",
    [
        (AFTER_AUTUMN, "bottle 120 ml sunday at 2:30"),  # a weekday
        (AUTUMN.replace(hour=0, minute=5), "bottle 120 ml at 2:30 on 25/10"),  # later than now
        (datetime(2027, 1, 5, 11, 0, tzinfo=UTC), "bottle 120 ml at 2:30 on 25/10"),  # last year
        (datetime(2026, 10, 26, 0, 0, tzinfo=UTC), "bottle 120 ml at 2:30"),  # yesterday
        (datetime(2026, 10, 26, 11, 0, tzinfo=UTC), "bottle 120 ml yesterday at 2:30"),
    ],
)
def test_every_day_offered_in_the_repeated_hour_offers_both_times(now, text):
    p = told(text, now)
    found = [i for i in instants(p) if i is not None]
    if now.hour == 0 and now.day == 25:
        assert found == []  # both are still to come: only now, or no time
    else:
        assert found == TWICE
    labels = [o["label"] for o in p["question"]["options"]]
    assert len(set(labels)) == len(labels)


def test_a_weekday_in_the_skipped_hour_says_what_the_clock_showed():
    p = told("bottle 120 ml sunday at 2:30", AFTER_SPRING)
    assert instants(p)[0] == "2026-03-29T01:30:00Z"
    assert "at 03:30, as 02:30 did not exist" in p["question"]["options"][0]["label"]


def test_a_date_with_two_readings_checks_each_of_them():
    """1/11 is 1 November, when the clocks of New York went back, or 11 January."""
    p = told("bottle 120 ml at 1:30 on 1/11", datetime(2026, 12, 1, 12, 0, tzinfo=UTC), NEW_YORK)
    assert instants(p) == ["2026-11-01T05:30:00Z", "2026-11-01T06:30:00Z", "2026-01-11T06:30:00Z"]


@pytest.mark.parametrize(
    "now, text",
    [
        (AFTER_AUTUMN, "slept sunday from 2:30 to 7:00"),
        (AFTER_SPRING, "slept sunday from 2:30 to 7:00"),
        (datetime(2026, 10, 26, 0, 0, tzinfo=UTC), "slept from 2:30 to 7:00"),
    ],
)
def test_a_range_on_an_offered_day_never_guesses_its_length(now, text):
    p = told(text, now)
    assert "duration_min" not in p["values"]
    assert [f["field"] for f in p["followups"]][-1] == "duration_min"


def test_a_range_on_an_offered_day_keeps_a_length_that_is_certain():
    p = told("slept saturday from 20:30 to 7:00", AFTER_AUTUMN)
    assert p["values"]["duration_min"] == 690
