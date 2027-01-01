"""Spec 143: put the local model's reading and the rules together. Pure: no model, network, clock or storage.

The model says where one event ends and the next begins, what kind each is, and what it saw. Nothing it says is taken on
trust. Its quote must be the parent's own words. The rules read the same words again, and what they read stands. A
value that only the model saw must be written in the quote, and a number in a medicine or a temperature is always asked.
Where the two disagree the parent is asked. Words that no event used are read by the rules, so nothing is lost in silence.
"""

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app import care_proposals as rules
from app.care_types import FUTURE_TOLERANCE_MINUTES, canonical_values, value_problem

MOST = 20
KINDS = {
    "feeding": {"breast", "bottle", "solid", "other"},
    "diaper": {"wet", "dirty", "both", "dry"},
    "hygiene": {"bath", "nails", "skin_care", "teeth", "hair", "other"},
    "medicine": {"vitamin", "medicine"},
}
MEDICINE_UNITS = {
    "ml": r"ml|millilit\w*|mililit\w*",
    "mg": r"mg|milligram\w*|miligram\w*",
    "g": r"g|gram\w*|gramo\w*",
    "drops": r"drops?|gouttes?|gotas?",
    "tablets": r"tablets?|pills?|comprimes?|comprimidos?|pastillas?",
    "sachets": r"sachets?|sobres?",
}
# Words that join or point but say nothing that could be lost.
JOINING = re.compile(
    r"\b(?:and|then|also|plus|after|before|that|this|the|he|she|we|his|her|him|it|was|were|had|has|have|did|a|an|at|of|to|in"
    r"|et|puis|ensuite|aussi|apres|avant|il|elle|on|nous|son|sa|ses|lui|un|une|le|la|les|l|a|au|du|de|des|est|etait|eu"
    r"|y|luego|despues|tambien|el|ella|su|sus|una|los|las|del|al|en|fue|ha|baby|bebe)\b"
)
# A kind that says nothing without a value. A bath or a bare "wet diaper" does.
EMPTY_SAYS_NOTHING = {"mood", "growth", "temperature", "symptom", "vaccine", "hygiene"}
HALVES = {"half", "demi", "demie", "media"}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def plain(text: str) -> str:
    return " ".join(rules.fold(text).split())


def locate(text: str, quote: str, start: int) -> tuple[int, int] | None:
    """Where the parent wrote these words. Only case and spaces may differ."""
    words = quote.split()
    if not words:
        return None
    pattern = re.compile(r"\s+".join(re.escape(w) for w in words), re.IGNORECASE)
    found = pattern.search(text, start) or pattern.search(text)
    if found is None:
        # A model often closes a quote with a full stop of its own.
        trimmed = quote.strip(" .,;:!?\"'“”«»")
        return locate(text, trimmed, start) if trimmed and trimmed != quote.strip() else None
    return found.span()


def written(value: str, quote: str) -> bool:
    found, folded = plain(value), plain(quote)
    return bool(found) and re.search(rf"(?<!\w){re.escape(found)}(?!\w)", folded) is not None


def same_number(a: object, b: object) -> bool:
    return Decimal(str(a)) == Decimal(str(b))


def number_written(value: object, quote: str) -> bool:
    return any(same_number(value, n.replace(",", ".")) for n in NUMBER.findall(quote))


def suggested(event: dict, entry_type: str, quote: str) -> tuple[dict, list[str]]:
    """The model's values for this type that the parent's words support, and the sentences to confirm."""
    values: dict = {}
    check: list[str] = []
    kind, amount, unit = event.get("kind"), event.get("amount"), event.get("unit")
    if kind in KINDS.get(entry_type, ()):
        values["kind"] = kind
    number = None if amount is None else format(Decimal(str(amount)).normalize(), "f")
    if entry_type == "feeding":
        foods = [f for f in event.get("foods", []) if written(f, quote)]
        if foods:
            values["foods"] = foods
            values.setdefault("kind", "solid")
        if "meal" in event:
            values["meal"] = event["meal"]
        if number is not None and unit in (None, "ml"):
            values["amount_ml"] = number
            usual = kind == "bottle" and 10 <= amount <= rules.CHECK_BOTTLE_ABOVE_ML
            # "Biberon 150" is millilitres: a number the parent wrote beside a bottle, in the usual range.
            if not number_written(amount, quote) or not (
                usual or rules.ML.search(rules.spoken(quote))
            ):
                check.append(f"Read as {number} ml. Is that right?")
    elif entry_type == "sleep":
        for key in ("part", "phase"):
            if key in event:
                values[key] = event[key]
    elif entry_type == "medicine":
        if "name" in event and written(event["name"], quote):
            values["name"] = event["name"]
        if number is not None and unit in MEDICINE_UNITS:
            values["amount"], values["unit"] = number, unit
            check.append(
                f"Read as {number} {unit.rstrip('s') if number == '1' else unit}. Is that right?"
            )
    elif entry_type == "temperature":
        if number is not None and unit in ("C", "F"):
            values["value"], values["unit"] = number, unit
            check.append(f"Read as {number} °{unit}. Is that right?")
    elif entry_type == "mood" and "mood" in event:
        values["mood"] = event["mood"]
    elif entry_type in ("symptom", "vaccine") and "name" in event and written(event["name"], quote):
        values["name"] = event["name"]
    elif entry_type == "hygiene" and "name" in event and written(event["name"], quote):
        values["product"] = event["name"]
    if entry_type in ("sleep", "feeding") and "duration_min" in event:
        minutes = event["duration_min"]
        values["duration_min"] = minutes
        check.append(f"Read as {minutes} minutes. Is that right?")
    return values, check


