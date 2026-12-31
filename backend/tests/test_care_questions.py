"""Specs 144 and 149: questions, the handover and the doctor's page on invented entries. Pure."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import care_facts as facts
from app import care_questions as questions

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 31, 15, 30, tzinfo=UTC)  # 16:30 in Paris


def fact(entry_id, entry_type, at=None, on=None, **values):
    return facts.Fact(
        entry_id, entry_type, datetime.fromisoformat(at + "+00:00") if at else None,
        date.fromisoformat(on) if on else None, values,
    )  # fmt: skip


JOURNAL = [
    fact(
        "dose",
        "medicine",
        "2026-12-31T12:10:00",
        kind="medicine",
        name="Doliprane",
        amount="2.5",
        unit="ml",
    ),
    fact("earlier", "medicine", "2026-12-31T06:00:00", kind="medicine", name="paracetamol"),
    fact("milk", "feeding", "2026-12-31T08:30:00", kind="bottle", amount_ml="180"),
    fact("bare", "feeding", "2026-12-31T14:00:00", kind="bottle"),
    fact(
        "pear",
        "feeding",
        "2026-12-03T11:00:00",
        kind="solid",
        foods=["pear 🍐", "rice"],
        meal="lunch",
    ),
    fact("on", "sleep", "2026-12-30T19:30:00", phase="started", part="night"),
    fact("up", "sleep", "2026-12-31T05:50:00", phase="ended", part="night"),
    fact("nap", "sleep", "2026-12-31T12:00:00", duration_min=80, part="nap"),
    fact("both", "diaper", "2026-12-31T09:00:00", kind="both"),
    fact("toux", "symptom", on="2026-12-20", name="toux"),
    fact("next", "vaccine", on="2027-01-20", name="synthetic-vaccine", status="planned"),
]


def ask(text, journal=JOURNAL, now=NOW):
    request = questions.by_rules(text)
    assert request, text
    return facts.answer(request, journal, questions.period_of(request, now, PARIS), now, PARIS)


@pytest.mark.parametrize(
    ("text", "said", "ids"),
    [
        ("When was the last Doliprane?", "Last Doliprane: today at 13:10 (3 h 20 ago). Doliprane, 2.5 ml.", ["dose"]),
        ("¿cuándo fue el último doliprane?", "Last Doliprane: today at 13:10 (3 h 20 ago). Doliprane, 2.5 ml.", ["dose"]),
        ("How much milk today?", "180 ml today, from 1 entry with an amount. 1 more without an amount.", ["milk"]),
        ("How many bottles today?", "2 bottles recorded today.", ["milk", "bare"]),
        ("combien de couches aujourd'hui ?", "1 diaper recorded today.", ["both"]),
        ("When was the last dirty diaper?", "Last dirty diaper: today at 10:00 (6 h 30 ago). Both.", ["both"]),
        ("How did he sleep last night?", "10 h 20 last night.", ["on", "up"]),
        ("How many naps today?", "1 nap recorded today.", ["nap"]),
        ("Has he had pear?", "Yes, recorded once. On 2026-12-03 at 12:00.", ["pear"]),
        ("when was the first cough", "First cough: on 2026-12-20, time not recorded. Toux.", ["toux"]),
        ("What did he eat yesterday?", "Nothing recorded for meals and feeds yesterday.", []),
        ("Has he had kiwi?", "Nothing recorded under the name “kiwi” in the journal.", []),
    ],
)  # fmt: skip
def test_the_answer_is_worked_out_from_the_entries(text, said, ids):
    answer = ask(text)
    assert (answer.text, answer.entry_ids) == (said, ids)


@pytest.mark.parametrize(
    "text",
    [
        "What should I cook tonight?",
        "How much milk since the last Doliprane?",  # two kinds: not something the rules understand
        "When was the last Doliprane before the nap?",
        "How many bottles with cereal today?",
        "Did we call the clinic about the appointment yesterday?",
    ],
)
def test_the_rules_say_nothing_when_a_word_was_not_understood(text):
    assert questions.by_rules(text) == {}


@pytest.mark.parametrize(
    "text",
    [
        "Can I give another Doliprane?",
        "Puis-je redonner du doliprane ?",
        "¿puedo dar más doliprane?",
    ],
)
def test_a_question_for_advice_gets_the_last_dose_only(text):
    assert questions.asks_advice(text)
    assert questions.by_rules(text) == {"want": "last", "type": "medicine", "name": "Doliprane"}


@pytest.mark.parametrize(
    ("extra", "doubt"),
    [
        (fact("x", "medicine", on="2026-12-31", kind="medicine", name="Doliprane"), True),
        (fact("x", "medicine", kind="medicine", name="Doliprane"), True),
        (fact("x", "medicine", "2026-12-31T14:00:00", kind="medicine"), True),
        (fact("x", "medicine", "2026-12-31T11:00:00", kind="medicine"), False),
        (fact("x", "medicine", on="2026-12-30", kind="medicine", name="Doliprane"), False),
        (fact("x", "medicine", "2026-12-31T14:00:00", kind="medicine", name="ibuprofen"), False),
        (fact("x", "medicine", "2026-12-31T14:00:00", kind="vitamin"), False),
    ],
)  # fmt: skip
def test_a_dose_that_may_be_later_is_always_said(extra, doubt):
    answer = ask("When was the last Doliprane?", [*JOURNAL, extra])
    assert answer.text.startswith("Last Doliprane: today at 13:10")
    assert ("may be a later one" in answer.text) is doubt and ("x" in answer.entry_ids) is doubt


def test_a_planned_vaccine_is_not_one_that_was_given():
    assert "Nothing recorded" in ask("When was the last vaccine?").text


def test_a_night_with_unknown_time_awake_and_an_open_one_are_said():
    waking = fact("w", "sleep", "2026-12-31T01:00:00", part="waking")
    assert (
        "time awake whose length was not recorded"
        in ask("How did he sleep last night?", [*JOURNAL, waking]).text
    )
    lost = [f for f in JOURNAL if f.entry_id != "on"]
    assert "No sleep with a length" in ask("How did he sleep last night?", lost).text
    earlier = fact("o", "sleep", "2026-12-28T19:30:00", phase="started", part="night")
    assert "1 night is incomplete" in ask("How did he sleep this week?", [*JOURNAL, earlier]).text


def test_a_day_with_23_hours_counts_real_time():
    zone_day = datetime(2026, 3, 29, 12, tzinfo=UTC)
    night = [
        fact("a", "sleep", "2026-03-28T19:00:00", phase="started", part="night"),
        fact("b", "sleep", "2026-03-29T05:00:00", phase="ended", part="night"),
    ]
    assert ask("How did he sleep last night?", night, zone_day).text == "10 h 00 last night."


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Did she get her vitamin D?", True), ("when was the last bath", True), ("Quand a-t-il dormi ?", True),
        ("¿cuánta leche hoy?", True), ("wet diaper at 9:00", False), ("bottle 180 ml", False), ("dodo à 13h", False),
    ],
)  # fmt: skip
def test_a_question_is_told_from_an_entry(text, found):
    assert questions.is_question(text) is found


def test_a_model_cannot_ask_for_what_the_parent_did_not_name():
    asked = "Has he eaten kiwi?"
    assert (
        questions.checked({"want": "ever", "type": "feeding", "name": "kiwi"}, asked)["name"]
        == "kiwi"
    )
    assert questions.checked({"want": "ever", "type": "feeding", "name": "peanut"}, asked) == {}
    assert questions.checked({}, asked) == {}
    assert questions.checked({"want": "usual", "type": "diaper"}, "diapers?")["want"] == "list"


@pytest.mark.parametrize(
    ("asked", "model", "kept"),
    [
        # The period, the kind and the medicine the parent named stand, whatever the model says.
        ("roughly how much milk went down yesterday", {"want": "total", "type": "feeding", "period": "today"}, {"period": "yesterday"}),
        ("combien de lait environ cette semaine", {"want": "total", "type": "feeding"}, {"period": "7_days"}),
        ("roughly how many dirty diapers today", {"want": "count", "type": "diaper", "kind": "wet"}, {"kind": "dirty"}),
        ("any idea when the last doliprane was", {"want": "last", "type": "medicine"}, {"name": "Doliprane"}),
        ("any idea when the last vitamin D was", {"want": "last", "type": "medicine"}, {"name": "vitamin D"}),
        ("any idea when the last cough was", {"want": "last", "type": "symptom"}, {"name": "cough"}),
        # A kind the parent did not say is not looked for alone.
        ("roughly how many diapers so far", {"want": "count", "type": "diaper", "kind": "wet"}, {"want": "count", "type": "diaper"}),
        ("any idea when the last tylenol was", {"want": "last", "type": "medicine", "name": "tylenol"}, {"name": "tylenol"}),
    ],
)  # fmt: skip
def test_what_the_parent_said_stands_over_the_model(asked, model, kept):
    found = questions.checked(model, asked)
    assert found and {k: found.get(k) for k in kept} == kept
    assert "kind" not in found or found["kind"] in kept.values()


@pytest.mark.parametrize(
    ("asked", "model"),
    [
        # How much, how many, first and last are not exchanged.
        ("roughly how much milk today", {"want": "count", "type": "feeding", "period": "today"}),
        ("roughly how many bottles today", {"want": "total", "type": "feeding", "period": "today"}),
        ("roughly how many bottles today", {"want": "last", "type": "feeding", "period": "today"}),
        ("combien de lait environ aujourd'hui", {"want": "count", "type": "feeding"}),
        ("has he really had any kiwi", {"want": "last", "type": "feeding", "name": "kiwi"}),
        ("how much milk was the last bottle", {"want": "last", "type": "feeding"}),
        # Two things in one question are not reduced to one.
        ("roughly how many bottles and diapers today", {"want": "count", "type": "diaper", "period": "today"}),
        ("roughly how many bottles, naps, diapers today", {"want": "count", "type": "sleep", "period": "today"}),
        ("has he eaten kiwi or mango", {"want": "ever", "type": "feeding", "name": "kiwi"}),
        ("a-t-il deja mange du kiwi ou de la mangue", {"want": "ever", "type": "feeding", "name": "kiwi"}),
        ("ha comido kiwi o mango", {"want": "ever", "type": "feeding", "name": "kiwi"}),
        ("roughly how many wet and dirty diapers today", {"want": "count", "type": "diaper", "kind": "wet"}),
        ("roughly how many wet diapers plus naps", {"want": "count", "type": "diaper"}),
        ("roughly how much milk since Monday", {"want": "total", "type": "feeding", "period": "7_days"}),
        ("how much milk went down this morning", {"want": "total", "type": "feeding", "period": "today"}),
        ("how many diapers in the last 3 days", {"want": "count", "type": "diaper", "period": "7_days"}),
        ("combien de couches avant-hier", {"want": "count", "type": "diaper", "period": "yesterday"}),
        ("milk today compared with yesterday", {"want": "total", "type": "feeding", "period": "today"}),
        ("roughly how many wet diapers today", {"want": "count", "type": "feeding", "period": "today"}),
        ("any idea when the last bottle was", {"want": "first", "type": "feeding"}),
        ("last doliprane or ibuprofen", {"want": "last", "type": "medicine", "name": "doliprane"}),
        ("any idea when the last doliprane was", {"want": "last", "type": "medicine", "name": "last"}),
    ],
)  # fmt: skip
def test_a_model_that_answers_another_question_is_not_used(asked, model):
    assert questions.checked(model, asked) == {}


@pytest.mark.parametrize(
    "text",
    [
        "How many wet and dirty diapers today?",
        "¿Cuántos pañales mojados y sucios hoy?",
        "When was the last bottle or nap?",
        "Combien de biberons et de couches aujourd'hui ?",
    ],
)
def test_the_rules_do_not_reduce_two_things_to_one_either(text):
    assert questions.by_rules(text) == {}


def test_what_was_not_looked_at_is_never_told_as_first_or_never():
    day = date(2026, 12, 1)
    period = facts.Period("since 2026-12-01", datetime(2026, 12, 1, tzinfo=UTC), NOW)

    def told(**request):
        return facts.answer(request, JOURNAL, period, NOW, PARIS, day).text

    assert told(want="first", type="feeding", name="pear").startswith(
        "First pear since 2026-12-01: "
    )
    assert told(want="ever", type="feeding", name="kiwi") == (
        "Nothing recorded under the name “kiwi” since 2026-12-01."
    )
    assert "First since 2026-12-01 " in told(want="ever", type="feeding")


# --- handover and the doctor's page ---


def sections(since_hours, journal=JOURNAL, due=()):
    found = facts.handover(journal, NOW - timedelta(hours=since_hours), NOW, PARIS, list(due))
    return {s["title"]: s["lines"] for s in found}


def test_the_handover_fits_what_the_other_parent_needs():
    found = sections(8, due=[{"name": "vitamin D", "said": "due now"}])
    assert found["Medicines"] == ["today at 13:10: Doliprane, 2.5 ml"]
    assert found["Food and milk"] == ["today at 09:30: bottle, 180 ml", "today at 15:00: bottle"]
    assert found["Sleep"] == ["Nap until 14:20, 1 h 20"]
    assert found["Next"] == ["vitamin D: due now"]


def test_every_medicine_is_listed_and_what_is_missing_is_named():
    many = [
        fact(
            f"m{n}", "medicine", f"2026-12-31T{n:02d}:00:00", kind="medicine", name=f"synthetic {n}"
        )
        for n in range(1, 15)
    ]
    assert len(sections(23, many)["Medicines"]) == 14
    found = sections(1)
    assert found["Medicines"] == ["None recorded since 15:30"]
    assert found["Diapers"] == ["None recorded since 15:30. Last one today at 10:00"]


def test_the_child_who_is_asleep_now_is_said_to_be():
    asleep = fact("s", "sleep", "2026-12-31T15:00:00", phase="started")
    assert sections(8, [*JOURNAL, asleep])["Sleep"][0] == "Asleep since 16:00"
    awake = fact("t", "sleep", "2026-12-31T15:20:00", phase="ended")
    assert not sections(8, [*JOURNAL, asleep, awake])["Sleep"][0].startswith("Asleep")


def test_the_doctors_page_has_only_what_was_chosen_and_names_the_empty_days():
    page = facts.doctor(
        JOURNAL,
        ["medicines", "feeding", "sleep"],
        date(2026, 12, 29),
        date(2026, 12, 31),
        NOW,
        PARIS,
    )
    assert [s["part"] for s in page] == ["medicines", "feeding", "sleep"]
    medicines, feeding, sleep = page
    assert medicines["rows"] == [
        ["2026-12-31", "07:00", "paracetamol, amount not recorded"],
        ["2026-12-31", "13:10", "Doliprane, 2.5 ml"],
    ]
    assert feeding["rows"] == [["2026-12-31", "2", "180 ml (1 with an amount)", ""]]
    assert feeding["days_without"] == sleep["days_without"] == ["2026-12-29", "2026-12-30"]
    assert sleep["rows"] == [["2026-12-31", "10 h 20", "1 h 20 (1)"]]


def test_a_cut_list_says_how_much_is_missing(monkeypatch):
    monkeypatch.setattr(facts, "MOST_LINES", 1)
    (part,) = facts.doctor(
        JOURNAL, ["medicines"], date(2026, 12, 31), date(2026, 12, 31), NOW, PARIS
    )
    assert len(part["rows"]) == 1 and part["missing"] == 1
