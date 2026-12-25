"""Spec 121 task 3.23: a clock time with minutes and am/pm is read the right way round (F1), a
day-part beside a clock time is applied or asked, and a sleep length nobody could read is asked as
a length, not as a time. Unit level, no database, no model."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # Tuesday 16:00 in Paris (UTC+1)


def only(text):
    (p,) = proposals.propose(text, NOW, PARIS)
    return p


def assert_clear_at(text, entry_type, at):
    p = only(text)
    assert p["type"] == entry_type, text
    assert p["status"] == "clear", (text, p["question"])
    assert p["occurrence"] == {"precision": "exact", "at": at}, text


@pytest.mark.parametrize(
    "clock",
    ["7:30 pm", "7:30pm", "7:30 PM", "7:30PM", "7:30 p.m.", "7:30 P.M.", "7.30 pm", "7.30pm"],
)
@pytest.mark.parametrize("lead", ["at ", ""])
def test_minutes_with_pm_are_read_in_every_spelling_for_a_medicine(lead, clock):
    assert_clear_at(
        f"gave paracetamol 5 ml yesterday {lead}{clock}", "medicine", "2026-12-21T18:30:00Z"
    )


def test_a_clock_with_p_m_dots_does_not_split_the_sentence():
    assert_clear_at(
        "gave paracetamol 5 ml at 7:30 p.m. yesterday", "medicine", "2026-12-21T18:30:00Z"
    )
    assert_clear_at(
        "gave paracetamol 5 ml yesterday at 7:30 p.m.", "medicine", "2026-12-21T18:30:00Z"
    )


@pytest.mark.parametrize(
    ("clock", "at"),
    [
        ("12:15 am", "2026-12-20T23:15:00Z"),
        ("12:15 AM", "2026-12-20T23:15:00Z"),
        ("12:15 a.m.", "2026-12-20T23:15:00Z"),
        ("12:15 pm", "2026-12-21T11:15:00Z"),
        ("12:00 pm", "2026-12-21T11:00:00Z"),
        ("12:59pm", "2026-12-21T11:59:00Z"),
        ("12 am", "2026-12-20T23:00:00Z"),
        ("12 pm", "2026-12-21T11:00:00Z"),
        ("7:30 am", "2026-12-21T06:30:00Z"),
        ("11:05 am", "2026-12-21T10:05:00Z"),
        ("1:05 pm", "2026-12-21T12:05:00Z"),
        ("7 pm", "2026-12-21T18:00:00Z"),
        ("7pm", "2026-12-21T18:00:00Z"),
        ("07:30 pm", "2026-12-21T18:30:00Z"),
    ],
)
def test_twelve_and_the_hour_edges_are_read_right(clock, at):
    assert_clear_at(f"gave paracetamol 5 ml yesterday at {clock}", "medicine", at)


def test_a_time_earlier_today_with_pm_is_clear():
    assert_clear_at("gave paracetamol 5 ml at 3:30 pm", "medicine", "2026-12-22T14:30:00Z")
    assert_clear_at("gave paracetamol 5 ml at 11:05 am", "medicine", "2026-12-22T10:05:00Z")


def test_a_time_still_ahead_today_keeps_asking_and_offers_the_right_time_yesterday():
    p = only("gave paracetamol 5 ml at 7:30 pm")
    assert p["status"] == "needs_decision"
    assert p["occurrence"] == {"precision": "exact", "at": "2026-12-22T18:30:00Z"}
    assert p["question"]["prompt"].startswith("That time is later than now")
    first = p["question"]["options"][0]
    assert first["label"] == "Yesterday at that time"
    assert first["occurrence"] == {"precision": "exact", "at": "2026-12-21T18:30:00Z"}


@pytest.mark.parametrize(
    "clock", ["19:30 am", "19:30 pm", "13:15 pm", "0:30 pm", "7:75 pm", "00:15 am"]
)
def test_an_impossible_clock_is_asked_never_read(clock):
    p = only(f"gave paracetamol 5 ml yesterday at {clock}")
    assert p["status"] == "needs_decision"
    assert "at" not in p["occurrence"]


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("gave paracetamol 5 ml yesterday at 7:30 in the evening", "2026-12-21T18:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 7 in the evening", "2026-12-21T18:00:00Z"),
        ("gave paracetamol 5 ml yesterday evening at 7:30", "2026-12-21T18:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 7:30 in the morning", "2026-12-21T06:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 3:30 in the afternoon", "2026-12-21T14:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 10:30 at night", "2026-12-21T21:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 19:30 in the evening", "2026-12-21T18:30:00Z"),
        ("gave paracetamol 5 ml yesterday at 7:30 pm in the evening", "2026-12-21T18:30:00Z"),
        ("doliprane 5 ml hier à 7h30 du soir", "2026-12-21T18:30:00Z"),
        ("doliprane 5 ml hier à 7:30 du soir", "2026-12-21T18:30:00Z"),
        ("doliprane 5 ml hier à 7h du soir", "2026-12-21T18:00:00Z"),
        ("doliprane 5 ml hier à 7h30 du matin", "2026-12-21T06:30:00Z"),
        ("doliprane 5 ml hier à 3h30 de l'après-midi", "2026-12-21T14:30:00Z"),
        ("doliprane 5 ml hier à 3h30 de l’après-midi", "2026-12-21T14:30:00Z"),
        ("doliprane 5 ml hier à 10h30 du soir", "2026-12-21T21:30:00Z"),
        ("doliprane 5 ml hier soir à 19h30", "2026-12-21T18:30:00Z"),
        ("paracetamol 5 ml ayer a las 7:30 de la tarde", "2026-12-21T18:30:00Z"),
        ("paracetamol 5 ml ayer a las 7 de la tarde", "2026-12-21T18:00:00Z"),
        ("paracetamol 5 ml ayer a las 7:30 de la mañana", "2026-12-21T06:30:00Z"),
        ("paracetamol 5 ml ayer a las 10:30 de la noche", "2026-12-21T21:30:00Z"),
        ("paracetamol 5 ml ayer a las 7:30 pm", "2026-12-21T18:30:00Z"),
    ],
)
def test_a_day_part_beside_a_clock_time_is_applied_when_unambiguous(text, at):
    assert_clear_at(text, "medicine", at)


@pytest.mark.parametrize(
    "text",
    [
        "gave paracetamol 5 ml yesterday at 7:30 am in the evening",
        "gave paracetamol 5 ml yesterday at 7:30 pm in the morning",
        "gave paracetamol 5 ml yesterday at 19:30 in the morning",
        "gave paracetamol 5 ml yesterday at 12:30 in the morning",
        "gave paracetamol 5 ml yesterday at 12:30 at night",
        "gave paracetamol 5 ml yesterday at 3:30 at night",
        "gave paracetamol 5 ml yesterday at 3:30 in the evening and in the morning",
        "gave paracetamol 5 ml last night at 7:30",
        "doliprane 5 ml hier à 19h30 du matin",
        "doliprane 5 ml hier à 12h30 du matin",
        "doliprane 5 ml la nuit dernière à 7h30",
        "paracetamol 5 ml ayer a las 15:30 de la mañana",
        "paracetamol 5 ml ayer a las 7:30 am de la tarde",
    ],
)
def test_a_day_part_that_does_not_fit_the_clock_asks_and_never_gives_a_morning_time(text):
    p = only(text)
    assert p["status"] == "needs_decision", text
    assert "at" not in p["occurrence"], (text, p["occurrence"])
    assert p["question"]["prompt"].startswith("Not understood"), (text, p["question"]["prompt"])
    for option in p["question"]["options"]:
        assert "at" not in option["occurrence"], (text, option)


@pytest.mark.parametrize(
    ("text", "entry_type"),
    [
        ("bottle 120 ml", "feeding"),
        ("ate some compote", "feeding"),
        ("wet diaper", "diaper"),
        ("slept 90 min", "sleep"),
        ("woke up", "sleep"),
        ("temperature 38.2 C", "temperature"),
        ("bath", "hygiene"),
        ("vitamin D drops", "medicine"),
        ("weighs 8.2 kg", "growth"),
        ("vaccine", "vaccine"),
        ("doctor appointment", "appointment"),
    ],
)
@pytest.mark.parametrize(
    "when",
    ["yesterday at 7:30 pm", "yesterday at 7:30pm", "yesterday at 7.30 p.m"],
)
def test_every_entry_type_that_carries_a_time_reads_pm_with_minutes(text, entry_type, when):
    assert_clear_at(f"{text} {when}", entry_type, "2026-12-21T18:30:00Z")


@pytest.mark.parametrize(
    ("text", "entry_type", "at"),
    [
        ("biberon 120 ml hier à 7:30 pm", "feeding", "2026-12-21T18:30:00Z"),
        ("couche mouillée hier à 12:15 am", "diaper", "2026-12-20T23:15:00Z"),
        ("dormi 90 min hier à 7:30 PM", "sleep", "2026-12-21T18:30:00Z"),
        ("pañal sucio ayer a las 7:30 pm", "diaper", "2026-12-21T18:30:00Z"),
        ("durmió 90 min ayer a las 12:15 pm", "sleep", "2026-12-21T11:15:00Z"),
        ("biberón 120 ml ayer a las 7:30 de la tarde", "feeding", "2026-12-21T18:30:00Z"),
        ("bain hier à 7h30 du soir", "hygiene", "2026-12-21T18:30:00Z"),
        ("rdv médecin hier à 7:30 pm", "appointment", "2026-12-21T18:30:00Z"),
    ],
)
def test_french_and_spanish_sentences_read_pm_with_minutes(text, entry_type, at):
    assert_clear_at(text, entry_type, at)


def test_an_appointment_ahead_keeps_its_pm_time():
    p = only("doctor appointment at 7:30 pm")
    assert p["type"] == "appointment" and p["status"] == "clear"
    assert p["occurrence"] == {"precision": "exact", "at": "2026-12-22T18:30:00Z"}


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("forgot the vitamin D yesterday at 7:30 pm", "2026-12-21T18:30:00Z"),
        ("didn't give the ibuprofen yesterday at 12:15 am", "2026-12-20T23:15:00Z"),
        ("n'a pas pris le doliprane hier à 7:30 pm", "2026-12-21T18:30:00Z"),
        ("no tomó el jarabe ayer a las 7:30 de la tarde", "2026-12-21T18:30:00Z"),
    ],
)
def test_the_time_is_carried_the_same_way_when_the_type_is_asked(text, at):
    p = only(text)
    assert p["type"] is None and p["question"]["kind"] == "choose_type"
    assert p["when_question"] is None
    assert p["occurrence"] == {"precision": "exact", "at": at}


def test_an_impossible_clock_is_asked_when_the_type_is_asked_too():
    p = only("forgot the vitamin D yesterday at 19:30 am")
    assert p["type"] is None and "at" not in p["occurrence"]
    assert p["when_question"]["prompt"].startswith("Not understood")


@pytest.mark.parametrize(
    "text",
    [
        "slept one hour forty",
        "slept an hour forty-five",
        "slept an hour and ten minutes",
        "slept less than an hour",
        "slept almost 90 min",
        "slept 1 to 2 hours",
        "dormi une heure quarante",
        "dormi presque une heure",
        "durmió una hora cuarenta",
        "durmió casi una hora",
    ],
)
def test_an_unread_sleep_length_is_asked_as_a_length_not_as_a_time(text):
    p = only(text)
    assert p["type"] == "sleep" and p["status"] == "needs_decision"
    prompt = p["question"]["prompt"]
    assert prompt.startswith("Not understood")
    assert "When did this happen?" not in prompt
    assert "length" in prompt
    (option,) = p["question"]["options"]
    assert option["label"] == "Save without the length"
    assert option["occurrence"] == {"precision": "exact"}
    assert "duration_min" not in p["values"]
    assert {
        "field": "duration_min",
        "kind": "number",
        "label": "How long, in minutes? (optional)",
    } in p["followups"]


def test_an_unread_length_and_an_unread_time_are_both_asked_in_their_own_words():
    p = only("slept one hour forty yesterday evening")
    prompt = p["question"]["prompt"]
    assert "length" in prompt and "When did this happen?" in prompt
    assert any(f["field"] == "duration_min" for f in p["followups"])


def test_a_read_sleep_length_has_no_length_follow_up_and_stays_clear():
    p = only("slept 90 min")
    assert p["status"] == "clear"
    assert all(f["field"] != "duration_min" for f in p["followups"])
    q = only("slept")
    assert all(f["field"] != "duration_min" for f in q["followups"])
