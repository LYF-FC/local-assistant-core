"""Spec 134: food history and follow-ups from confirmed journal entries. Pure: no database, clock or stored state.

It reports dates, counts and the parents' own decisions. It never recommends a food, names an allergy or says that a
food caused a symptom.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

LONGEST_AGO = 5
# Emoji, their skin tones and joiners. "Cn": emoji newer than the Unicode tables of this Python, such as 🫜.
PICTURE = {"So", "Sk", "Cf", "Cn"}
SHOWN = 100
# Words before a food that do not change which food it is: "some carrot", "un peu de carotte", "de la pera".
LEAD = re.compile(
    r"^(?:(?:a |un |una )?(?:bit|little|spoon|spoonful|few|peu|poco|poquito|cuillere|cucharada) (?:of |de |d')?"
    r"|some |a |an |the |de la |de l'|du |des |de |d'|la |le |les |l'|un |une |una |unos |unas |el |los |las )+"
)


def food_identity(name: str) -> str:
    """A comparable form, so that "Carottes", "carotte 🥕" and "some carotte" are one food. Never shown."""
    folded = unicodedata.normalize("NFKD", name.casefold().replace("’", "'"))
    kept = (
        c for c in folded if not unicodedata.combining(c) and unicodedata.category(c) not in PICTURE
    )
    folded = (
        " ".join("".join(kept).split()) or name
    )  # a food written as an emoji alone stays that emoji
    folded = LEAD.sub("", folded) or folded
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in folded.split())


@dataclass
class Food:
    name: str
    days: list[date] = field(default_factory=list)
    lunches: set[date] = field(default_factory=set)
    undated: int = 0

    def view(self) -> dict:
        return {
            "name": self.name,
            "first_on": min(self.days).isoformat(),
            "last_on": max(self.days).isoformat(),
            "times": len(self.days) + self.undated,
        }


@dataclass(frozen=True)
class Meal:
    day: date | None
    foods: list[str]
    lunch: bool = False


@dataclass(frozen=True)
class Symptom:
    day: date
    noted_at: datetime
    entry_id: str
    name: str | None


@dataclass(frozen=True)
class Choice:
    """The latest decision of a parent about one food."""

    name: str
    action: str
    number: int
    decided_at: datetime


# What a parent may do from each state, and the state it leads to.
NEXT = {
    "open": {"paused": "paused", "excluded": "excluded"},
    "asked": {"paused": "paused", "resumed": "open", "excluded": "excluded"},
    "paused": {"resumed": "open", "excluded": "excluded"},
    "excluded": {"brought_back": "open"},
}
NEW_FOOD_DAYS = 2


def gather(meals: Iterable[Meal]) -> dict[str, Food]:
    foods: dict[str, Food] = {}
    # Meals saved together share a confirmation time, so the shown name follows the meal's own day, then
    # its spelling. Undated meals come first: a dated spelling wins.
    for meal in sorted(
        meals, key=lambda m: (m.day is not None, m.day or date.min, sorted(m.foods))
    ):
        for key, name in {food_identity(n): n for n in meal.foods}.items():
            food = foods.setdefault(key, Food(name))
            food.name = name
            if meal.day is None:
                food.undated += 1
            else:
                food.days.append(meal.day)
                if meal.lunch:
                    food.lunches.add(meal.day)
    return foods


def possible_reaction(food: Food, symptoms: Iterable[Symptom], choice: Choice | None):
    """The newest symptom that opens the question whether to pause a new food, or None.

    A food is new while it was offered on at most two days. A symptom counts on the day of an offer or the day after,
    and only if no parent decided about the food since it was noted. It is a match of dates only.
    """
    days = set(food.days)
    if food.undated or not 1 <= len(days) <= NEW_FOOD_DAYS:
        return None
    near = days | {day + timedelta(days=1) for day in days}
    found = [
        s for s in symptoms if s.day in near and (choice is None or s.noted_at > choice.decided_at)
    ]
    return max(found, key=lambda s: (s.noted_at, s.entry_id), default=None)


def state_of(choice: Choice | None, reaction: Symptom | None) -> str:
    if choice is not None and choice.action in {"paused", "excluded"}:
        return choice.action
    return "asked" if reaction else "open"


def standing(foods: dict[str, Food], symptoms, choices: dict[str, Choice], *, complete: bool):
    """``{key: (state, reaction)}`` for every food eaten or decided about. When older meals were left out, a food only
    looks new, so no question is opened."""
    result = {}
    for key in {**foods, **choices}:
        choice = choices.get(key)
        reaction = (
            possible_reaction(foods[key], symptoms, choice) if complete and key in foods else None
        )
        state = state_of(choice, reaction)
        result[key] = (state, reaction if state == "asked" else None)
    return result


def due_again(food: Food, lunches: set[date]) -> str | None:
    """A food first offered at lunch and not eaten on another day since comes back at the second lunch after that one."""
    days = set(food.days)
    if food.undated or len(days) != 1 or not days <= food.lunches:
        return None
    return "next_lunch" if any(day > min(days) for day in lunches) else "lunch_after_next"


def overview(
    meals: Iterable[Meal], symptoms: list[Symptom], choices: dict[str, Choice], *, complete: bool
) -> dict:
    """Every food in exactly one of: asked, paused, excluded, due, or the history below. ``longest_ago`` also repeats
    foods eaten once, since it answers another question."""
    meals = list(meals)
    foods = gather(meals)
    lunches = {m.day for m in meals if m.lunch and m.day}
    symptom_days = {s.day for s in symptoms}
    noted, once, eaten, undated = [], [], [], []
    asked, paused, excluded, due = [], [], [], []
    for key, (state, reaction) in standing(foods, symptoms, choices, complete=complete).items():
        food, choice = foods.get(key), choices.get(key)
        number = choice.number if choice else 0
        if state in {"paused", "excluded"}:
            (paused if state == "paused" else excluded).append(
                {
                    "name": food.name if food else choice.name,
                    "decision": number,
                    "decided_at": choice.decided_at,
                }
            )
            continue
        if food is None:
            continue
        if not food.days:
            undated.append(food.name)
            continue
        view = {**food.view(), "decision": number}
        if state == "asked":
            asked.append(
                {
                    **view,
                    "symptom": {
                        "entry_id": reaction.entry_id,
                        "on": reaction.day.isoformat(),
                        "name": reaction.name,
                    },
                }
            )
            continue
        when = due_again(food, lunches) if complete else None
        last = max(food.days)
        if when:
            due.append({**view, "due": when})
        elif {last, last + timedelta(days=1)} & symptom_days:
            noted.append(view)
        else:
            (once if view["times"] == 1 else eaten).append(view)
    order = {"key": lambda f: (f["last_on"], f["name"].casefold())}
    named = {"key": lambda f: (f["name"].casefold(), f["name"])}
    return {
        "total": len(foods),
        "asked": sorted(asked, **order, reverse=True)[:SHOWN],
        "due": sorted(due, **order)[:SHOWN],
        "paused": sorted(paused, **named)[:SHOWN],
        "excluded": sorted(excluded, **named)[:SHOWN],
        "longest_ago": sorted(once + eaten, **order)[:LONGEST_AGO],
        "offered_once": sorted(once, **order, reverse=True)[:SHOWN],
        "symptom_noted": sorted(noted, **order, reverse=True)[:SHOWN],
        "undated": sorted(undated, key=str.casefold)[:SHOWN],
    }
