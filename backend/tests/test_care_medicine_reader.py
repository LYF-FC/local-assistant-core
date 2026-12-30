"""Spec 129: a medicine keeps its name, a dose that was not surely given is asked, and odd amounts are shown again.

Unit level, no database, no model. The phrases differ on purpose from the examples in the specification."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as proposals
from app import care_types as t

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # 16:00 in Paris
NINE = {"precision": "exact", "at": "2026-12-22T08:00:00Z"}


def run(text):
    return proposals.propose(text, NOW, PARIS)


def only(text):
    (p,) = run(text)
    return p


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("gave ibuprofen 4 ml at 9:00", "Ibuprofen"),
        ("a pris 4 ml d'ibuprofène à 9h", "Ibuprofen"),
        ("le di 4 ml de apiretal a las 9:00", "Apiretal"),
        ("sirop DAFALGAN 4 ml à 9h", "Dafalgan"),
        ("Tylenol 4 ml at 9:00", "Tylenol"),
        ("Efferalgan, 4 ml, à 9h", "Efferalgan"),
    ],
)
def test_the_name_amount_and_time_are_all_kept(text, name):
    p = only(text)
    assert p["status"] == "clear" and p["occurrence"] == NINE
    assert p["values"] == {"kind": "medicine", "name": name, "amount": "4", "unit": "ml"}
    assert p["followups"] == []


@pytest.mark.parametrize(
    "text",
    [
        "gave medicine at 9:00",
        "sirop 4 ml à 9h",
        "le di gotas a las 9:00",
        "vitamine à 9h",
        "Nurofen Doliprane 4 ml à 9h",  # two medicines in one line: neither is picked
    ],
)
def test_a_medicine_without_one_clear_name_is_never_clear(text):
    p = only(text)
    assert p["type"] == "medicine" and "name" not in p["values"]
    assert p["status"] == "needs_decision"
    assert p["followups"] == [{"field": "name", "kind": "text", "label": "Which medicine was it?"}]


@pytest.mark.parametrize(
    "text",
    [
        "we need to give her ibuprofen at 9:00",
        "Calpol 4 ml due at 9:00",
        "Give Calpol 4 ml at 9:00",
        "she'll have paracetamol at 9:00",
        "he was supposed to get Advil at 9:00",
        "remember to give the vitamin D at 9:00",
        "next dose paracetamol 9:00",
        "on doit lui donner 4 ml de Nurofen à 9h",
        "il aurait dû prendre son Efferalgan à 9h",
        "donner la vitamine D à 9h",
        "Doliprane prévu à 9h",
        "à donner à 9h : Dafalgan 4 ml",
        "il faut refaire du Doliprane à 9h",
        "si besoin Doliprane 4 ml",
        "tiene que tomar el jarabe a las 9:00",
        "hay que darle Dalsy a las 9:00",
        "vamos a darle apiretal a las 9:00",
        "le toca el paracetamol a las 9:00",
        "biberon à donner à 9h",
        "maybe paracetamol 4 ml at 9:00",
        "je crois qu'il a pris du Doliprane à 9h",
        "quizás tomó paracetamol a las 9:00",
        "almost gave ibuprofen at 9:00",
        "did she get her paracetamol at 9:00?",
        "Doliprane à 9h ?",
    ],
)
def test_a_dose_or_feed_that_was_not_surely_given_is_asked(text):
    p = run(text)[-1] if ":" in text and "donner à" in text else only(text)
    assert p["status"] == "needs_decision" and p["type"] is None and p["values"] == {}
    assert p["question"]["kind"] == "choose_type"
    assert p["question"]["options"][0] == "observation"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("donné Doliprane 4 ml à 9h", "medicine"),
        ("a pris du Nurofen à 9h", "medicine"),
        ("gave paracetamol at 9:00", "medicine"),
        ("going to sleep at 9:00", "sleep"),
        ("rdv prévu à 9h", "appointment"),
        ("vaccin rappel à 9h", "vaccine"),
        ("mange de la purée à 9h", "feeding"),
        ("almost finished the bottle at 9:00", "feeding"),
        ("sieste à la crèche à 9h", "sleep"),
    ],
)
def test_ordinary_entries_stay_clear(text, kind):
    p = only(text)
    assert p["type"] == kind and p["status"] == "clear" and p["occurrence"] == NINE


@pytest.mark.parametrize(
    ("text", "field", "value", "said"),
    [
        ("Doliprane 35 ml à 9h", "amount", "35", "“35 ml”"),
        ("ibuprofen 4000 mg at 9:00", "amount", "4000", "“4000 mg”"),
        ("vitamin D 300 drops at 9:00", "amount", "300", "“300 drops”"),
        ("biberon 900 ml à 9h", "amount_ml", "900", "“900 ml”"),
        ("temperature 44.5 C at 9:00", "value", "44.5", "“44.5 °C”"),
        ("fièvre 31 à 9h", "value", "31", "“31 °C”"),
    ],
)
def test_a_value_far_from_the_usual_is_shown_again_and_kept_only_on_yes(text, field, value, said):
    p = only(text)
    assert p["status"] == "needs_decision" and p["values"][field] == value
    prompt = p["question"]["prompt"]
    assert "Check the " in prompt and said in prompt and prompt.endswith("Is it right?")
    assert [o["label"] for o in p["question"]["options"]] == ["Yes, keep it"]
    # The question is about typing. It gives no advice.
    assert not any(w in prompt.lower() for w in ("dose", "maximum", "too much", "safe", "doctor"))


@pytest.mark.parametrize(
    "text",
    [
        "Doliprane 20 ml à 9h",
        "biberon 350 ml à 9h",
        "temperature 41 C at 9:00",
        "temperature 34 C at 9:00",
    ],
)
def test_values_up_to_the_limit_are_not_asked(text):
    assert only(text)["status"] == "clear"


def test_a_time_written_once_for_two_medicines_is_asked_for_the_first():
    first, second = run("Doliprane 4 ml et vitamine D à 9h")
    assert second["status"] == "clear" and second["occurrence"] == NINE
    assert first["values"]["name"] == "Doliprane" and first["status"] == "needs_decision"
    options = first["question"]["options"]
    assert options[0] == {"label": "The same time", "occurrence": NINE}
    assert [o["label"] for o in options[1:]] == ["Now (entry time)", "Time unknown"]


def test_separate_sentences_and_other_events_do_not_share_a_time():
    now, dated = run("Doliprane 4 ml. Vitamine D à 9h")
    assert now["status"] == "clear" and now["occurrence"] == {"precision": "exact"}
    assert dated["occurrence"] == NINE
    bottle, diaper = run("bottle 90 ml at 9:00, wet diaper")
    assert [bottle["status"], diaper["status"]] == ["clear", "clear"]


def test_amounts_after_a_comma_stay_with_their_event():
    p = only("a bu la moitié du biberon, 60 ml, à 9h")
    assert p["values"] == {"kind": "bottle", "amount_ml": "60"} and p["occurrence"] == NINE


@pytest.mark.parametrize(
    "text", ["nappy dry at 9:00", "couche sèche à 9h", "pañal seco a las 9:00"]
)
def test_a_dry_diaper_is_recorded_as_dry(text):
    p = only(text)
    assert p["status"] == "clear" and p["values"] == {"kind": "dry"}


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Doliprane", "paracétamol", True),
        ("Nurofen", "Ibuprofène 100", True),
        ("vitamine D", "Vitamin d", True),
        ("Synthetic Syrup", "synthetic  syrup", True),
        ("Doliprane", "Nurofen", False),
        ("vitamin D", "vitamin K", False),
        ("Synthetic Syrup", "Doliprane", False),
    ],
)
def test_names_of_the_same_medicine_compare_equal(one, other, same):
    assert (t.medicine_identity(one) == t.medicine_identity(other)) is same


@pytest.mark.parametrize("name", [None, "", "  ", 3, "Doliprane + Nurofen"])
def test_a_missing_or_double_name_has_no_identity(name):
    assert t.medicine_identity(name) is None


def test_every_clear_proposal_is_accepted_by_the_confirmation_rules():
    for text in ("Doliprane 4 ml à 9h", "couche sèche à 9h", "vitamine D 3 gouttes à 9h"):
        p = only(text)
        assert p["status"] == "clear"
        assert t.canonical_values(p["type"], p["values"]) == p["values"]