def merge(mine: dict, theirs: dict, check: list[str], entry_type: str) -> tuple[dict, list[str]]:
    """What the rules read stands. The model fills the gaps; a different number is asked, never chosen."""
    values, asked = dict(mine), []
    numeric = {"amount_ml", "duration_min", "amount", "value"}
    for key, value in theirs.items():
        if key == "foods" and "foods" in mine:
            if better_foods(mine["foods"], value):
                values["foods"] = value
        elif key not in mine:
            # An amount belongs with its unit: half a pair is never added to the other half.
            if key in ("amount", "unit", "value") and ({"amount", "unit", "value"} & set(mine)):
                continue
            values[key] = value
        elif key in numeric and not same_number(mine[key], value):
            asked.append(f"Check the number: {rules.shown(str(mine[key]))}. Is it right?")
    for sentence in check:
        if entry_type == "feeding":
            key = "duration_min" if "minutes" in sentence else "amount_ml"
        else:
            key = {"sleep": "duration_min", "medicine": "amount", "temperature": "value"}[
                entry_type
            ]
        if key in values and key not in mine:
            asked.append(sentence)
    return values, asked


def better_foods(mine: list[str], theirs: list[str]) -> bool:
    """The model's list names every food the rules found: same foods, cleaner names, or more of them."""
    return all(any(written(t, m) or written(m, t) for t in theirs) for m in mine)


def local_time(event: dict, key: str, now: datetime, zone: ZoneInfo) -> datetime | None:
    """The model's clock time as an instant: on the day it names, else the last time that clock time came."""
    if key not in event:
        return None
    today = now.astimezone(zone).date()
    clock = time.fromisoformat(event[key])
    try:
        day = date.fromisoformat(event["day"]) if "day" in event else today
    except ValueError:
        day = today
    if abs((today - day).days) > 366:
        return None
    found = rules.readings(day, (clock.hour, clock.minute), zone)
    return found[0] if len(found) == 1 else None


def clock_written(at: datetime, words: str, zone: ZoneInfo) -> bool:
    """The hour is in the text as a number, on a 12 or a 24 hour clock."""
    hour = at.astimezone(zone).hour
    return any(
        int(n) in (hour, hour - 12, hour + 12) for n in re.findall(r"(?<!\d)\d{1,2}(?!\d)", words)
    )


def option(at: datetime, now: datetime, zone: ZoneInfo) -> tuple[str, dict]:
    local = at.astimezone(zone)
    days = (now.astimezone(zone).date() - local.date()).days
    day = {0: "", 1: " yesterday"}.get(days, f" on {local:%Y-%m-%d}")
    return f"{local:%H:%M}{day}", {"precision": "exact", "at": rules.iso_utc(at)}


