"""Spec 134: the food history and the follow-ups as pure functions."""

import itertools
from datetime import UTC, date, datetime, timedelta

import pytest

from app.care_foods import Choice, Meal, Symptom, due_again, food_identity, gather, overview

D = [date(2026, 12, day) for day in range(1, 32)]
NOON = datetime(2026, 12, 20, 12, tzinfo=UTC)
LISTS = (
    "asked",
    "due",
    "paused",
    "excluded",
    "longest_ago",
    "offered_once",
    "symptom_noted",
    "undated",
)


def history(servings, symptom_days, choices=None, complete=True):
    symptoms = [Symptom(day, NOON, f"s{i}", "rash") for i, day in enumerate(sorted(symptom_days))]
    return overview(
        [Meal(day, foods) for day, foods in servings], symptoms, choices or {}, complete=complete
    )


def lunches(*meals, symptoms=(), choices=None, complete=True):
    return overview(
        [Meal(day, foods, True) for day, foods in meals],
        list(symptoms),
        choices or {},
        complete=complete,
    )


def chosen(name, action, number=1, at=NOON):
    return {food_identity(name): Choice(name, action, number, at)}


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
        {
            "name": "Pear",
            "first_on": "2026-12-02",
            "last_on": "2026-12-06",
            "times": 3,
            "decision": 0,
        }
    ]
    assert result["offered_once"] == [] and result["undated"] == []


def test_one_meal_counts_a_food_once():
    assert history([(D[0], ["pear", "Pears"])], set())["offered_once"][0]["times"] == 1


OFTEN = [(D[0], ["egg"]), (D[1], ["egg"])]  # with one more day, no longer a new food


@pytest.mark.parametrize("symptom", [D[3], D[4]])
def test_a_symptom_the_same_or_next_day_sets_a_known_food_apart(symptom):
    result = history([*OFTEN, (D[3], ["egg"]), (D[2], ["pear"])], {symptom})
    assert names(result["symptom_noted"]) == ["egg"]
    # It is never among the foods "not eaten for the longest time", which could read as a suggestion.
    assert "egg" not in names(result["longest_ago"]) + names(result["asked"])


@pytest.mark.parametrize("symptom", [D[2], D[5]])
def test_a_symptom_before_or_later_does_not(symptom):
    result = history([(D[3], ["egg"])], {symptom})
    assert result["symptom_noted"] == [] and result["asked"] == []


def test_only_the_latest_serving_of_a_known_food_is_compared():
    servings = [*OFTEN, (D[3], ["egg"]), (D[8], ["egg"])]
    assert history(servings, {D[3]})["symptom_noted"] == []
    assert names(history(servings, {D[3], D[9]})["symptom_noted"]) == ["egg"]


def test_a_food_without_any_date_is_listed_apart_and_never_dated():
    result = history([(None, ["kiwi"])], {D[0]})
    assert result["undated"] == ["kiwi"] and result["total"] == 1
    assert result["longest_ago"] == [] and result["offered_once"] == []


def test_nothing_recorded():
    assert history([], set()) == {"total": 0, **{name: [] for name in LISTS}}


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


# --- slice B: follow-ups ----------------------------------------------------------------------


def test_a_food_new_at_lunch_is_due_at_the_second_lunch_after_it():
    first = (D[0], ["carrot"])
    assert [f["due"] for f in lunches(first)["due"]] == ["lunch_after_next"]
    after_one = lunches(first, (D[1], ["pear"]))["due"]
    assert {f["name"]: f["due"] for f in after_one} == {
        "carrot": "next_lunch",
        "pear": "lunch_after_next",
    }
    # A lunch without the food does not end it; a lunch without any food named still counts as a lunch.
    later = lunches(first, (D[1], []), (D[2], []), (D[5], []))["due"]
    assert [f["due"] for f in later] == ["next_lunch"]


