"""Spec 134: food history computed from confirmed journal entries. Pure: no database, clock or stored state.

It reports dates and counts only. It never recommends a food, names an allergy or says that a food caused a symptom.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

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
    undated: int = 0


def history(servings: Iterable[tuple[date | None, list[str]]], symptoms: set[date]) -> dict:
    """``servings`` holds one item per meal: its local day (or None) and its foods.

    A symptom written on the day of a food's latest serving, or the day after, sets the food apart. It is a match of
    dates only. Offering the food again on a later day without one ends it.
    """
    foods: dict[str, Food] = {}
    # Meals saved together share a confirmation time, so the shown name follows the meal's own day, then
    # its spelling. Undated meals come first: a dated spelling wins.
    for day, names in sorted(
        servings, key=lambda s: (s[0] is not None, s[0] or date.min, sorted(s[1]))
    ):
        for key, name in {food_identity(n): n for n in names}.items():
            food = foods.setdefault(key, Food(name))
            food.name = name
            if day is None:
                food.undated += 1
            else:
                food.days.append(day)
    noted, once, eaten, undated = [], [], [], []
    for food in foods.values():
        if not food.days:
            undated.append(food.name)
            continue
        last = max(food.days)
        view = {
            "name": food.name,
            "first_on": min(food.days).isoformat(),
            "last_on": last.isoformat(),
            "times": len(food.days) + food.undated,
        }
        if {last, last + timedelta(days=1)} & symptoms:
            noted.append(view)
        else:
            (once if view["times"] == 1 else eaten).append(view)
    order = {"key": lambda f: (f["last_on"], f["name"].casefold())}
    longest = sorted(once + eaten, **order)[:LONGEST_AGO]
    return {
        "total": len(foods),
        "longest_ago": longest,
        "offered_once": sorted(once, **order, reverse=True)[:SHOWN],
        "symptom_noted": sorted(noted, **order, reverse=True)[:SHOWN],
        "undated": sorted(undated, key=str.casefold)[:SHOWN],
    }
