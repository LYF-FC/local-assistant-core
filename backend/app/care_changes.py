"""Spec 146: a correction the parent says. Pure: no database, clock, model or storage.

It reads what kind of change is meant, which words describe the entry and what the new value is. It finds the entry
among recent ones and works out how it would look. Nothing is changed here: the parent sees before and after first.
Word rules only. What they do not understand completely is never guessed.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app import care_proposals as rules
from app import care_types as t
from app.care_foods import food_identity

HOURS = 48
JUST_SAVED_MINUTES = 10
MOST_OPTIONS = 5
COPIED = frozenset({"feeding", "diaper", "hygiene"})  # never a medicine, a temperature or a note

_WAS = r"(?:(?:it|that|he|she) (?:was|is|had|took|drank)|it's|that's|make (?:it|that)|c'etait|c'est|il a (?:bu|pris)|elle a (?:bu|pris)|era|fue|es|eran|fueron)"
_NO = r"(?:no|non|nope|sorry|oops|pardon|perdon|actually|en fait|en realidad|i mean|je veux dire|quiero decir)"
_NOT = r"(?:,|\bbut\b|\bmais\b|\bpero\b)?\s*(?:\bnot\b|\bpas\b|\binstead of\b|\bau lieu de\b|\ben vez de\b|\by no\b|(?<=,)\s*no\b)\s*"
_THE = r"(?:the|my|his|her|le|la|les|l'|el|los|las|du|de la|des|this|that|ce|cette|este|esta)"
_LAST = r"(?:last|latest|derniere?s?|ultim[oa]s?)"

REMOVE = re.compile(
    r"^(?:(?:please|stp|por favor)\s+)?(?:delete|remove|erase|supprime[rz]?|efface[rz]?|enleve[rz]?|annule[rz]?|cancel|borra[r]?|quita[r]?|elimina[r]?|cancela[r]?)\s+(?P<target>.+)$"
)
TWICE = re.compile(
    rf"^(?:{_NO}[ ,.:]+)*(?:{_WAS}\s+)?(?:(?:already (?:saved|logged|written)|a duplicate|saved twice|un doublon|deja (?:note|enregistre)e?|un duplicado|ya (?:estaba|esta) (?:anotad|guardad)[oa])"
    r"|(?:the other parent's|the same) (?P<target>[^,]+),\s*not (?:a )?(?:new|another|second) (?:one|dose))$"
)
CHANGE = re.compile(
    r"^(?:change[rz]?|correct|corrige[rz]?|modifie[rz]?|cambia[r]?|corrige|update|set)\s+(?P<target>.+?)\s+(?:to|into|en|a|por|sur)\s+(?P<new>.+)$"
)
NAMED = re.compile(
    rf"^(?:{_NO}[ ,.:]+)*(?P<target>{_THE}\s*{_LAST}?\s*[^,]+?)\s+(?P<how>was|were|is|had|etait|a fini|s'est terminee?|finit|a commence|era|fue|termino|acabo|empezo|ended|finished|started|began)\s+(?P<new>.+)$"
)
BARE = re.compile(rf"^(?:{_NO}[ ,.:]+)+(?:{_WAS}\s+)?(?P<new>.+)$")
WAS = re.compile(rf"^(?:{_NO}[ ,.:]+)*{_WAS}\s+(?P<new>.+?){_NOT}(?P<old>.+)$")
COPY = re.compile(
    r"^(?:the\s+)?(?:same|le meme|la meme|les memes|meme|el mismo|la misma|mismo|misma)\s+(?P<target>.+?)(?P<again>\s+(?:again|encore|otra vez|de nuevo))?$"
)
IT = re.compile(
    r"^(?:it|that|this|that one|the last one|ca|cela|le dernier|la derniere|eso|esto|lo ultimo|el ultimo|la ultima)$"
)

ENDED = re.compile(r"^(?:ended|finished|a fini|s'est terminee?|finit|termino|acabo)$")
STARTED = re.compile(r"^(?:started|began|a commence|empezo)$")
AT = re.compile(
    r"(?P<at>\b(?:at|around|vers|a las?|a)\s+|@\s*)?(?<![\w.,:/])(?P<h>[01]?\d|2[0-3])(?:\s?(?P<sep>[:h])\s?(?P<m>[0-5]\d)?)?\s*(?P<half>a\.?m\.?|p\.?m\.?)?(?![\w:]|[.,]\d)"
)
LONG = re.compile(
    r"(?<![\w.,:/])(?:(?P<h>\d{1,2})\s?(?:h|hours?|heures?|horas?)\s?(?P<hm>[0-5]\d)?(?:\s?(?:min|minutes?|minutos?))?|(?P<m>\d{1,3})\s?(?:min|mins|mn|minutes?|minutos?))(?![\w])"
)
AMOUNT = re.compile(
    r"(?<![\w.,:/])(?P<n>\d{1,5}(?:[.,]\d{1,3})?)\s*(?P<unit>ml|millilit(?:er|re)s?|mililitros?|mg|kg|g|grams?|grammes?|gramos?|cm|drops?|gouttes?|gotas?|tablets?|comprimes?|comprimidos?|sachets?|sobres?|°?\s?c|°?\s?f|degrees?|degres?|grados?)?(?![\w:])"
)
FILLER = re.compile(
    r"\b(?:for|pendant|durante|of|de|du|des|the|le|la|les|el|un|une|una|a|an|only|just|seulement|solo|about|environ|at|in|it|was|and|bottle|biberon|biberón|ml)\b|[,.;:!]"
)


@dataclass(frozen=True)
class Item:
    entry_id: str
    type: str
    at: datetime | None
    on: date | None
    values: dict
    saved_at: datetime
    mine: bool

    def day(self, zone: ZoneInfo) -> date | None:
        return self.at.astimezone(zone).date() if self.at else self.on


@dataclass
class Change:
    """``action`` is correct, remove or copy. ``target`` is empty when the last save is meant."""

    action: str
    target: str = ""
    new: str = ""
    old: str = ""
    how: str = ""  # ended or started, when that was said
    duplicate: bool = False


@dataclass
class Option:
    entry_id: str
    values: dict | None = (
        None  # the complete values after the change; None when only the time changes
    )
    at: datetime | None = None
    warning: str | None = None


@dataclass
class Found:
    items: list[Item] = field(default_factory=list)
    more: bool = False
    unclear: bool = (
        False  # the words name more than one thing, or something that was not understood
    )


def plain(text: str) -> str:
    folded = rules.fold(text).replace("’", "'")
    return re.sub(r"\s+", " ", folded).strip(" .!")


def recognise(text: str) -> Change | None:
    """What change a text asks for, or ``None`` when it is an ordinary entry."""
    if "\n" in text.strip() or "?" in text or len(text) > 200:
        return None
    said = plain(text)
    if found := TWICE.match(said):
        return Change("remove", clean_target(found["target"] or ""), duplicate=True)
    if found := REMOVE.match(said):
        return Change("remove", clean_target(found["target"]))
    if found := COPY.match(said):
        target = found["target"]
        # "Same" about something that is never copied, or that Butler cannot name, is an ordinary text.
        kinds = kinds_of(target)
        # "Same bottle at 3" says when the new one was: it is read as a new entry.
        return (
            Change("copy", target)
            if kinds and set(kinds) <= COPIED and not clocks(target)
            else None
        )
    if found := WAS.match(said):
        return Change("correct", new=found["new"].strip(" ,"), old=found["old"].strip(" ,"))
    found = CHANGE.match(said)
    # "Changé la couche à 10h" is a diaper, not a correction of one.
    if found and not (said.startswith("change") and kinds_of(found["target"]) == ["diaper"]):
        return Change("correct", clean_target(found["target"]), found["new"])
    if found := NAMED.match(said):
        how = (
            "ended"
            if ENDED.match(found["how"])
            else "started"
            if STARTED.match(found["how"])
            else ""
        )
        target = found["target"]
        # "His nap was 40 min" is an entry. A correction points at one: the last one, the one at a time, or "no, ...".
        points = re.search(rf"\b{_LAST}\b", target) or clocks(target) or re.match(_NO, said)
        if points and (kinds_of(target) or IT.match(target)) and value_like(found["new"]):
            return Change("correct", clean_target(target), *old_and_new(found["new"]), how)
    if found := BARE.match(said):
        new = found["new"]
        if re.match(rf"^{_WAS}\b", new) or value_like(new):
            return Change("correct", "", *old_and_new(new))
    return None


OPENING = re.compile(rf"(?:{_NO}[ ,.:!]*)+")


def without_opening(proposals: list[dict]) -> list[dict]:
    """The entries of a text the parent calls a new entry, without cards that hold only its opening "no" or "sorry".

    Only at the start and never the last card left: a "no" further on, or alone, is still shown.
    """
    start = 0
    while start < len(proposals) - 1 and OPENING.fullmatch(plain(proposals[start]["source_text"])):
        start += 1
    return proposals[start:]


def old_and_new(new: str) -> tuple[str, str]:
    parts = re.split(_NOT, new, maxsplit=1)
    return (parts[0].strip(" ,"), parts[1].strip(" ,")) if len(parts) == 2 else (new, "")


def value_like(new: str) -> bool:
    """It is only a value: a number, a time, a kind or a food after "no". "No milk today" is not."""
    first = old_and_new(new)[0]
    if not first or re.search(r"\b(?:he|she|it|il|elle|did|does|has|a|est|was|no|ha)$", first):
        return False  # "Il a pas voulu", "she did not want": the word says no, it does not replace one by another
    # Times first, and only real ones: the 5 of "5 mg" is no hour.
    rest = AMOUNT.sub(" ", without_times(LONG.sub(" ", first)))
    if worded := rules.worded_duration(first):
        rest = first[: worded[1][0]] + first[worded[1][1] :]
    if rest != first and not FILLER.sub(" ", rest).strip():
        return True
    return old_and_new(new)[1] != "" or first in KINDS


KINDS = {
    "wet": ("diaper", "wet"), "mouillee": ("diaper", "wet"), "mouille": ("diaper", "wet"), "mojado": ("diaper", "wet"),
    "dirty": ("diaper", "dirty"), "sale": ("diaper", "dirty"), "sucio": ("diaper", "dirty"),
    "both": ("diaper", "both"), "les deux": ("diaper", "both"), "ambos": ("diaper", "both"),
    "dry": ("diaper", "dry"), "seche": ("diaper", "dry"), "seco": ("diaper", "dry"),
}  # fmt: skip


def clean_target(target: str) -> str:
    target = target.strip(" ,")
    return "" if IT.match(target) else target


def kinds_of(target: str) -> list[str]:
    singular = re.sub(r"\b([a-z]{3,})s\b", r"\1", target)
    found = list(dict.fromkeys([*rules.classify(target), *rules.classify(singular)]))
    if not found and rules.MEAL.search(target):
        found = ["feeding"]
    return found


# --- which entry ------------------------------------------------------------------------------


def clocks(text: str) -> list[tuple[int, int, bool]]:
    """Each time in the text: hour, minute, and whether the half of the day is known."""
    found = []
    for m in AT.finditer(text):
        if not (m["at"] or m["sep"] or m["half"]):
            continue
        hour, half = int(m["h"]), (m["half"] or "").replace(".", "")
        if half and not 1 <= hour <= 12:
            continue
        if half:
            hour = hour % 12 + (12 if half == "pm" else 0)
        written = m["h"].startswith("0") or hour > 12 or hour == 0 or m["sep"] == ":"
        found.append((hour, int(m["m"] or 0), bool(half) or written))
    return found


def is_time(local: datetime, clock: tuple[int, int, bool]) -> bool:
    """A time said with "am" or "pm", or on a 24 hour clock, is only that one. "At 7" can be either half of the day."""
    hour, minute, sure = clock
    return local.minute == minute and (
        local.hour == hour or (not sure and local.hour % 12 == hour % 12)
    )


def without_times(text: str) -> str:
    for m in reversed(list(AT.finditer(text))):
        if m["at"] or m["sep"] or m["half"]:
            text = text[: m.start()] + " " + text[m.end() :]
    return text


TODAY = r"\b(?:today|aujourd'?\s?hui|hoy)\b"
YESTERDAY = r"\b(?:yesterday|hier|ayer)\b"
POINTING = re.compile(
    rf"\b(?:{_LAST}|the|my|his|her|baby'?s?|le|la|les|el|los|las|du|de|des|del|this|that|ce|cette|este|esta|a|an|un|une|una"
    r"|one|entry|entree|entrada|dose|dosis|prise|from|at|of|as|que|comme|como|in|for|cela|again)\b|\bl'|\bd'|\bqu'|[,.;:'-]"
)


# Words that say only what sort of entry is meant.
NAMES = {
    "diaper": ("diaper", "nappy", "nappies", "couche", "panal", "panales"),
    "feeding": ("feeding", "feed", "meal", "repas", "comida"),
    "sleep": ("sleep", "dodo", "sommeil", "sueno"),
    "medicine": ("medicine", "medication", "medicament", "medicamento"),
    "temperature": rules.KEYWORDS["temperature"],
    "vaccine": rules.KEYWORDS["vaccine"],
    "appointment": rules.KEYWORDS["appointment"],
}
RECORDED = frozenset({"recorded"})  # any value, as long as there is one
# Words that tell entries of one sort apart: the field they speak of and what it can then be.
TELLS: dict[str, list[tuple[tuple[str, ...], str, frozenset]]] = {
    "diaper": [
        (rules.DIAPER_WET, "kind", frozenset({"wet"})),
        (rules.DIAPER_DIRTY, "kind", frozenset({"dirty"})),
        (rules.DIAPER_DRY, "kind", frozenset({"dry"})),
        (("both",), "kind", frozenset({"both"})),
    ],
    "feeding": [
        (("bottle", "biberon", "biberones"), "kind", frozenset({"bottle"})),
        (("breast", "breastfeed", "tetee", "teta", "pecho"), "kind", frozenset({"breast"})),
        (("milk", "lait", "leche"), "kind", frozenset({"bottle", "breast"})),
    ],
    "sleep": [(("nap", "sieste", "siesta"), "part", frozenset({"nap"}))],
    "growth": [
        (("weight", "poids", "peso"), "weight_g", RECORDED),
        (("length", "taille", "talla"), "length_cm", RECORDED),
    ],
    "hygiene": [(words, "kind", frozenset({k})) for k, words in rules.HYGIENE_KIND.items()],
    "mood": [(words, "mood", frozenset({k})) for k, words in rules.MOOD_WORDS.items()],
    "symptom": [((word,), "name", frozenset({word})) for word in rules.SYMPTOM_NAME],
    "medicine": [
        *(((word,), "name", frozenset({same})) for word, same in t.SAME_MEDICINE.items()),
        (("vitamin", "vitamine", "vitamina"), "kind", frozenset({"vitamin"})),
    ],
}


def told(target: str, entry_type: str) -> dict[str, frozenset] | None:
    """What the words say about the entry, field by field. ``None`` when a word was not understood or two of them
    cannot both be true: "the bottle from Monday" is not just any bottle, and no meal is both lunch and dinner."""
    rest = without_times(target)
    fields: dict[str, frozenset] = {}

    def say(name: str, values: frozenset) -> None:
        fields[name] = fields[name] & values if name in fields else values

    def take(pattern: str) -> bool:
        nonlocal rest
        rest, times = re.subn(pattern, " ", rest)
        return bool(times)

    take(TODAY)
    take(YESTERDAY)
    if entry_type == "feeding":
        for m in rules.MEAL.finditer(rest):
            say("meal", frozenset(k for k, v in m.groupdict().items() if v))
        take(rules.MEAL.pattern)
    if entry_type == "medicine":
        for m in rules.VITAMIN.finditer(rest):
            say("name", frozenset({f"vitamin {m['l'].lower()}"}))
        take(rules.VITAMIN.pattern)
    for words, name, values in TELLS.get(entry_type, []):
        # The longest first: "runny nose" before a shorter word in it.
        if sum(take(whole(word)) for word in sorted(words, key=len, reverse=True)):
            say(name, values)
    for word in NAMES.get(entry_type, ()):
        take(whole(word))
    if re.search(r"[a-z0-9]", POINTING.sub(" ", rest)) or not all(fields.values()):
        return None
    return fields


def whole(word: str) -> str:
    return rf"(?<![a-z]){re.escape(rules.fold(word))}s?(?![a-z])"


def find(change: Change, items: list[Item], now: datetime, zone: ZoneInfo) -> Found:
    """The recent entries the words fit, newest first. ``items`` are those of the last 48 hours."""
    items = sorted(items, key=lambda i: (i.at or i.saved_at, i.entry_id), reverse=True)
    if not change.target:
        since = now - timedelta(minutes=JUST_SAVED_MINUTES)
        mine = [i for i in items if i.mine and i.saved_at >= since]
        latest = max((i.saved_at for i in mine), default=None)
        return Found([i for i in mine if i.saved_at == latest])
    target = change.target
    kinds = kinds_of(target)
    if len(kinds) != 1:
        return Found(unclear=True)
    today = now.astimezone(zone).date()
    day = None
    if re.search(YESTERDAY, target):
        day = today - timedelta(days=1)
    elif re.search(TODAY, target):
        day = today
    times = clocks(target)
    days = [bool(re.search(pattern, target)) for pattern in (TODAY, YESTERDAY)]
    fields = told(target, kinds[0])
    if len(times) > 1 or all(days) or fields is None:
        # Never the first of several: the parent has to say which one.
        return Found(unclear=True)

    def fits(i: Item) -> bool:
        if i.type != kinds[0] or (day and i.day(zone) != day):
            return False
        for name, allowed in fields.items():
            kept = i.values.get(name)
            if allowed == RECORDED:
                if kept is None:
                    return False
                continue
            if (t.medicine_identity(kept) if name == "name" else kept) not in allowed:
                return False
        if times:
            if i.at is None:
                return False
            return is_time(i.at.astimezone(zone), times[0])
        return True

    found = [i for i in items if fits(i)]
    if re.search(rf"\b{_LAST}\b", target):
        found = found[:1]
    return Found(found[:MOST_OPTIONS], len(found) > MOST_OPTIONS)


# --- how it would look ------------------------------------------------------------------------


def minutes_said(text: str) -> tuple[int, str] | None:
    """A length and the text without it."""
    if m := LONG.search(text):
        length = int(m["m"]) if m["m"] else int(m["h"]) * 60 + int(m["hm"] or 0)
        return length, text[: m.start()] + " " + text[m.end() :]
    if worded := rules.worded_duration(text):
        length, (start, end) = worded
        return length, text[:start] + " " + text[end:]
    return None


UNIT = {
    "ml": "ml", "mil": "ml", "mg": "mg", "kg": "kg", "g": "g", "gr": "g", "cm": "cm", "dro": "drops", "gou": "drops",
    "got": "drops", "tab": "tablets", "com": "tablets", "sac": "sachets", "sob": "sachets", "c": "C", "f": "F",
}  # fmt: skip


def unit_of(raw: str | None) -> str | None:
    if not raw:
        return None
    word = raw.replace("°", "").strip()
    if re.match(r"deg|grado", word):
        return "degrees"
    return UNIT.get(word) or UNIT.get(word[:3]) or UNIT.get(word[:2])


def moved(
    item: Item, clock: tuple[int, int, bool], now: datetime, zone: ZoneInfo
) -> list[datetime]:
    """The same day at the said time. Both halves of the day when it is not known which one is meant."""
    day = item.day(zone) or now.astimezone(zone).date()
    hour, minute, sure = clock
    hours = [hour] if sure or hour >= 12 else [hour, hour + 12]
    found = []
    for h in hours:
        at = datetime.combine(day, time(h, minute), tzinfo=zone).astimezone(UTC)
        if at.astimezone(zone).hour == h and at <= now + timedelta(
            minutes=t.FUTURE_TOLERANCE_MINUTES
        ):
            found.append(at)
    return found


def checked(item: Item, values: dict) -> dict | None:
    try:
        return t.canonical_values(item.type, values)
    except ValueError:
        return None


def after(item: Item, change: Change, now: datetime, zone: ZoneInfo) -> list[Option]:
    """How the entry would look. Empty when the new value does not fit it or was not understood completely."""
    text = re.sub(rf"^{_WAS}\s+", "", change.new).strip()
    options = [
        Option(item.entry_id, values, at, rules.amount_check(item.type, values or item.values))
        for values, at in read_new(item, text, change, now, zone)
    ]
    return [
        o
        for o in options
        if (o.values is not None and o.values != item.values)
        or (o.at is not None and o.at != item.at)
    ]


def read_new(item, text, change, now, zone) -> list[tuple[dict | None, datetime | None]]:
    def with_values(more: dict, at=None):
        values = checked(item, {**item.values, **more})
        return [] if values is None else [(values, at)]

    if change.old and clocks(text):
        # "It was at 3, not at 2": one time each and nothing else, and the old one has to be the entry's.
        was = clocks(change.old) and change.old or f"at {change.old}"
        new, old = clocks(text), clocks(was)
        if item.at is None or len(new) != 1 or len(old) != 1 or leftover(text) or leftover(was):
            return []
        if not is_time(item.at.astimezone(zone), old[0]):
            return []
        return [(None, at) for at in moved(item, new[0], now, zone)]
    if change.old:
        return [(v, None) for v in replaced(item, text, change.old)]
    if item.type == "diaper" and KINDS.get(text, ("",))[0] == "diaper":
        return with_values({"kind": KINDS[text][1]})
    times = clocks(text)
    if item.type == "sleep":
        said_at = re.match(r"^(?:at|around|vers|a las?|a|@)\s", text) or change.how
        length = None if said_at else minutes_said(text)
        if length and not FILLER.sub(" ", length[1]).strip():
            return with_values({"duration_min": length[0]}) if 0 < length[0] <= 16 * 60 else []
        if change.how and not times:
            text = f"at {text}"
            times = clocks(text)
        if len(times) != 1 or leftover(text):
            return []
        moments = moved(item, times[0], now, zone)
        if change.how == "ended" and item.values.get("phase") != "ended":
            if item.at is None or item.values.get("phase") == "started":
                return []
            return [
                pair
                for at in ended(item, times[0], now, zone)
                for pair in with_values({"duration_min": int((at - item.at).total_seconds() // 60)})
            ]
        return [(None, at) for at in moments]
    rest = without_times(text)
    amounts = list(AMOUNT.finditer(rest))
    if len(amounts) > 1 or len(times) > 1 or FILLER.sub(" ", AMOUNT.sub(" ", rest)).strip():
        return []
    values: dict | None = None
    if amounts:
        values = (
            checked(item, {**item.values, **more}) if (more := amount(item, amounts[0])) else None
        )
        if values is None:
            return []
    if not times:
        return [(values, None)] if values is not None else []
    return [(values, at) for at in moved(item, times[0], now, zone)]


def leftover(text: str) -> bool:
    return bool(FILLER.sub(" ", without_times(text)).strip())


def ended(item: Item, clock, now: datetime, zone: ZoneInfo) -> list[datetime]:
    """The end after the start, also past midnight, and never longer than a night."""
    found = []
    for add in (0, 1):
        shifted = Item(
            item.entry_id, item.type, item.at + timedelta(days=add), None, {}, item.saved_at, True
        )
        found += moved(shifted, clock, now, zone)
    return [at for at in found if timedelta(0) < at - item.at <= timedelta(hours=16)]


def amount(item: Item, found: re.Match) -> dict | None:
    """The one field this number can be, in the unit that was said or that the entry has."""
    raw, unit = found["n"].replace(",", "."), unit_of(found["unit"])
    value = Decimal(raw)
    if item.type == "feeding" and unit in (None, "ml"):
        return {"amount_ml": value}
    if item.type == "medicine" and unit not in ("cm", "kg", "C", "F", "degrees"):
        unit = unit or item.values.get("unit")
        return {"amount": value, "unit": unit} if unit else None
    if item.type == "temperature" and unit in (None, "degrees", "C", "F"):
        return {
            "value": value,
            "unit": unit if unit in ("C", "F") else item.values.get("unit", "C"),
        }
    if item.type == "growth":
        if unit == "kg":
            return {"weight_g": int(value * 1000)}
        if unit == "g":
            return {"weight_g": int(value)}
        if unit == "cm":  # which of the two lengths, only when the entry has one of them
            fields = [k for k in ("length_cm", "head_cm") if k in item.values]
            return {fields[0]: value} if len(fields) == 1 else None
    return None


def holds(kept, said) -> bool:
    if kept is None or isinstance(said, str):
        return kept == said
    return Decimal(str(kept)) == Decimal(str(said))


def replaced(item: Item, new: str, old: str) -> list[dict]:
    """ "It was carrots, not peas": the old word has to be in the entry."""
    new, old = (re.sub(rf"^(?:{_THE}|some|a|an|un|une|una)\s+", "", w) for w in (new, old))
    if item.type == "diaper" and KINDS.get(new) and KINDS.get(old):
        if item.values.get("kind") != KINDS[old][1]:
            return []
        values = checked(item, {**item.values, "kind": KINDS[new][1]})
        return [values] if values else []
    numbers = AMOUNT.fullmatch(new), AMOUNT.fullmatch(old)
    if all(numbers):
        more, was = (amount(item, n) for n in numbers)
        if not more or not was:
            return []
        # The same measurement in both, and the old one with its unit is what the entry says: 5 mg is not 5 ml.
        if set(more) != set(was) or not all(holds(item.values.get(k), v) for k, v in was.items()):
            return []
        values = checked(item, {**item.values, **more})
        return [values] if values else []
    if not re.fullmatch(r"[a-z][a-z' -]{1,40}", new):
        return []
    if item.type == "feeding" and "foods" in item.values:
        foods = item.values["foods"]
        hit = [i for i, food in enumerate(foods) if food_identity(food) == food_identity(old)]
        if len(hit) != 1:
            return []
        values = checked(
            item, {**item.values, "foods": [new if i == hit[0] else f for i, f in enumerate(foods)]}
        )
        return [values] if values else []
    if item.type == "medicine" and item.values.get("name"):
        known = t.medicine_identity(item.values["name"])
        if known is None or known != t.medicine_identity(old):
            return []
        values = checked(item, {**item.values, "name": new.capitalize()})
        return [values] if values else []
    return []
