"""Spec 121 task 3.22: a worded duration is read exactly or asked (D1); a time read while the type
is asked is carried or asked, never lost (D2). Unit level, no database, no model."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # Tuesday 16:00 in Paris


def only(text):
    (p,) = proposals.propose(text, NOW, PARIS)
    return p


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("slept three quarters of an hour", 45),
        ("napped a quarter of an hour", 15),
        ("slept an hour and three quarters", 105),
        ("slept two hours and three quarters", 165),
        ("dormi trois quarts d'heure", 45),
        ("sieste d'un quart d'heure", 15),
        ("dormi une heure et trois quarts", 105),
        ("dormi 1h moins le quart", 45),
        ("dormi deux heures moins le quart", 105),
        ("durmió tres cuartos de hora", 45),
        ("durmió un cuarto de hora", 15),
        ("durmió una hora y tres cuartos", 105),
        ("durmió una hora menos cuarto", 45),
    ],
)
def test_a_worded_quarter_duration_is_read_exactly(text, minutes):
    p = only(text)
    p["values"].pop("part", None)  # "nap" is named since spec 141
    assert p["type"] == "sleep" and p["status"] == "clear"
    assert p["values"] == {"duration_min": minutes}


@pytest.mark.parametrize(
    "text",
    [
        "slept one hour forty",
        "slept an hour forty-five",
        "slept an hour and ten minutes",
        "slept less than an hour",
        "slept almost an hour",
        "slept about two hours",
        "slept more than two hours",
        "slept one or two hours",
        "slept a third of an hour",
        "slept almost 90 min",
        "slept less than 30 minutes",
        "slept 2 hours less 10 min",
        "slept 1 to 2 hours",
        "dormi une heure quarante",
        "dormi une heure vingt",
        "dormi presque une heure",
        "dormi moins d'une heure",
        "dormi 1h moins vingt",
        "dormi une heure ou deux",
        "durmió una hora cuarenta",
        "durmió casi una hora",
        "durmió menos de una hora",
        "durmió más de dos horas",
        "durmió una o dos horas",
    ],
)
def test_a_duration_with_a_quantity_word_beside_it_is_never_read_as_a_round_one(text):
    p = only(text)
    assert p["type"] == "sleep" and p["status"] == "needs_decision"
    assert p["question"]["prompt"].startswith("Not understood")
    assert "duration_min" not in p["values"]


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("slept an hour", 60),
        ("slept two hours", 120),
        ("slept 90 min", 90),
        ("slept 1h40", 100),
        ("slept 2 hours 30 minutes", 150),
        ("nap 45 minutes at 10:00", 45),
        ("durmió dos horas", 120),
        ("dormi trois heures", 180),
    ],
)
def test_plain_durations_are_still_clear(text, minutes):
    p = only(text)
    p["values"].pop("part", None)  # "nap" is named since spec 141
    assert p["status"] == "clear" and p["values"] == {"duration_min": minutes}


@pytest.mark.parametrize(
    "text",
    [
        "on a oublié le doliprane hier soir",
        "forgot the vitamin D last evening",
        "refused the bottle yesterday morning",
        "no dio el paracetamol anoche",
    ],
)
def test_a_time_word_nothing_understood_is_asked_even_when_the_type_is_asked(text):
    p = only(text)
    assert p["type"] is None and p["question"]["kind"] == "choose_type"
    assert p["question"]["options"][0] == "observation"
    ask = p["when_question"]
    assert ask["kind"] == "choose_occurrence" and ask["prompt"].startswith("Not understood")
    assert [o["label"] for o in ask["options"]][-2:] == ["Now (entry time)", "Time unknown"]


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("didn't give the ibuprofen yesterday at 9am", "2026-12-21T08:00:00Z"),
        ("forgot the vitamin D at 8:15", "2026-12-22T07:15:00Z"),
        ("refused the bottle at 10:00", "2026-12-22T09:00:00Z"),
        ("n'a pas pris le doliprane hier à 21h", "2026-12-21T20:00:00Z"),
        ("no tomó el jarabe ayer a las 10:30", "2026-12-21T09:30:00Z"),
        ("She looked at the snow at 11:00", "2026-12-22T10:00:00Z"),
        ("missed the paracetamol 20 minutes ago", "2026-12-22T14:40:00Z"),
        ("on a oublié le doliprane il y a 2 heures", "2026-12-22T13:00:00Z"),
    ],
)
def test_a_time_read_clearly_is_carried_when_the_type_is_asked(text, at):
    p = only(text)
    assert p["type"] is None and p["question"]["kind"] == "choose_type"
    assert p["when_question"] is None
    assert p["occurrence"] == {"precision": "exact", "at": at}


def test_a_day_without_a_clock_is_carried_as_a_date_when_the_type_is_asked():
    p = only("forgot the vitamin D yesterday")
    assert p["occurrence"] == {"precision": "date_only", "on": "2026-12-21"}
    assert p["when_question"] is None
    q = only("refused the bottle on 20/12")
    assert q["occurrence"] == {"precision": "date_only", "on": "2026-12-20"}
    assert q["when_question"] is None


def test_a_time_that_needs_a_question_is_asked_alongside_the_type_question():
    late = only("forgot the vitamin D at 20:00")
    assert late["question"]["kind"] == "choose_type"
    assert [o["label"] for o in late["when_question"]["options"]] == [
        "Yesterday at that time",
        "Now (entry time)",
    ]
    weekday = only("refused the bottle monday")
    assert weekday["question"]["options"][0] == "observation"
    assert weekday["when_question"]["options"][0]["occurrence"] == {
        "precision": "date_only",
        "on": "2026-12-21",
    }
    unreadable = only("missed the dose monday and friday")
    assert unreadable["when_question"]["prompt"].startswith("Not understood")


@pytest.mark.parametrize(
    "text",
    ["wet diaper today", "pañal sucio hoy", "couche mouillée aujourd'hui", "no paracetamol today"],
)
def test_the_word_today_alone_is_now_and_never_crashes(text):
    p = only(text)
    assert p["occurrence"] == {"precision": "exact"}
    assert p["when_question"] is None


def test_no_time_words_means_no_time_question_and_a_typed_item_has_none_either():
    p = only("forgot the vitamin D")
    assert p["occurrence"] == {"precision": "exact"} and p["when_question"] is None
    assert p["question"]["options"][0] == "observation"
    assert only("wet diaper")["when_question"] is None
    assert only("slept after the bottle")["when_question"] is None
