"""Specs 144 and 149: what was recorded, worked out from confirmed entries. Pure: no database, clock, model or storage.

It states facts and what is missing. "Nothing recorded" is never turned into "no" or "zero", and nothing here advises.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import median
from zoneinfo import ZoneInfo

from app import care_nights
from app.care_foods import food_identity
from app.care_types import is_planned, medicine_identity

TITLES = {
    "any": ("entry", "entries"),
    "feeding": ("meal or feed", "meals and feeds"),
    "diaper": ("diaper", "diapers"),
    "sleep": ("sleep", "sleeps"),
    "hygiene": ("care entry", "care entries"),
    "medicine": ("medicine", "medicines"),
    "observation": ("note", "notes"),
    "temperature": ("temperature", "temperatures"),
    "symptom": ("symptom", "symptoms"),
    "mood": ("mood", "moods"),
    "growth": ("measurement", "measurements"),
    "milestone": ("milestone", "milestones"),
    "vaccine": ("vaccine", "vaccines"),
    "appointment": ("appointment", "appointments"),
}
UNITS = {
    "amount_ml": "ml",
    "duration_min": "min",
    "weight_g": "g",
    "length_cm": "cm",
    "head_cm": "cm head",
}
# One symptom in three languages, so that a question in one finds an entry in another.
SAME_SYMPTOM = {
    word: group[0]
    for group in (
        ("cough", "toux", "tos"),
        ("rash", "eruption", "erupcion"),
        ("vomit", "vomi", "vomito", "vomited"),
        ("runny nose", "nez qui coule", "mocos"),
        ("colic", "coliques", "colicos"),
    )
    for word in group
}
HIDDEN = {"plan", "slot", "address", "phone", "status", "day_emoji", "part"}


@dataclass(frozen=True)
class Fact:
    entry_id: str
    type: str
    at: datetime | None
    on: date | None
    values: dict
    imported: bool = False

    def day(self, zone: ZoneInfo) -> date | None:
        return self.at.astimezone(zone).date() if self.at else self.on


@dataclass
class Period:
    """``start`` and ``end`` are instants; ``said`` is how the sentence names it. No start means everything recorded."""

    said: str
    start: datetime | None
    end: datetime

    def holds(self, fact: Fact, zone: ZoneInfo) -> bool:
        if fact.at is not None:
            return (self.start is None or fact.at >= self.start) and fact.at <= self.end
        if fact.on is None:
            return self.start is None
        first = self.start.astimezone(zone).date() if self.start else date.min
        return first <= fact.on <= self.end.astimezone(zone).date()


@dataclass
class Answer:
    text: str
    entry_ids: list[str] = field(default_factory=list)


def length(minutes: float) -> str:
    hours, rest = divmod(round(minutes), 60)
    return f"{hours} h {rest:02d}" if hours else f"{rest} min"


def when(fact: Fact, now: datetime, zone: ZoneInfo) -> str:
    """ "today at 13:10", "yesterday at 20:30", "on 2026-12-03"."""
    today = now.astimezone(zone).date()
    day = fact.day(zone)
    if day is None:
        return "at an unknown time"
    named = {0: "today", 1: "yesterday"}.get((today - day).days, f"on {day.isoformat()}")
    return (
        f"{named} at {fact.at.astimezone(zone):%H:%M}" if fact.at else f"{named}, time not recorded"
    )


def ago(fact: Fact, now: datetime) -> str:
    if fact.at is None or not timedelta(0) <= now - fact.at < timedelta(hours=48):
        return ""
    minutes = int((now - fact.at).total_seconds() // 60)
    return " (just now)" if minutes < 1 else f" ({length(minutes)} ago)"


def describe(fact: Fact) -> str:
    """The values in words: "Doliprane, 2.5 ml", "bottle, 180 ml", "carrots, chicken (lunch)"."""
    values, parts = fact.values, []
    if fact.type == "medicine":
        parts.append(values.get("name", "medicine, name not recorded"))
        if "amount" in values:
            parts.append(f"{values['amount']} {values['unit']}")
        else:
            parts.append("amount not recorded")
        return ", ".join(parts)
    if fact.type == "temperature":
        return f"{values['value']} °{values['unit']}" if "value" in values else "value not recorded"
    if fact.type == "sleep":
        word = {"night": "night", "nap": "nap", "waking": "awake in the night"}.get(
            values.get("part"), "sleep"
        )
        phase = {"started": "fell asleep", "ended": "woke up"}.get(values.get("phase"))
        told = length(values["duration_min"]) if "duration_min" in values else None
        return ", ".join(p for p in (phase or word, told) if p)
    if "foods" in values:
        parts.append(", ".join(values["foods"]))
    for key, value in values.items():
        if (
            key in HIDDEN
            or key in ("foods", "unit")
            or (key == "kind" and value in ("solid", "other"))
        ):
            continue
        said = str(value).replace("_", " ")
        parts.append(f"{said} {UNITS[key]}" if key in UNITS else said)
    return ", ".join(parts) or TITLES[fact.type][0]


def rank(fact: Fact, zone: ZoneInfo) -> tuple:
    day = fact.day(zone) or date.min
    return day, fact.at.astimezone(zone).time() if fact.at else time.min, fact.entry_id


def named(fact: Fact, name: str) -> bool:
    """The entry is about this medicine, food, symptom, vaccine or product."""
    values = fact.values
    if fact.type == "medicine":
        return medicine_identity(values.get("name")) == medicine_identity(name)
    if fact.type == "feeding":
        wanted = food_identity(name)
        return any(
            re.search(rf"\b{re.escape(wanted)}\b", food_identity(f))
            for f in values.get("foods", [])
        )
    said = " ".join(name.casefold().split())
    if fact.type == "symptom" and said in SAME_SYMPTOM:
        told = str(values.get("name", "")).casefold()
        return SAME_SYMPTOM.get(told, told) == SAME_SYMPTOM[said]
    wanted = food_identity(name)
    return any(
        wanted in food_identity(str(values.get(k, "")))
        for k in ("name", "product", "text", "title")
    )


def of_kind(fact: Fact, kind: str) -> bool:
    found = fact.values.get("kind") or fact.values.get("mood") or fact.values.get("part")
    return found == kind or (fact.type == "diaper" and found == "both" and kind in ("wet", "dirty"))


def matching(facts: Iterable[Fact], request: dict, period: Period, zone: ZoneInfo) -> list[Fact]:
    found = [
        f
        for f in facts
        if request["type"] in ("any", f.type)
        and not is_planned(f.type, f.values)
        and period.holds(f, zone)
        and ("name" not in request or named(f, request["name"]))
        and ("kind" not in request or of_kind(f, request["kind"]))
    ]
    return sorted(found, key=lambda f: rank(f, zone))


# --- sleep ------------------------------------------------------------------------------------


@dataclass
class Asleep:
    minutes: int
    end: datetime
    entry_ids: list[str]
    night: bool
    unclear: bool = False  # time awake in it was recorded without a length: the minutes include it


def sleeps(facts: Iterable[Fact], now: datetime, zone: ZoneInfo):
    """``(slept, open_nights, without_length, since)``. A night is what spec 141 makes of the entries."""
    entries = [f for f in facts if f.type == "sleep"]
    told = [
        care_nights.Sleep(
            f.entry_id,
            f.at,
            f.values.get("phase"),
            f.values.get("part"),
            f.values.get("duration_min"),
            f.on,
            f.imported,
        )
        for f in entries
    ]
    nights, problems, onset = care_nights.build(told, now)
    care_nights.add_wakings(nights, told, zone)
    slept = [
        Asleep(n.minutes - (n.awake or 0), n.end, [*n.entry_ids, *n.wakings], True, n.awake is None)
        for n in nights
    ]
    bare = []
    for f in entries:
        if f.values.get("part") in ("night", "waking") or f.at is None:
            continue
        minutes = f.values.get("duration_min")
        if minutes:
            slept.append(Asleep(minutes, f.at + timedelta(minutes=minutes), [f.entry_id], False))
        else:
            bare.append(f)
    return sorted(slept, key=lambda s: s.end), problems, bare, onset


def asleep_since(facts: Iterable[Fact], zone: ZoneInfo) -> Fact | None:
    """The last sleep entry says "fell asleep" and nothing after it says otherwise."""
    entries = sorted((f for f in facts if f.type == "sleep" and f.at), key=lambda f: rank(f, zone))
    if (
        entries
        and entries[-1].values.get("phase") == "started"
        and "duration_min" not in entries[-1].values
    ):
        return entries[-1]
    return None


# --- answers ----------------------------------------------------------------------------------


def subject(request: dict, many: bool = True) -> str:
    if "name" in request:
        return request["name"]
    title = TITLES[request["type"]][1 if many else 0]
    kind = request.get("kind")
    if kind is None:
        return title
    if kind in ("nap", "bath"):
        return kind + ("s" if many else "")
    if request["type"] == "feeding" and kind in ("bottle", "breast"):
        return {"bottle": ("bottle", "bottles"), "breast": ("breastfeed", "breastfeeds")}[kind][
            many
        ]
    return f"{kind.replace('_', ' ')} {title}"


def nothing(request: dict, period: Period) -> Answer:
    if "name" in request:
        # The name may have been written in another way or language: this is not "never".
        return Answer(f"Nothing recorded under the name “{request['name']}” {period.said}.")
    return Answer(f"Nothing recorded for {subject(request)} {period.said}.")


def answer(
    request: dict,
    facts: list[Fact],
    period: Period,
    now: datetime,
    zone: ZoneInfo,
    seen_from: date | None = None,
) -> Answer:
    """``seen_from``: older entries exist and were not read. "First" and "nothing" then hold only from that day on."""
    want = request["want"]
    if request["type"] == "sleep" and want in ("total", "usual") and "kind" not in request:
        return answer_sleep(want, facts, period, now, zone)
    found = matching(facts, request, period, zone)
    if not found:
        return nothing(request, period)
    ids = [f.entry_id for f in found]
    if want in ("last", "first"):
        # An entry without a date cannot be first or last.
        dated = [f for f in found if f.day(zone)]
        if not dated:
            return Answer(f"{len(found)} recorded, all without a date.", ids)
        one = dated[-1 if want == "last" else 0]
        lead = "Last" if want == "last" else "First"
        limited = f" since {seen_from}" if seen_from and want == "first" else ""
        text = f"{lead} {subject(request, False)}{limited}: {when(one, now, zone)}{ago(one, now)}. {capital(describe(one))}."
        doubt = doubts(facts, found, one, zone) if want == "last" else []
        if doubt:
            text += f" There may be a later one: {len(doubt)} without a time or a name."
        return Answer(text, [one.entry_id, *doubt])
    if want == "ever":
        first, last = found[0], found[-1]
        times = "once" if len(found) == 1 else f"{len(found)} times"
        said = f"Yes, recorded {times}. " + (
            f"{capital(when(first, now, zone))}."
            if len(found) == 1
            else f"First{f' since {seen_from}' if seen_from else ''} {when(first, now, zone)}, last {when(last, now, zone)}."
        )
        return Answer(said, ids)
    if want == "total" and request["type"] == "sleep":
        told = [f for f in found if "duration_min" in f.values]
        minutes = sum(f.values["duration_min"] for f in told)
        lacking = len(found) - len(told)
        return Answer(
            f"{length(minutes)} {period.said}, in {counted(len(told), request)}."
            + (f" {lacking} more without a length." if lacking else ""),
            ids,
        )
    if want == "total" and request["type"] == "feeding":
        amounts = [Decimal(f.values["amount_ml"]) for f in found if "amount_ml" in f.values]
        if amounts:
            missing = len(
                [
                    f
                    for f in found
                    if f.values.get("kind") == "bottle" and "amount_ml" not in f.values
                ]
            )
            total = format(sum(amounts).normalize(), "f")
            return Answer(
                f"{total} ml {period.said}, from {len(amounts)} {'entry' if len(amounts) == 1 else 'entries'} with an amount."
                + (f" {missing} more without an amount." if missing else ""),
                [f.entry_id for f in found if "amount_ml" in f.values],
            )
        return Answer(f"No amount recorded {period.said}, in {counted(len(found), request)}.", ids)
    if want == "count":
        return Answer(f"{capital(counted(len(found), request))} recorded {period.said}.", ids)
    lines = [f"{when(f, now, zone)}: {describe(f)}" for f in reversed(found)]
    shown = "; ".join(lines[:6])
    more = f"; and {len(lines) - 6} more" if len(lines) > 6 else ""
    return Answer(
        f"{capital(counted(len(found), request))} {period.said}. {capital(shown)}{more}.", ids
    )


def doubts(facts: list[Fact], found: list[Fact], last: Fact, zone: ZoneInfo) -> list[str]:
    """Medicines that could be a later dose than the last one: without a time, or without a name."""
    if last.type != "medicine":
        return []

    def may_be_later(f: Fact) -> bool:
        if f.at is not None and last.at is not None:
            return f.at > last.at
        return f.day(zone) is None or f.day(zone) >= last.day(zone)

    later = [f for f in found if f is not last and f.at is None and may_be_later(f)]
    later += [
        f
        for f in facts
        if f.type == "medicine"
        and "name" not in f.values
        and f.values.get("kind") != "vitamin"
        and may_be_later(f)
    ]
    return list(dict.fromkeys(f.entry_id for f in later))


def counted(number: int, request: dict) -> str:
    if "name" in request:
        return f"{request['name']} {'once' if number == 1 else f'{number} times'}"
    return f"{number} {subject(request, number != 1)}"


def answer_sleep(want, facts, period, now, zone) -> Answer:
    slept, problems, bare, onset = sleeps(facts, now, zone)
    inside = [
        s for s in slept if (period.start is None or s.end >= period.start) and s.end <= period.end
    ]
    nights, naps = [s for s in inside if s.night], [s for s in inside if not s.night]
    open_nights = [p for p in problems if period.start is None or p.at >= period.start]
    ids = [i for s in inside for i in s.entry_ids]
    if not inside:
        since = f" Asleep since {onset.at.astimezone(zone):%H:%M}." if onset else ""
        return Answer(
            f"No sleep with a length recorded {period.said}.{since}",
            [onset.entry_id] if onset else [],
        )
    parts = []
    if want == "usual" and len(nights) > 1:
        lengths = [n.minutes for n in nights]
        parts.append(
            f"{len(nights)} nights recorded {period.said}: typically {length(median(lengths))}, "
            f"between {length(min(lengths))} and {length(max(lengths))}"
        )
    elif nights:
        parts.append(
            f"{length(sum(n.minutes for n in nights))} {'' if period.said == 'last night' else 'at night '}{period.said}"
            + (f", over {len(nights)} nights" if len(nights) > 1 else "")
        )
    if naps:
        word = "nap" if len(naps) == 1 else "naps"
        parts.append(
            f"{length(sum(n.minutes for n in naps))} in {len(naps)} {word}"
            + ("" if nights else f" {period.said}")
        )
    text = ". ".join(capital(p) for p in parts) + "."
    if any(n.unclear for n in nights):
        text += " This includes time awake whose length was not recorded."
    if open_nights:
        text += f" {len(open_nights)} {'night is' if len(open_nights) == 1 else 'nights are'} incomplete and not counted."
    lone = [b for b in bare if period.holds(b, zone) and b.values.get("phase") != "ended"]
    if lone:
        text += f" {len(lone)} more without a length."
    return Answer(text, ids)


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


# --- handover ---------------------------------------------------------------------------------


def handover(
    facts: list[Fact], since: datetime, now: datetime, zone: ZoneInfo, due: list[dict]
) -> list[dict]:
    """One screen for the parent who takes over. Every medicine is listed; what is missing is said."""
    period = Period(f"since {since.astimezone(zone):%H:%M}", since, now)
    inside = sorted((f for f in facts if period.holds(f, zone)), key=lambda f: rank(f, zone))
    ordered = sorted(facts, key=lambda f: rank(f, zone))
    sections = []

    def add(title: str, lines: list[str], ids: Iterable[str]) -> None:
        sections.append({"title": title, "lines": lines, "entry_ids": list(dict.fromkeys(ids))})

    def of(entry_type: str, among=None) -> list[Fact]:
        return [
            f
            for f in (inside if among is None else among)
            if f.type == entry_type and not is_planned(f.type, f.values)
        ]

    medicines = of("medicine")
    add(
        "Medicines",
        [f"{when(f, now, zone)}: {describe(f)}" for f in medicines]
        or [f"None recorded {period.said}"],
        [f.entry_id for f in medicines],
    )
    feeds = of("feeding")
    lines = [f"{when(f, now, zone)}: {describe(f)}" for f in feeds[-3:]]
    if len(feeds) > 3:
        lines.insert(0, f"{len(feeds)} recorded, the last 3:")
    milk = [Decimal(f.values["amount_ml"]) for f in feeds if "amount_ml" in f.values]
    if len(milk) > 1:
        lines.append(
            f"Milk {period.said}: {format(sum(milk).normalize(), 'f')} ml in {len(milk)} entries with an amount"
        )
    add(
        "Food and milk",
        lines or missing(of("feeding", ordered), period, now, zone),
        [f.entry_id for f in feeds],
    )
    sleeping = asleep_since(facts, zone)
    slept, _, _, _ = sleeps(facts, now, zone)
    recent = [s for s in slept if s.end >= since]
    lines = [f"Asleep since {sleeping.at.astimezone(zone):%H:%M}"] if sleeping else []
    lines += [
        f"{'Night' if s.night else 'Nap'} until {s.end.astimezone(zone):%H:%M}, {length(s.minutes)}"
        for s in recent[-4:]
    ]
    ids = [*([sleeping.entry_id] if sleeping else []), *(i for s in recent for i in s.entry_ids)]
    if not lines:
        lines = [f"{when(f, now, zone)}: {describe(f)}" for f in of("sleep")[-3:]]
        ids = [f.entry_id for f in of("sleep")[-3:]]
    add("Sleep", lines or missing(of("sleep", ordered), period, now, zone), ids)
    diapers = of("diaper")
    lines = (
        [f"{len(diapers)} recorded, last {when(diapers[-1], now, zone)}: {describe(diapers[-1])}"]
        if diapers
        else []
    )
    dirty = [f for f in diapers if of_kind(f, "dirty")]
    if dirty and dirty[-1] is not diapers[-1]:
        lines.append(f"Last dirty one {when(dirty[-1], now, zone)}")
    add(
        "Diapers",
        lines or missing(of("diaper", ordered), period, now, zone),
        [f.entry_id for f in diapers],
    )
    health = [f for f in inside if f.type in ("temperature", "symptom")]
    if health:
        add(
            "Temperature and symptoms",
            [f"{when(f, now, zone)}: {describe(f)}" for f in health],
            [f.entry_id for f in health],
        )
    other = [
        f
        for f in inside
        if f.type in ("observation", "hygiene", "mood", "milestone") and "day_emoji" not in f.values
    ]
    if other:
        add(
            "Also",
            [f"{when(f, now, zone)}: {describe(f)}" for f in other[-5:]],
            [f.entry_id for f in other[-5:]],
        )
    if due:
        add("Next", [f"{d['name']}: {d['said']}" for d in due], [])
    return sections


def missing(earlier: list[Fact], period: Period, now: datetime, zone: ZoneInfo) -> list[str]:
    dated = [f for f in earlier if f.day(zone)]
    last = f". Last one {when(dated[-1], now, zone)}" if dated else ""
    return [f"None recorded {period.said}{last}"]


# --- the page for the doctor ------------------------------------------------------------------

LISTED = {
    "symptoms": ("Symptoms", ("symptom",)),
    "temperatures": ("Temperatures", ("temperature",)),
    "medicines": ("Medicines", ("medicine",)),
    "growth": ("Weight and length", ("growth",)),
    "vaccines": ("Vaccines", ("vaccine",)),
    "notes": ("Notes and milestones", ("observation", "milestone")),
    "moods": ("Moods", ("mood",)),
}
PARTS = (*LISTED, "feeding", "sleep")
MOST_LINES = 400


def doctor(
    facts: list[Fact], parts: list[str], first: date, last: date, now: datetime, zone: ZoneInfo
) -> list[dict]:
    """As recorded by the parents, by day. A list that is cut says how much is missing."""
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    inside = sorted(
        (f for f in facts if f.day(zone) is not None and first <= f.day(zone) <= last),
        key=lambda f: rank(f, zone),
    )
    result = []
    for part in PARTS:
        if part not in parts:
            continue
        if part in LISTED:
            title, types = LISTED[part]
            found = [
                f
                for f in inside
                if f.type in types
                and not is_planned(f.type, f.values)
                and "day_emoji" not in f.values
            ]
            rows = [
                [
                    f.day(zone).isoformat(),
                    f"{f.at.astimezone(zone):%H:%M}" if f.at else "",
                    describe(f),
                ]
                for f in found
            ]
            result.append(
                {
                    "part": part,
                    "title": title,
                    "columns": ["Date", "Time", "Recorded"],
                    "rows": rows[:MOST_LINES],
                    "missing": max(0, len(rows) - MOST_LINES),
                    "days_without": [],
                }
            )
        elif part == "feeding":
            result.append(feeding_days(inside, days, zone))
        else:
            result.append(sleep_days(facts, days, now, zone))
    return result


def feeding_days(inside: list[Fact], days: list[date], zone: ZoneInfo) -> dict:
    rows, without = [], []
    for day in days:
        feeds = [f for f in inside if f.type == "feeding" and f.day(zone) == day]
        if not feeds:
            without.append(day.isoformat())
            continue
        milk = [Decimal(f.values["amount_ml"]) for f in feeds if "amount_ml" in f.values]
        foods = list(dict.fromkeys(food for f in feeds for food in f.values.get("foods", [])))
        said = (
            f"{format(sum(milk).normalize(), 'f')} ml ({len(milk)} with an amount)"
            if milk
            else "no amount recorded"
        )
        rows.append([day.isoformat(), str(len(feeds)), said, ", ".join(foods)])
    return {
        "part": "feeding",
        "title": "Milk and meals by day",
        "columns": ["Date", "Entries", "Milk", "Foods"],
        "rows": rows,
        "missing": 0,
        "days_without": without,
    }


def sleep_days(facts: list[Fact], days: list[date], now: datetime, zone: ZoneInfo) -> dict:
    slept, _, _, _ = sleeps(facts, now, zone)
    rows, without = [], []
    for day in days:
        ended = [s for s in slept if s.end.astimezone(zone).date() == day]
        nights, naps = [s for s in ended if s.night], [s for s in ended if not s.night]
        if not ended:
            without.append(day.isoformat())
            continue
        rows.append(
            [
                day.isoformat(),
                length(sum(n.minutes for n in nights))
                + (" with time awake" if any(n.unclear for n in nights) else "")
                if nights
                else "not recorded",
                f"{length(sum(n.minutes for n in naps))} ({len(naps)})"
                if naps
                else "none recorded",
            ]
        )
    return {
        "part": "sleep",
        "title": "Sleep by day (the night before, and naps)",
        "columns": ["Date", "Night", "Naps"],
        "rows": rows,
        "missing": 0,
        "days_without": without,
    }
