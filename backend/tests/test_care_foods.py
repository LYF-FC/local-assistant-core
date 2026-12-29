"""Spec 134: the food history as a pure function."""

import itertools
from datetime import date

import pytest

from app.care_foods import food_identity, history

D = [date(2026, 12, day) for day in range(1, 32)]


def names(foods):
    return [f["name"] for f in foods]


@pytest.mark.parametrize(
    "same",
    [
        ("carrot", "Carrots", "some carrots", "a bit of carrot"),
        ("carotte", "Carottes", "des carottes", "un peu de carotte"),
        ("plátano", "platano", "un poco de plátano", "Plátanos"),
        ("carotte", "carottes 🥕", "🥕 carotte"),
        ("navet", "navets \U0001fadc"),
        ("oeuf", "l'oeuf", "l’oeuf", "d'oeuf"),
    ],
)
def test_the_same_food_written_differently_is_one_food(same):
    assert len({food_identity(name) for name in same}) == 1


@pytest.mark.parametrize(
    "a, b",
    [("peanut", "pea"), ("rice", "rice milk"), ("egg white", "egg"), ("lait", "lait de coco")],
)
def test_different_foods_stay_apart(a, b):
    assert food_identity(a) != food_identity(b)


@pytest.mark.parametrize("name", ["la", "some", "de la", "un", "s"])
def test_a_name_made_only_of_small_words_is_kept(name):
    assert food_identity(name)


def test_the_five_foods_eaten_longest_ago_come_first():
    servings = [(D[i], [f"food{i}"]) for i in range(7)] + [(D[9], ["food0"])]
    result = history(servings, set())
    assert names(result["longest_ago"]) == ["food1", "food2", "food3", "food4", "food5"]
    assert result["total"] == 7


def test_first_last_and_count_do_not_depend_on_the_order_of_entry():
    result = history([(D[5], ["Pear"]), (D[1], ["pears"]), (None, ["pear"])], set())
    assert result["longest_ago"] == [
        {"name": "Pear", "first_on": "2026-12-02", "last_on": "2026-12-06", "times": 3}
    ]
    assert result["offered_once"] == [] and result["undated"] == []


def test_one_meal_counts_a_food_once():
    assert history([(D[0], ["pear", "Pears"])], set())["offered_once"][0]["times"] == 1


@pytest.mark.parametrize("symptom", [D[3], D[4]])
def test_a_symptom_the_same_or_next_day_sets_the_food_apart(symptom):
    result = history([(D[3], ["egg"]), (D[1], ["pear"])], {symptom})
    assert names(result["symptom_noted"]) == ["egg"]
    # It is never among the foods "not eaten for the longest time", which could read as a suggestion.
    assert names(result["longest_ago"]) == ["pear"] and names(result["offered_once"]) == ["pear"]


@pytest.mark.parametrize("symptom", [D[2], D[5]])
def test_a_symptom_before_or_later_does_not(symptom):
    assert history([(D[3], ["egg"])], {symptom})["symptom_noted"] == []


def test_only_the_latest_serving_is_compared():
    servings = [(D[3], ["egg"]), (D[8], ["egg"])]
    assert history(servings, {D[3]})["symptom_noted"] == []
    assert names(history(servings, {D[3], D[9]})["symptom_noted"]) == ["egg"]


def test_a_food_without_any_date_is_listed_apart_and_never_dated():
    result = history([(None, ["kiwi"])], {D[0]})
    assert result["undated"] == ["kiwi"] and result["total"] == 1
    assert result["longest_ago"] == [] and result["offered_once"] == []


def test_nothing_recorded():
    assert history([], set()) == {
        "total": 0,
        "longest_ago": [],
        "offered_once": [],
        "symptom_noted": [],
        "undated": [],
    }


def test_the_shown_name_never_depends_on_the_order_the_meals_arrive_in():
    servings = [
        (D[1], ["pear"]),
        (D[4], ["Pears"]),
        (D[4], ["pear 🍐"]),
        (None, ["PEAR"]),
        (None, ["pears"]),
    ]
    shown = {
        history(order, set())["longest_ago"][0]["name"]
        for order in itertools.permutations(servings)
    }
    assert shown == {"pear 🍐"}


def test_a_food_that_is_only_an_emoji_is_a_food_of_its_own():
    result = history([(D[0], ["🍌"]), (D[1], ["🍎"])], set())
    assert names(result["longest_ago"]) == ["🍌", "🍎"]
