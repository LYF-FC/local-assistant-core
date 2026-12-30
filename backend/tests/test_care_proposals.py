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


def test_a_bare_temperature_number_without_a_unit_is_confirmed_not_clear():
    (unit,) = run("temperature 38.5°C")
    assert unit["values"] == {"value": "38.5", "unit": "C"} and unit["status"] == "clear"
    (bare,) = run("fever 39")
    assert bare["type"] == "temperature" and bare["status"] == "needs_decision"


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
        "options": ["observation", *[x for x in t.ENTRY_TYPES if x != "observation"]],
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


# --- Spec 121 review items C1, C2, C3, C7, C8 -------------------------------------------------


def only(text):
    (p,) = run(text)
    return p


def asks_when(p):
    return (
        p["status"] == "needs_decision"
        and p["question"]["kind"] == "choose_occurrence"
        and {"precision": "exact"} in [o["occurrence"] for o in p["question"]["options"]]
    )


@pytest.mark.parametrize(
    ("text", "kind", "day"),
    [
        ("hier biberon 90 ml", "feeding", "2026-12-21"),
        ("yesterday bottle 90 ml", "feeding", "2026-12-21"),
        ("ayer biberón 90 ml", "feeding", "2026-12-21"),
        ("avant-hier biberon 90 ml", "feeding", "2026-12-20"),
        ("anteayer biberón 90 ml", "feeding", "2026-12-20"),
        ("day before yesterday bottle 90 ml", "feeding", "2026-12-20"),
        ("3 days ago bottle 90 ml", "feeding", "2026-12-19"),
        ("il y a 3 jours biberon 90 ml", "feeding", "2026-12-19"),
        ("hace 3 días biberón 90 ml", "feeding", "2026-12-19"),
        ("le 20/12 vaccin", "vaccine", "2026-12-20"),
        ("vaccine 20/12/2026", "vaccine", "2026-12-20"),
        ("vacuna el 20/12/26", "vaccine", "2026-12-20"),
        ("vaccine 2026-12-20", "vaccine", "2026-12-20"),
        ("vaccin le 12/20", "vaccine", "2026-12-20"),
    ],
)
def test_c1_a_day_without_a_time_is_date_only(text, kind, day):
    p = only(text)
    assert p["type"] == kind and p["status"] == "clear"
    assert p["occurrence"] == {"precision": "date_only", "on": day}
    t.OccurrenceInput.model_validate(p["occurrence"])


@pytest.mark.parametrize(
    ("text", "at"),
    [
        ("2 hours ago bottle 100 ml", "2026-12-22T13:00:00Z"),
        ("il y a 2 heures biberon 100 ml", "2026-12-22T13:00:00Z"),
        ("hace 2 horas biberón 100 ml", "2026-12-22T13:00:00Z"),
        ("bottle 100 ml 1h30 ago", "2026-12-22T13:30:00Z"),
        ("biberon 100 ml il y a 1 h 30 min", "2026-12-22T13:30:00Z"),
        ("bottle 100 ml 45 minutes ago", "2026-12-22T14:15:00Z"),
        ("hace 20 minutos biberón 100 ml", "2026-12-22T14:40:00Z"),
        ("hier biberon 90 ml à 8h", "2026-12-21T07:00:00Z"),
        ("le 20/12 biberon 90 ml à 8h", "2026-12-20T07:00:00Z"),
    ],
)
def test_c1_ago_expressions_and_dated_times_are_exact(text, at):
    p = only(text)
    assert p["status"] == "clear" and p["occurrence"] == {"precision": "exact", "at": at}


@pytest.mark.parametrize(
    "text",
    [
        "bottle at 8",
        "bottle at midnight",
        "biberon ce matin",
        "biberón esta noche",
        "bottle last night",
        "biberon 9h30",
        "bottle 25:99",
        "hier soir biberon 90 ml",
        "bottle half an hour ago",
        "vaccine 31/02",
        "vaccine on 20 december",
        "yesterday 2 hours ago bottle",
        "bottle 13 pm",
    ],
)
def test_c1_a_detected_but_unparsed_time_is_never_clear(text):
    p = only(text)
    assert asks_when(p), p
    assert "Not understood" in p["question"]["prompt"]