def settle_time(
    event: dict, item: dict, why: dict, text: str, now: datetime, zone: ZoneInfo
) -> None:
    """Use the model's time only to answer a question the rules have, or to raise one. Never to overrule them."""
    at = local_time(event, "time", now, zone)
    if at is None:
        return
    if (at - now).total_seconds() > FUTURE_TOLERANCE_MINUTES * 60 and item["type"] != "appointment":
        return
    label, occurrence = option(at, now, zone)
    question, mine = why["question"], item["occurrence"]
    if not clock_written(at, text, zone):
        # "At a quarter to one": no number to compare with, so it is only ever offered.
        if question is None and (why["time"] or mine == rules.NO_WRITTEN_TIME):
            why["question"] = rules.choose_when(
                f"Read as {label}. Is that right?", [(label, occurrence), *rules.NOW_OR_NO_TIME]
            )
        return
    if question is not None:
        hours = [o for o in question["options"] if re.fullmatch(r"\d{2}:00", o["label"])]
        if [o["occurrence"] for o in hours] == [occurrence]:
            # "At 10" said at 14:30 can only be this morning, and both read it so.
            why["question"], item["occurrence"] = None, occurrence
        return
    if why["time"]:
        why["question"] = rules.choose_when(
            "When did this happen?", [(label, occurrence), *rules.NOW_OR_NO_TIME]
        )
    elif mine == rules.NO_WRITTEN_TIME:
        prompt = "The time is written with something else. Is it also the time of this one?"
        why["question"] = rules.choose_when(prompt, [(label, occurrence), *rules.NOW_OR_NO_TIME])
    elif "at" in mine and mine["at"] != occurrence["at"]:
        read = option(datetime.fromisoformat(mine["at"]), now, zone)
        why["question"] = rules.choose_when(
            "Which time did you mean?", [read, (label, occurrence), rules.NOW_OR_NO_TIME[1]]
        )


