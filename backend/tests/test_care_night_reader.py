"""Spec 141: telling Butler about a night, a nap and a waking, in French, English and Spanish."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals

PARIS = ZoneInfo("Europe/Paris")
MORNING = datetime(2026, 12, 22, 7, 30, tzinfo=UTC)  # 08:30 in Paris
EVENING = datetime(2026, 12, 22, 20, 0, tzinfo=UTC)  # 21:00 in Paris


def run(text, now=MORNING):
    return proposals.propose(text, now, PARIS)


def one(text, now=MORNING):
    (p,) = run(text, now)
    assert p["type"] == "sleep"
    return p


def at(p):
    """The local time of an item, or of the first choice when the day is asked."""
    occurrence = p["question"]["options"][0]["occurrence"] if p["question"] else p["occurrence"]
    return datetime.fromisoformat(occurrence["at"]).astimezone(PARIS).strftime("%d %H:%M")


@pytest.mark.parametrize(
    "text",
    [
        "endormi pour la nuit à 20h30",
        "dodo pour la nuit 20h30",
        "asleep for the night at 8:30 PM",
        "se durmió para la noche a las 20:30",
    ],
)
def test_asleep_for_the_night(text):
    p = one(text, EVENING)
    assert p["values"] == {"phase": "started", "part": "night"} and p["status"] == "clear"
    assert at(p) == "22 20:30" and p["followups"] == []
    # The same words the next morning: the day is asked, the evening before comes first.
    later = one(text)
    assert later["status"] == "needs_decision" and at(later) == "21 20:30"


@pytest.mark.parametrize(
    "text",
    [
        "réveil définitif à 7h",
        "réveillé pour la journée à 7h",
        "up for the day at 7 AM",
        "final wake up at 7:00",
        "se despertó del todo a las 7:00",
    ],
)
def test_up_for_the_day(text):
    p = one(text)
    assert p["values"] == {"phase": "ended", "part": "night"} and p["status"] == "clear"
    assert at(p) == "22 07:00"


@pytest.mark.parametrize("text", ["réveil définitif", "up for the day", "endormi pour la nuit"])
def test_without_a_time_it_is_now(text):
    p = one(text)
    assert p["occurrence"] == {"precision": "exact"} and p["values"]["part"] == "night"


@pytest.mark.parametrize(
    "text",
    ["last night he slept from 8:30 PM to 7 AM", "anoche durmió de 20:30 a 7:00"],
)
def test_last_night_names_the_day_so_nothing_is_asked(text):
    p = one(text)
    assert p["values"] == {"phase": "slept", "duration_min": 630, "part": "night"}
    assert p["status"] == "clear" and at(p) == "21 20:30"


@pytest.mark.parametrize(
    "text", ["nuit de 20h30 à 7h", "nuit 20h30 - 7h", "nuit complète de 20h30 à 7h"]
)
def test_a_whole_night_in_one_sentence_asks_only_the_day(text):
    p = one(text)
    assert p["values"] == {"phase": "slept", "duration_min": 630, "part": "night"}
    assert at(p) == "21 20:30" and p["followups"] == []


@pytest.mark.parametrize(
    "text",
    [
        "réveillé de 2h à 2h40",
        "réveillé cette nuit de 2h à 2h40",
        "s'est réveillé à 2h et rendormi à 2h40",
        "awake from 2 AM to 2:40 AM",
        "woke up at 2 AM and back to sleep at 2:40 AM",
        "awake for 40 min at 2 AM",
        "despierto de 2:00 a 2:40",
    ],
)
def test_a_waking_is_time_awake_and_never_the_end_of_the_night(text):
    p = one(text)
    assert p["values"] == {"duration_min": 40, "part": "waking"} and p["status"] == "clear"
    assert at(p) == "22 02:00"


def test_two_ends_in_one_sentence_are_one_night():
    start, end = run("endormi à 20h30, réveil définitif à 7h")
    assert start["values"] == {"phase": "started", "part": "night"}
    assert end["values"] == {"phase": "ended", "part": "night"}
    night, waking = run("last night he slept from 8:30 PM to 7 AM, awake 2 AM to 2:40 AM")
    assert (night["values"]["part"], waking["values"]["part"]) == ("night", "waking")


@pytest.mark.parametrize(
    "text, now",
    [
        ("il s'est endormi", EVENING),
        ("endormi à 20h30", EVENING),
        ("réveillé à 7h", MORNING),
        ("woke up at 3 AM", MORNING),
        ("dodo de 20h30 à 7h", MORNING),
    ],
)
def test_words_that_do_not_say_it_are_asked_and_never_decided_by_the_hour(text, now):
    p = one(text, now)
    assert "part" not in p["values"]
    assert [f["options"] for f in p["followups"] if f["field"] == "part"] == [
        ["night", "nap", "waking"]
    ]


@pytest.mark.parametrize("text", ["sieste de 13h à 14h20", "nap 40 min", "il a dormi 40 min à 14h"])
def test_a_nap_or_a_sleep_by_day_is_not_asked(text):
    p = one(text, EVENING)
    assert p["values"].get("part") in {"nap", None} and p["followups"] == []


def test_put_to_bed_is_neither_asleep_nor_a_nappy():
    (p,) = run("couché à 20h10", EVENING)
    assert p["type"] is None and p["status"] == "needs_decision"
    (nappy,) = run("couche mouillée à 20h10", EVENING)
    assert nappy["type"] == "diaper"


def test_a_bottle_on_waking_is_a_bottle():
    (p,) = run("biberon au réveil 120 ml à 7h")
    assert (p["type"], p["values"]) == ("feeding", {"kind": "bottle", "amount_ml": "120"})


def test_this_night_said_in_the_evening_is_not_taken_for_the_night_before():
    p = one("endormi cette nuit à 20h30", EVENING)
    assert at(p) == "22 20:30"
    assert at(one("endormi cette nuit à 20h30")) == "21 20:30"


# In Paris the clocks went forward on 29 March 2026 and back on 25 October 2026.
SPRING = datetime(2026, 3, 29, 8, 0, tzinfo=UTC)
AUTUMN = datetime(2026, 10, 25, 8, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "now, text, minutes",
    [
        (SPRING, "slept last night from 20:30 to 7:00", 570),
        (AUTUMN, "slept last night from 20:30 to 7:00", 690),
        (SPRING, "réveillé à 1h50 et rendormi à 3h10", 20),
        (AUTUMN, "awake from 1:45 to 3:15", 150),
    ],
)
def test_a_night_and_a_waking_over_a_clock_change_last_the_time_that_passed(now, text, minutes):
    p = one(text, now)
    assert (p["status"], p["values"]["duration_min"]) == ("clear", minutes)


@pytest.mark.parametrize(
    "now, text",
    [(AUTUMN, "awake from 2:00 to 2:40"), (SPRING, "awake from 1:30 to 2:15")],
)
def test_a_waking_in_the_changed_hour_is_asked_and_stays_a_waking(now, text):
    p = one(text, now)
    assert p["values"] == {"part": "waking"} and p["status"] == "needs_decision"
    assert "The clocks changed then" in p["question"]["prompt"]