def test_c1_an_ambiguous_numeric_date_asks_with_both_readings():
    p = only("vaccine 03/04")
    assert p["status"] == "needs_decision"
    assert [o["occurrence"]["on"] for o in p["question"]["options"]] == ["2026-04-03", "2026-03-04"]


def test_c1_a_future_date_asks_and_an_appointment_may_be_in_the_future():
    p = only("vaccine 25/12")
    assert p["status"] == "needs_decision"
    assert p["question"]["options"][0]["occurrence"] == {
        "precision": "date_only",
        "on": "2025-12-25",
    }
    assert only("vaccine 25/12/2026")["status"] == "needs_decision"
    soon = only("appointment 25/12/2026")
    assert soon["status"] == "clear"
    assert soon["occurrence"] == {"precision": "date_only", "on": "2026-12-25"}


@pytest.mark.parametrize(
    "text",
    [
        "n'a pas pris son paracétamol",
        "no paracetamol today",
        "pas de fièvre",
        "no fever",
        "didn't eat his bottle",
        "sin fiebre",
        "no tomó el biberón",
        "sans doliprane",
        "never had a bottle",
        "il n'a pas bu de biberon 90 ml",
        "no temperature 38.5 C",
    ],
)
def test_c2_a_negated_sentence_is_never_clear_and_offers_observation_first(text):
    p = only(text)
    assert p["status"] == "needs_decision" and p["type"] is None and p["values"] == {}
    assert p["question"]["kind"] == "choose_type"
    assert p["question"]["options"][0] == "observation"


def test_c2_premiers_pas_is_not_a_negation():
    assert only("premiers pas à 10:00")["status"] == "clear"


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("slept 1 h 30 min", 90),
        ("dormi 2 heures 15 minutes", 135),
        ("sieste 1h30", 90),
        ("slept 2h30", 150),
        ("slept 2 hours", 120),
        ("slept 1 hour 5 minutes", 65),
        ("durmió 1 hora 20 minutos", 80),
        ("dormi 45 min", 45),
        ("nap 90 minutes", 90),
    ],
)
def test_c3_hours_and_minutes_combine(text, minutes):
    p = only(text)
    p["values"].pop("part", None)  # "nap" is named since spec 141
    assert p["type"] == "sleep" and p["status"] == "clear"
    assert p["values"] == {"duration_min": minutes}
    assert p["occurrence"] == {"precision": "exact"}


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("wet diaper 3", "3"),
        ("bottle 90 ml 5", "5"),
        ("wet diaper 5 min", "5"),
        ("slept 1.5 hours", "1.5"),
        ("temperature 38.5 F", "38.5"),
        ("biberon 90 ml 2 fois", "2"),
    ],
)
def test_c3_a_number_that_was_not_used_is_shown_as_not_understood(text, shown):
    p = only(text)
    assert p["status"] == "needs_decision" and p["question"]["kind"] == "choose_occurrence"
    assert p["question"]["prompt"].startswith("Not understood")
    assert f"“{shown}”" in p["question"]["prompt"]
    assert p["question"]["options"], p


def test_c3_understood_numbers_do_not_trigger_the_question():
    for text in (
        "bottle 120 ml at 14:30",
        "vitamin D 2 drops",
        "weighs 7.2 kg 65 cm",
        "fever 38.5 C",
    ):
        assert only(text)["status"] == "clear", text