def settle_length(event: dict, item: dict, now: datetime, zone: ZoneInfo) -> str | None:
    """A sleep with a start and an end that only the model could read: the length is worked out here and asked."""
    if item["type"] != "sleep" or "duration_min" in item["values"]:
        return None
    start, end = (local_time(event, key, now, zone) for key in ("time", "end_time"))
    if start is None or end is None or item["occurrence"].get("at") != rules.iso_utc(start):
        return None
    if end <= start:
        end += timedelta(days=1)
    minutes = int((end - start).total_seconds() // 60)
    if not 1 <= minutes <= 16 * 60 or end > now + timedelta(minutes=FUTURE_TOLERANCE_MINUTES):
        return None
    item["values"]["duration_min"] = minutes
    return f"Read as {minutes // 60} h {minutes % 60:02d}. Is that right?"


def one(event: dict, quote: str, *, asked: bool, text: str, now: datetime, zone: ZoneInfo) -> dict:
    entry_type, folded = event["type"], rules.fold(quote)
    item, why = rules.read_as(quote, entry_type, now, zone, rules.blank_proposal(1, quote))
    mine = item["values"]
    theirs, check = suggested(event, entry_type, quote)
    theirs = {
        k: v
        for k, v in theirs.items()
        if k in ("amount", "unit", "value") or not value_problem(entry_type, {k: v})
    }
    values, sentences = merge(mine, theirs, check, entry_type)
    if value_problem(entry_type, values):
        values, sentences = dict(mine), []
    item["values"] = values
    if "foods" in values:
        # "Half a banana" is no time of day.
        why["time"] = [w for w in why["time"] if rules.fold(w).strip() not in HALVES]
    settle_time(event, item, why, text, now, zone)
    if (length := settle_length(event, item, now, zone)) is not None:
        sentences.append(length)
    if set(values) - set(mine):
        # The rules asked about a number or words that the model placed: they are not left over any more.
        placed = [str(v) for k, v in values.items() if k in ("amount_ml", "amount", "value")]
        why["numbers"] = [
            n
            for n in why["numbers"]
            if not any(
                re.fullmatch(NUMBER, n) and same_number(n.replace(",", "."), p) for p in placed
            )
        ]
        if "foods" in values and (why["sentence"] or "").startswith("Not saved as food"):
            why["sentence"] = None
        if (again := rules.amount_check(entry_type, values)) and again not in (
            why["sentence"] or ""
        ):
            sentences.append(again)
    sentence = " ".join(s for s in [why["sentence"], *sentences] if s) or None
    question = rules.ask_question(
        why["question"],
        item["occurrence"],
        why["time"],
        why["numbers"],
        sentence,
        why["keep_label"],
    )
    item["values"] = canonical_values(entry_type, item["values"])
    item["followups"] = [
        *(f for f in rules.followups_for(entry_type, item["values"])),
        *rules.which_sleep(entry_type, item["values"], item["occurrence"], now, zone),
        *(
            f
            for f in item["followups"]
            if f["field"] in ("duration_min", "value", "unit") and f["field"] not in item["values"]
        ),
    ]
    if (
        entry_type == "sleep"
        and "end_time" in event
        and "duration_min" not in item["values"]
        and not any(f["field"] == "duration_min" for f in item["followups"])
    ):
        item["followups"].append(
            {
                "field": "duration_min",
                "kind": "number",
                "label": "How long, in minutes? (optional)",
            }
        )
    told = set(item["values"]) - (set() if entry_type == "hygiene" else {"kind"})
    if question is None and entry_type in EMPTY_SAYS_NOTHING and not told:
        # The model named a kind and nothing that the parent's words support: never ready to save.
        sentence = f"Read as {entry_type}, without any detail. Keep it?"
        question = rules.ask_question(None, item["occurrence"], [], [], sentence, "Yes, keep it")
    item["question"] = question
    seen = rules.classify(folded)
    unsure = event.get("happened", "yes") != "yes"
    other = seen[0] if len(seen) == 1 and seen[0] != entry_type else None
    # Spec 145: a kind or a number that only the model read is never saved without a tap.
    item["model_only"] = entry_type not in seen or bool(
        (set(values) - set(mine)) & {"amount_ml", "duration_min"}
    )
    if unsure or other or rules.doubtful(folded, seen or [entry_type], asked=asked):
        return ask_type(
            item, entry_type, other, unsure=other is None, quote=quote, now=now, zone=zone
        )
    item["status"] = (
        "needs_decision"
        if question or (entry_type == "medicine" and "name" not in item["values"])
        else "clear"
    )
    return item


def ask_type(item, entry_type, other, *, unsure, quote, now, zone) -> dict:
    """The type is the parent's to say. Each choice keeps the values that were read for it."""
    offered = {entry_type: item["values"]}
    if other is not None:
        second, _ = rules.read_as(quote, other, now, zone, rules.blank_proposal(1, quote))
        offered[other] = second["values"]
    options = [*offered, "observation"] if not unsure else ["observation", *offered]
    asked = item["question"]
    # Only a question about the time is still open after the type is chosen: the others are about values shown then.
    return {
        **item,
        "type": None,
        "values": {},
        "followups": [],
        "status": "needs_decision",
        "question": rules.question_for_types(list(dict.fromkeys(options))),
        "when_question": asked,
        "values_by_type": {k: v for k, v in offered.items() if v},
    }


def left_over(text: str, spans: list[tuple[int, int]]) -> list[str]:
    """The parts of the text that no event quotes and that say something."""
    blank = list(text)
    for start, end in spans:
        blank[start:end] = "\n" * (end - start)
    parts = []
    for part in re.split(r"\n+|[;!?]+|\.(?=\s|$)", "".join(blank)):
        said = JOINING.sub(" ", rules.fold(part))
        if re.search(r"\d|[^\W\d_]{3,}", said):
            parts.append(
                re.sub(
                    r"^(?:(?:and|then|et|puis|ensuite|y|luego)\s+)+",
                    "",
                    part.strip(" ,:-"),
                    flags=re.IGNORECASE,
                )
            )
    return [p for p in parts if p]


def combine(text: str, events: list[dict], now: datetime, zone: ZoneInfo) -> list[dict]:
    """Proposals in the shape of ``care_proposals.propose``. Raises ``ValueError`` when no quote is the parent's."""
    found, spans, cursor = [], [], 0
    seen: set[tuple[int, int, str]] = set()
    for event in events:
        span = locate(text, event["quote"], cursor)
        if span is None or (*span, event["type"]) in seen:
            continue
        seen.add((*span, event["type"]))
        spans.append(span)
        cursor = span[1]
        asked = re.match(r"\s*\?", text[span[1] :]) is not None or text[span[0] : span[1]].endswith(
            "?"
        )
        quote = text[span[0] : span[1]].strip()
        found.append((span[0], one(event, quote, asked=asked, text=text, now=now, zone=zone)))
    if not found:
        raise ValueError("Nothing was quoted from the text")
    types = {t for _, item in found for t in (item["type"], *item.get("values_by_type", {})) if t}
    for part in left_over(text, spans):
        at = text.find(part)
        for item in rules.propose(part, now, zone):
            found.append((at if at >= 0 else len(text), item))
            types.add(item["type"])
    # An event the rules are sure of and the model did not mention at all is asked, not dropped.
    for item in rules.propose(text, now, zone):
        if item["type"] is not None and item["type"] not in types:
            found.append((max(text.find(item["source_text"]), 0), missed(item)))
    found.sort(key=lambda pair: pair[0])
    ends = [m.start() for m in rules.SPLITTERS.finditer(text)]
    sentences = [sum(end < at for end in ends) for at, _ in found]
    items = [item for _, item in found]
    rules.share_times(items, sentences)
    rules.one_night(items, sentences)
    return [{**item, "ref": f"p{n}"} for n, item in enumerate(items[:MOST], start=1)]


def missed(item: dict) -> dict:
    if item["question"] is not None:
        return item
    question = rules.ask_question(
        None, item["occurrence"], [], [], f"Also read as {item['type']}. Keep it?", "Yes, keep it"
    )
    return {**item, "question": question, "status": "needs_decision"}