def test_eating_it_again_on_another_day_at_any_meal_ends_the_follow_up():
    meals = [Meal(D[0], ["carrot"], True), Meal(D[0], ["carrots"]), Meal(D[1], ["soup"], True)]
    assert "carrot" in {
        food_identity(n) for n in names(overview(meals, [], {}, complete=True)["due"])
    }
    meals.append(Meal(D[2], ["carrots"]))
    assert names(overview(meals, [], {}, complete=True)["due"]) == ["soup"]


def test_a_food_not_first_offered_at_a_known_lunch_has_no_follow_up():
    foods = gather([Meal(D[0], ["pear"]), Meal(None, ["kiwi"]), Meal(D[1], ["kiwi"], True)])
    assert due_again(foods["pear"], {D[1]}) is None
    assert due_again(foods["kiwi"], {D[1]}) is None  # the undated meal may have come first


def test_a_due_food_is_not_listed_twice():
    result = lunches((D[0], ["carrot"]))
    assert names(result["due"]) == ["carrot"] and result["offered_once"] == []


@pytest.mark.parametrize("symptom", [D[3], D[4]])
def test_a_symptom_near_a_new_food_asks_and_holds_every_other_list(symptom):
    result = lunches((D[3], ["egg"]), symptoms=[Symptom(symptom, NOON, "s1", "rash")])
    (asked,) = result["asked"]
    assert asked["name"] == "egg" and asked["decision"] == 0
    assert asked["symptom"] == {"entry_id": "s1", "on": symptom.isoformat(), "name": "rash"}
    assert all(result[name] == [] for name in LISTS if name != "asked")


def test_a_question_stays_open_on_the_second_day_and_ends_on_the_third():
    servings = [(D[3], ["egg"]), (D[6], ["egg"])]
    assert names(history(servings, {D[4]})["asked"]) == ["egg"]
    assert history([*servings, (D[9], ["egg"])], {D[4]})["asked"] == []


def test_a_decision_answers_the_symptoms_noted_before_it_and_not_later_ones():
    before = Symptom(D[4], NOON, "s1", "rash")
    after = Symptom(D[4], NOON + timedelta(hours=1), "s2", None)
    resumed = chosen("Eggs", "resumed", 7)
    result = lunches((D[3], ["egg"]), symptoms=[before], choices=resumed)
    assert result["asked"] == [] and [f["decision"] for f in result["due"]] == [7]
    again = lunches((D[3], ["egg"]), symptoms=[before, after], choices=resumed)["asked"]
    assert [f["symptom"]["entry_id"] for f in again] == ["s2"]


@pytest.mark.parametrize("action, kept", [("paused", "paused"), ("excluded", "excluded")])
def test_a_paused_or_excluded_food_is_only_in_its_own_list_until_a_parent_changes_it(action, kept):
    meals = [(D[0], ["egg"]), (D[5], ["egg"]), (D[9], ["egg"])]
    late = Symptom(D[9], NOON + timedelta(days=1), "s1", "rash")
    result = lunches(*meals, symptoms=[late], choices=chosen("egg", action, 3))
    assert [(f["name"], f["decision"]) for f in result[kept]] == [("egg", 3)]
    assert all(result[name] == [] for name in LISTS if name != kept)


def test_an_excluded_food_stays_listed_when_its_meals_were_voided():
    result = history([], set(), chosen("egg", "excluded"))
    assert names(result["excluded"]) == ["egg"] and result["total"] == 0


@pytest.mark.parametrize("action", ["resumed", "brought_back"])
def test_a_food_that_came_back_is_listed_again(action):
    assert names(lunches((D[0], ["egg"]), choices=chosen("egg", action))["due"]) == ["egg"]


def test_when_older_meals_are_missing_nothing_is_called_new():
    near = [Symptom(D[1], NOON, "s1", "rash")]
    result = lunches((D[0], ["egg"]), symptoms=near, complete=False)
    assert result["due"] == [] and result["asked"] == []
    assert names(result["symptom_noted"]) == ["egg"]