def test_c7_unmatched_text_offers_every_type_with_observation_first():
    p = only("She looked at the snow")
    others = [x for x in t.ENTRY_TYPES if x != "observation"]
    assert p["question"]["options"] == ["observation", *others]
    assert len(p["question"]["options"]) <= 14


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Doliprane 2,5 ml à 8h", "Doliprane"),
        ("Efferalgan 2,5 ml à 8h", "Efferalgan"),
        ("Calpol 2.5 ml at 8:00", "Calpol"),
        ("Nurofen 2,5 ml à 8h", "Nurofen"),
    ],
)
def test_c7_common_brand_names_are_medicine_and_the_name_is_kept(text, name):
    p = only(text)
    assert p["type"] == "medicine" and p["status"] == "clear"
    assert p["values"] == {"kind": "medicine", "name": name, "amount": "2.5", "unit": "ml"}
    assert p["occurrence"] == {"precision": "exact", "at": "2026-12-22T07:00:00Z"}


@pytest.mark.parametrize("text", ["fièvre 38,5", "temperature 39", "fiebre 38.5"])
def test_c8_a_unitless_temperature_is_proposed_in_celsius_with_a_confirmation(text):
    p = only(text)
    assert p["type"] == "temperature" and p["status"] == "needs_decision"
    assert p["values"]["unit"] == "C" and p["values"]["value"] in {"38.5", "39"}
    assert "°C" in p["question"]["prompt"] and p["question"]["options"]
    t.ConfirmItem.model_validate(
        {"type": p["type"], "occurrence": p["occurrence"], "values": p["values"]}
    )


@pytest.mark.parametrize("text", ["temperature 100.4", "fever 12", "fièvre 101"])
def test_c8_an_implausible_unitless_temperature_asks_for_value_and_unit(text):
    p = only(text)
    assert p["type"] == "temperature" and p["status"] == "needs_decision"
    assert p["values"] == {}
    assert [f["field"] for f in p["followups"]] == ["value", "unit"]
    assert p["followups"][1]["options"] == ["C", "F"]
    assert "unit" in p["question"]["prompt"].lower()


# --- Refused, forgotten and weekday gaps (probe of c2d889f) ---------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "she refused her paracetamol",
        "forgot paracetamol",
        "missed the vitamin D",
        "skipped her medicine",
        "declined the bottle",
        "refuses her milk",
        "spat out the paracetamol",
        "she spit up her bottle",
        "threw up her Calpol",
        "vomited the bottle",
        "oublié le doliprane",
        "j'ai oublié la vitamine D",
        "a refusé son biberon",
        "elle a refusé le doliprane",
        "a recraché son sirop",
        "a vomi son biberon",
        "a sauté son biberon",
        "rechazó el biberón",
        "se negó a tomar el jarabe",
        "olvidó la vitamina D",
        "escupió el medicamento",
        "vomitó el biberón",
        "se saltó la toma de leche",
    ],
)
def test_refused_forgotten_or_spat_out_asks_with_observation_first(text):
    p = only(text)
    assert p["status"] == "needs_decision" and p["type"] is None and p["values"] == {}
    assert p["question"]["kind"] == "choose_type"
    assert p["question"]["options"][0] == "observation"


def test_vomiting_alone_and_ordinary_doses_are_still_clear():
    p = only("vomited at 14:00")
    assert p["type"] == "symptom" and p["status"] == "clear"
    assert only("gave paracetamol 2.5 ml at 8:00")["status"] == "clear"
    assert only("a pris son doliprane à 8h")["status"] == "clear"


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("vaccine monday", "2026-12-21"),
        ("lundi vaccin", "2026-12-21"),
        ("vacuna el lunes", "2026-12-21"),
        ("vaccine last Sunday", "2026-12-20"),
        ("vaccin dimanche dernier", "2026-12-20"),
        ("vacuna el domingo pasado", "2026-12-20"),
        ("paracetamol on Wednesday", "2026-12-16"),
        ("Doliprane mercredi", "2026-12-16"),
        ("vitamina D el sábado", "2026-12-19"),
    ],
)
def test_a_weekday_resolves_to_the_most_recent_one_and_asks_to_confirm(text, day):
    p = only(text)
    assert p["status"] == "needs_decision" and p["question"]["kind"] == "choose_occurrence"
    first = p["question"]["options"][0]["occurrence"]
    assert first == {"precision": "date_only", "on": day}
    assert "Not understood" not in p["question"]["prompt"]
    labels = [o["label"] for o in p["question"]["options"]]
    assert labels[-2:] == ["Now (entry time)", "Time unknown"]


