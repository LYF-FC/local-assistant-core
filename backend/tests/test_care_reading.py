"""Spec 143: the model proposes, the parent's words decide. Pure; every model answer here is invented."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_proposals as rules
from app.care_reading import combine

NOW = datetime(2026, 12, 31, 13, 30, tzinfo=UTC)  # 14:30 in Paris
PARIS = ZoneInfo("Europe/Paris")


def event(quote, entry_type, **more):
    return {"quote": quote, "type": entry_type, "happened": "yes", **more}


def read(text, *events, now=NOW):
    return combine(text, list(events), now, PARIS)


def labels(item):
    return [o if isinstance(o, str) else o["label"] for o in item["question"]["options"]]


def test_what_the_rules_alone_could_not_separate_is_read():
    text = "bottle 180 ml at 9:30 wet diaper at 10"
    assert rules.propose(text, NOW, PARIS)[0]["type"] is None
    first, second = read(
        text,
        event(
            "bottle 180 ml at 9:30", "feeding", kind="bottle", amount=180, unit="ml", time="09:30"
        ),
        event("wet diaper at 10", "diaper", kind="wet", time="10:00"),
    )
    assert (first["type"], first["status"]) == ("feeding", "clear")
    assert first["values"] == {"kind": "bottle", "amount_ml": "180"}
    # Both read "at 10" as this morning: 22:00 has not come yet.
    assert (second["type"], second["status"]) == ("diaper", "clear")
    assert second["occurrence"] == {"precision": "exact", "at": "2026-12-31T09:00:00Z"}
    assert [first["ref"], second["ref"]] == ["p1", "p2"]


def test_foods_without_a_verb_are_kept_and_only_when_the_parent_wrote_them():
    (item,) = read(
        "carrots and chicken at lunch",
        event(
            "carrots and chicken at lunch",
            "feeding",
            meal="lunch",
            foods=["carrots", "chicken", "rice"],
        ),
    )
    assert item["values"] == {"kind": "solid", "foods": ["carrots", "chicken"], "meal": "lunch"}
    assert item["status"] == "clear"


def test_half_a_banana_is_not_a_time():
    text = "half a banana and yogurt for breakfast"
    (item,) = read(text, event(text, "feeding", meal="breakfast", foods=["banana", "yogurt"]))
    assert item["values"]["foods"] == ["banana", "yogurt"] and item["status"] == "clear"


def test_the_two_readings_of_two_evening_hours_are_still_asked():
    (item,) = read(
        "bottle at 5",
        event("bottle at 5", "feeding", kind="bottle", time="17:00"),
        now=datetime(2026, 12, 31, 19, 0, tzinfo=UTC),
    )
    assert item["status"] == "needs_decision"
    assert labels(item)[:2] == ["05:00", "17:00"]


@pytest.mark.parametrize("amount", [25, 0.25, 5])
def test_a_medicine_amount_the_model_reads_differently_never_replaces_what_is_written(amount):
    (item,) = read(
        "doliprane 2.5 ml at 8am",
        event(
            "doliprane 2.5 ml at 8am",
            "medicine",
            name="doliprane",
            amount=amount,
            unit="ml",
            time="08:00",
        ),
    )
    assert item["values"]["amount"] == "2.5" and item["values"]["unit"] == "ml"
    assert item["status"] == "needs_decision" and "2.5" in item["question"]["prompt"]


def test_what_only_the_model_read_is_marked():
    (item,) = read(
        "bottle 120 ml", event("bottle 120 ml", "feeding", kind="bottle", amount=120, unit="ml")
    )
    assert item["model_only"] is False
    (item,) = read("bottle of 120", event("bottle of 120", "feeding", kind="bottle", amount=120))
    assert item["status"] == "clear" and item["model_only"] is True
    (item,) = read("had a wash", event("had a wash", "hygiene", kind="bath"))
    assert item["model_only"] is True


def test_an_amount_only_the_model_read_is_asked():
    (item,) = read(
        "Smecta one sachet at 8am",
        event(
            "Smecta one sachet at 8am",
            "medicine",
            name="Smecta",
            amount=1,
            unit="sachets",
            time="08:00",
        ),
    )
    assert item["values"] == {
        "kind": "medicine",
        "name": "Smecta",
        "amount": "1",
        "unit": "sachets",
    }
    assert item["question"]["prompt"] == "Read as 1 sachet. Is that right?"
    (bottle,) = read(
        "bottle of 180 at 9:30",
        event("bottle of 180 at 9:30", "feeding", kind="bottle", amount=180),
    )
    assert bottle["values"]["amount_ml"] == "180" and bottle["status"] == "clear"
    # In words, far from the usual, or not beside a bottle: asked.
    for text, amount, kind in (
        ("a bottle of one eighty", 180, "bottle"),
        ("bottle of 800", 800, "bottle"),
        ("drank 180", 180, "other"),
    ):
        (item,) = read(text, event(text, "feeding", kind=kind, amount=amount))
        assert item["status"] == "needs_decision", text


def test_a_medicine_name_the_parent_did_not_write_is_not_used():
    (item,) = read(
        "gave the syrup, drops", event("gave the syrup, drops", "medicine", name="Paracetamol")
    )
    assert "name" not in item["values"] and item["status"] == "needs_decision"


@pytest.mark.parametrize(
    ("text", "happened"),
    [
        ("il a pas voulu son doliprane", "no"),
        ("il a pas voulu son doliprane", "yes"),  # the rules see it even when the model does not
        ("gave doliprane at the doctor's request", "unsure"),
        ("he should take his doliprane", "yes"),
    ],
)
def test_what_may_not_have_happened_is_never_ready_to_save(text, happened):
    (item,) = read(text, {**event(text, "medicine", name="doliprane"), "happened": happened})
    assert item["type"] is None and item["status"] == "needs_decision"
    assert labels(item)[0] == "observation"
    assert item["values_by_type"]["medicine"]["name"] == "Doliprane"


@pytest.mark.parametrize(
    ("quote", "entry_type"),
    [
        ("de bonne humeur", "mood"),
        ("a bit strange", "symptom"),
        ("went to the clinic", "vaccine"),
        ("washed", "hygiene"),
    ],
)
def test_a_kind_without_any_detail_is_never_ready_to_save(quote, entry_type):
    items = read(
        f"réveillé à 6h50 {quote}",
        event("réveillé à 6h50", "sleep", phase="ended", time="06:50"),
        event(quote, entry_type),
    )
    assert items[0]["status"] == "clear"
    assert (
        items[1]["status"] == "needs_decision"
        and "without any detail" in items[1]["question"]["prompt"]
    )


def test_a_question_mark_after_the_quote_counts():
    (item,) = read(
        "Did she get her vitamin D?",
        event("Did she get her vitamin D", "medicine", name="vitamin D"),
    )
    assert item["type"] is None


def test_a_different_type_is_asked_and_keeps_both_readings():
    (item,) = read("biberon de 120 ml", event("biberon de 120 ml", "medicine", name="biberon"))
    assert item["type"] is None and labels(item) == ["medicine", "feeding", "observation"]
    assert item["values_by_type"]["feeding"] == {"kind": "bottle", "amount_ml": "120"}


def test_words_no_event_used_are_read_by_the_rules():
    text = "bottle 120 ml, then doliprane 3 ml. We called the clinic"
    items = read(text, event("bottle 120 ml", "feeding", kind="bottle", amount=120, unit="ml"))
    assert [i["type"] for i in items] == ["feeding", "medicine", None]
    assert items[1]["values"]["amount"] == "3"
    assert items[2]["source_text"] == "We called the clinic"


def test_an_event_the_rules_see_inside_a_quote_of_another_type_is_asked():
    text = "doliprane 3 ml, bottle 120 ml"
    items = read(text, event(text, "medicine", name="doliprane", amount=3, unit="ml"))
    assert "feeding" in [i["type"] for i in items]
    assert all(i["status"] == "needs_decision" for i in items if i["type"] == "feeding")


def test_an_invented_quote_is_dropped_and_nothing_else_is_a_failure():
    text = "wet diaper at 9:00"
    items = read(
        text,
        event("bottle 200 ml", "feeding", amount=200),
        event("wet diaper at 9:00", "diaper", kind="wet"),
    )
    assert [i["type"] for i in items] == ["diaper"]
    with pytest.raises(ValueError, match="quoted"):
        read(text, event("bottle 200 ml", "feeding", amount=200))
    with pytest.raises(ValueError, match="quoted"):
        read(text)


def test_a_quote_may_differ_in_case_and_spaces_only():
    (item,) = read("Couche   pipi à 10h", event("couche pipi à 10h.", "diaper", kind="wet"))
    assert item["source_text"] == "Couche   pipi à 10h" and item["status"] == "clear"


def test_the_same_event_twice_is_one():
    same = event("wet diaper at 9:00", "diaper", kind="wet")
    assert len(read("wet diaper at 9:00", same, same)) == 1


def test_a_time_the_model_changed_is_asked_with_the_written_one_first():
    (item,) = read(
        "bottle at 9:30", event("bottle at 9:30", "feeding", kind="bottle", time="09:00")
    )
    assert item["status"] == "needs_decision" and labels(item)[0] == "09:30"


def test_a_time_the_parent_did_not_write_is_not_used():
    (item,) = read("wet diaper", event("wet diaper", "diaper", kind="wet"))
    assert item["occurrence"] == {"precision": "exact"} and item["status"] == "clear"
    # The model says a time that is nowhere in the text: offered as a question, never taken.
    (item,) = read("wet diaper", event("wet diaper", "diaper", kind="wet", time="11:00"))
    assert item["occurrence"] == {"precision": "exact"} and item["status"] == "needs_decision"


def test_a_time_in_words_is_offered():
    (item,) = read(
        "slept from quarter to one until two",
        event("slept from quarter to one until two", "sleep", time="12:45", end_time="14:00"),
    )
    assert item["status"] == "needs_decision" and labels(item)[0] == "12:45"
    assert [f["field"] for f in item["followups"]] == ["duration_min"]


def test_one_time_for_two_medicines_is_asked_for_the_first():
    first, second = read(
        "doliprane and vitamin D at 8am",
        event("doliprane", "medicine", name="doliprane"),
        event("vitamin D at 8am", "medicine", name="vitamin D", time="08:00"),
    )
    assert first["status"] == "needs_decision" and labels(first)[0] == "The same time"
    assert second["occurrence"]["at"] == "2026-12-31T07:00:00Z"


def test_values_outside_the_usual_are_asked_whoever_read_them():
    (item,) = read(
        "a eu cent vingt millilitres de doliprane",
        event(
            "a eu cent vingt millilitres de doliprane",
            "medicine",
            name="doliprane",
            amount=120,
            unit="ml",
        ),
    )
    assert "Check the amount" in item["question"]["prompt"]


def test_every_proposal_has_the_shape_the_page_accepts():
    items = read(
        "bottle 180 ml at 9:30 and he laughed? then something",
        event("bottle 180 ml at 9:30", "feeding", amount=180, unit="ml", time="09:30"),
        event("he laughed", "milestone"),
    )
    for item in items:
        assert set(item) - {"values_by_type", "model_only"} == {
            "ref", "source_text", "note", "followups", "when_question",
            "type", "occurrence", "values", "status", "question",
        }  # fmt: skip
        assert len(item["followups"]) <= 4
        for question in (item["question"], item["when_question"]):
            assert question is None or len(question["prompt"]) <= 200


# --- the rules on their own ---


@pytest.mark.parametrize(
    ("text", "foods"),
    [
        ("lunch: carrots and chicken", ["carrots", "chicken"]),
        ("Déjeuner : carottes, poulet et riz", ["carottes", "poulet", "riz"]),
        ("cena - pasta", ["pasta"]),
    ],
)
def test_a_meal_with_its_foods_after_it_is_read(text, foods):
    (item,) = rules.propose(text, NOW, PARIS)
    assert item["values"]["foods"] == foods and item["status"] == "clear"


def test_the_rules_never_drop_foods_in_silence():
    (item,) = rules.propose("carrots and chicken at lunch", NOW, PARIS)
    assert (
        item["status"] == "needs_decision" and "carrots and chicken" in item["question"]["prompt"]
    )
    for plain in ("had lunch", "big lunch today", "lunch at 12:30"):
        assert rules.propose(plain, NOW, PARIS)[0]["status"] == "clear"


def test_the_rules_offer_the_hours_a_bare_number_can_mean():
    (item,) = rules.propose("wet diaper at 10", NOW, PARIS)
    assert item["status"] == "needs_decision" and labels(item) == [
        "10:00",
        "Now (entry time)",
        "Time unknown",
    ]