def test_a_weekday_with_a_clock_time_is_exact_on_that_day():
    p = only("vaccine monday at 10:00")
    assert p["question"]["options"][0]["occurrence"] == {
        "precision": "exact",
        "at": "2026-12-21T09:00:00Z",
    }


def test_todays_weekday_offers_today_and_a_week_ago():
    p = only("vaccine tuesday")
    days = [o["occurrence"].get("on") for o in p["question"]["options"][:2]]
    assert days == ["2026-12-22", "2026-12-15"]


@pytest.mark.parametrize(
    "text",
    [
        "vaccine next monday",
        "vaccin lundi prochain",
        "vacuna el próximo lunes",
        "vaccine monday and friday",
        "vaccine monday yesterday",
        "vaccine monday 20/12",
        "appointment monday",
        "rdv lundi",
    ],
)
def test_an_unresolvable_weekday_is_shown_as_not_understood(text):
    p = only(text)
    assert p["status"] == "needs_decision"
    assert p["question"]["prompt"].startswith("Not understood")


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("dormi une heure et demie", 90),
        ("durmió hora y media", 90),
        ("slept an hour and a half", 90),
        ("slept 2 hours and a half", 150),
        ("dormi deux heures et demie", 150),
        ("durmió dos horas y media", 150),
        ("slept half an hour", 30),
        ("sieste d'une demi-heure", 30),
        ("durmió media hora", 30),
        ("dormi une heure", 60),
        ("slept an hour", 60),
        ("durmió una hora", 60),
        ("slept two hours", 120),
        ("slept an hour and a quarter", 75),
        ("dormi une heure et quart", 75),
        ("durmió una hora y cuarto", 75),
    ],
)
def test_worded_durations_are_read(text, minutes):
    p = only(text)
    p["values"].pop("part", None)  # "nap" is named since spec 141
    assert p["type"] == "sleep" and p["status"] == "clear"
    assert p["values"] == {"duration_min": minutes}


@pytest.mark.parametrize(
    "text", ["slept a few hours", "dormi quelques heures", "durmió algunas horas", "slept hours"]
)
def test_a_duration_word_nothing_understood_is_shown_as_not_understood(text):
    p = only(text)
    assert p["status"] == "needs_decision"
    assert p["question"]["prompt"].startswith("Not understood")
    assert p["values"] == {}


@pytest.mark.parametrize(
    "text, foods, meal",
    [
        ("He ate carrots and chicken for lunch", ["carrots", "chicken"], "lunch"),
        (
            "Il a mangé de la carotte et du poulet au déjeuner",
            ["de la carotte", "du poulet"],
            "lunch",
        ),
        ("Au petit-déjeuner il a mangé de la banane", ["de la banane"], "breakfast"),
        ("Comió zanahoria y pollo en el almuerzo", ["zanahoria", "pollo"], "lunch"),
        ("Il a mangé une compote au goûter", ["une compote"], "snack"),
        ("dinner: ate rice", ["rice"], "dinner"),
    ],
)
def test_the_meal_is_read_and_is_never_part_of_a_food(text, foods, meal):
    (p,) = run(text)
    assert p["values"] == {"kind": "solid", "foods": foods, "meal": meal}
    assert p["followups"] == []


def test_the_meal_is_asked_when_foods_are_written_without_it():
    (p,) = run("ate pear at 12:15")
    assert "meal" not in p["values"]  # never guessed from the time
    assert [(f["field"], f["options"]) for f in p["followups"]] == [
        ("meal", ["breakfast", "lunch", "snack", "dinner"])
    ]


def test_two_meals_or_a_lunch_beside_another_event_stay_apart():
    assert [p["values"].get("meal") for p in run("ate cake for lunch and pear for dinner")] == [
        "lunch",
        "dinner",
    ]
    assert [p["type"] for p in run("lunch and wet diaper")] == ["feeding", "diaper"]
