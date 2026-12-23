"""Spec 121: a deterministic local proposer for typed capture. No model, network or storage.

Its output is an untrusted proposal: the confirmation endpoint validates everything again and only a
parent's explicit Save creates events. The proposer never invents a value. It extracts only what the
text states, leaves everything else unknown, and turns any doubt (no recognised event, two possible
event types, an explicit time that would lie in the future) into an inline question with concrete
options. Keyword coverage for English, French and Spanish is deliberately small (open question Q2).
"""

import re
import unicodedata
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.care_types import (
    ENTRY_TYPES,
    FUTURE_TOLERANCE_MINUTES,
    canonical_values,
    value_problem,
)

# Order is the tie-break for a single strong match; two different matches always ask.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "vaccine": ("vaccine", "vaccin", "vacuna", "vaccination"),
    "appointment": ("appointment", "rdv", "rendez-vous", "rendezvous", "cita"),
    "temperature": ("temperature", "fever", "fievre", "temperatura", "fiebre", "degrees", "degres"),
    "medicine": (
        "vitamin",
        "vitamine",
        "vitamina",
        "medicine",
        "medication",
        "paracetamol",
        "ibuprofen",
        "ibuprofene",
        "ibuprofeno",
        "sirop",
        "jarabe",
        "gouttes",
        "drops",
        "gotas",
        "medicament",
        "medicamento",
    ),
    "growth": (
        "weighs",
        "weighed",
        "weight",
        "poids",
        "pese",
        "peso",
        "pesa",
        "length",
        "taille",
        "talla",
        "mide",
    ),
    "diaper": (
        "diaper",
        "nappy",
        "poop",
        "pooped",
        "pee",
        "peed",
        "couche",
        "selle",
        "selles",
        "caca",
        "pipi",
        "panal",
        "popo",
        "cambio de panal",
    ),
    "feeding": (
        "milk",
        "bottle",
        "biberon",
        "lait",
        "leche",
        "breast",
        "allait",
        "teta",
        "pecho",
        "ate",
        "eat",
        "eaten",
        "mange",
        "mangé",
        "comio",
        "comido",
        "meal",
        "repas",
        "comida",
        "puree",
        "compote",
        "papilla",
        "lunch",
        "dejeuner",
        "almuerzo",
        "dinner",
        "diner",
        "cena",
        "snack",
        "goute",
        "merienda",
        "fed",
        "nursed",
        "biberón",
    ),
    "sleep": (
        "slept",
        "sleep",
        "nap",
        "napped",
        "woke",
        "asleep",
        "dort",
        "dormi",
        "sieste",
        "reveille",
        "endormi",
        "durmio",
        "siesta",
        "desperto",
        "dormido",
        "se endormit",
        "sommeil",
        "sueno",
    ),
    "hygiene": (
        "bath",
        "bain",
        "bano",
        "shower",
        "nails",
        "ongles",
        "unas",
        "teeth",
        "dents",
        "dientes",
        "cream",
        "creme",
        "crema",
        "shampoo",
        "shampooing",
        "champu",
    ),
    "symptom": (
        "cough",
        "coughing",
        "toux",
        "tos",
        "rash",
        "eruption",
        "erupcion",
        "vomit",
        "vomited",
        "vomi",
        "vomito",
        "runny nose",
        "nez qui coule",
        "mocos",
        "colic",
        "coliques",
        "colicos",
    ),
    "mood": (
        "fussy",
        "cranky",
        "grumpy",
        "happy",
        "calm",
        "cried",
        "crying",
        "tired",
        "irritable",
        "grognon",
        "heureux",
        "calme",
        "pleure",
        "fatigue",
        "feliz",
        "contento",
        "tranquilo",
        "lloro",
        "llora",
        "cansado",
    ),
    "milestone": (
        "first steps",
        "first step",
        "first time",
        "first word",
        "premier pas",
        "premiere fois",
        "premiers pas",
        "primer paso",
        "primeros pasos",
        "primera vez",
        "rolled over",
        "crawled",
        "smiled for the first",
    ),
}

DIAPER_WET = ("pee", "peed", "wet", "pipi", "mouille", "mojado", "orina")
DIAPER_DIRTY = (
    "poop",
    "pooped",
    "poo",
    "caca",
    "selle",
    "selles",
    "dirty",
    "sucia",
    "sucio",
    "popo",
)
SLEEP_STARTED = (
    "went to sleep",
    "fell asleep",
    "asleep",
    "endormi",
    "se endormit",
    "se durmio",
    "dormido",
    "put down",
)
SLEEP_ENDED = ("woke", "wake", "reveille", "desperto", "se reveille", "wake up")
MOOD_WORDS = {
    "happy": ("happy", "heureux", "feliz", "contento"),
    "calm": ("calm", "calme", "tranquilo"),
    "fussy": ("fussy", "cranky", "grumpy", "irritable", "grognon"),
    "crying": ("cried", "crying", "pleure", "lloro", "llora"),
    "tired": ("tired", "fatigue", "cansado"),
}
HYGIENE_KIND = {
    "bath": ("bath", "bain", "bano", "shower"),
    "nails": ("nails", "ongles", "unas"),
    "teeth": ("teeth", "dents", "dientes"),
    "skin_care": ("cream", "creme", "crema"),
    "hair": ("shampoo", "shampooing", "champu"),
}
SYMPTOM_NAME = (
    "cough",
    "toux",
    "tos",
    "rash",
    "eruption",
    "erupcion",
    "vomit",
    "vomi",
    "vomito",
    "runny nose",
    "nez qui coule",
    "mocos",
    "colic",
    "coliques",
    "colicos",
)
EAT_VERBS = re.compile(
    r"\b(?:ate|eats|eating|had|mange|mangé|a mange|comio|comió|tomo)\s+(?P<foods>.+)$",
    re.IGNORECASE,
)
CONJUNCTION = re.compile(r"\s+(?:and|et|y|with|avec|con|&)\s+|,", re.IGNORECASE)
SPLITTERS = re.compile(
    r"[;!?\n]+|\.(?=\s|$)|\s+(?:then|puis|ensuite|luego|despues|después)\s+", re.IGNORECASE
)
AND_SPLIT = re.compile(r"\s+(?:and|et|y)\s+", re.IGNORECASE)
CLOCK = re.compile(
    r"(?<![\w:])(?P<h1>[01]?\d|2[0-3]):(?P<m1>[0-5]\d)(?!\d)"
    r"|(?<![\w:])(?P<h2>1[0-2]|0?[1-9])\s*(?P<ampm>am|pm)\b"
    r"|\b(?:at|à|a las|a la|vers)\s+(?P<h3>[01]?\d|2[0-3])\s*[:h]\s*(?P<m3>[0-5]\d)?(?!\d)",
    re.IGNORECASE,
)
DAY_BACK = re.compile(r"\b(?:yesterday|hier|ayer)\b", re.IGNORECASE)
ML = re.compile(r"(?<![\w.])(?P<n>\d{1,5}(?:[.,]\d{1,2})?)\s*ml\b", re.IGNORECASE)
MEDICINE_AMOUNT = re.compile(
    r"(?<![\w.])(?P<n>\d{1,5}(?:[.,]\d{1,2})?)\s*(?P<u>ml|mg|g|drops?|gouttes?|gotas?)\b",
    re.IGNORECASE,
)
MINUTES = re.compile(r"(?<![\w.])(?P<n>\d{1,4})\s*(?:min|mins|minutes?|mn)\b", re.IGNORECASE)
HOURS = re.compile(r"(?<![\w.])(?P<n>\d{1,2})\s*(?:hours?|hrs?|heures?|horas?)\b", re.IGNORECASE)
TEMPERATURE = re.compile(
    r"(?<![\w.])(?P<n>\d{2}(?:[.,]\d)?)\s*(?:°\s*(?P<u1>[cf])?|(?P<u2>[cf])\b|degrees?\s*(?P<u3>[cf])?|degres?\s*(?P<u4>[cf])?)",
    re.IGNORECASE,
)
WEIGHT_KG = re.compile(r"(?<![\w.])(?P<n>\d{1,2}(?:[.,]\d{1,3})?)\s*kg\b", re.IGNORECASE)
LENGTH_CM = re.compile(r"(?<![\w.])(?P<n>\d{2,3}(?:[.,]\d)?)\s*cm\b", re.IGNORECASE)
VITAMIN = re.compile(r"\b(?:vitamin|vitamine|vitamina)\s+(?P<l>[a-eA-E]\d?)\b", re.IGNORECASE)


def fold(text: str) -> str:
    stripped = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in stripped if not unicodedata.combining(c))


def has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(fold(w))}(?![a-z])", text) for w in words)


def classify(folded: str) -> list[str]:
    return [name for name, words in KEYWORDS.items() if has(folded, words)]


def number(raw: str) -> str:
    return raw.replace(",", ".")


def fragments(text: str) -> list[str]:
    result: list[str] = []
    for part in SPLITTERS.split(text):
        for piece in re.split(r",\s*(?=\D)", part or ""):
            piece = piece.strip(" ,")
            if not piece:
                continue
            halves = AND_SPLIT.split(piece)
            # Split on a conjunction only when each side is itself a recognised event.
            if len(halves) > 1 and all(len(classify(fold(h))) == 1 for h in halves):
                result.extend(h.strip() for h in halves)
            else:
                result.append(piece)
    return result[:20]


def occurrence_for(fragment: str, now: datetime, zone: ZoneInfo, entry_type: str | None):
    """Return (occurrence, question). An explicit clock time wins over the entry time."""
    match = CLOCK.search(fragment)
    if not match:
        return {"precision": "exact"}, None
    if match["h1"] is not None:
        hour, minute = int(match["h1"]), int(match["m1"])
    elif match["h2"] is not None:
        hour, minute = int(match["h2"]) % 12 + (12 if match["ampm"].lower() == "pm" else 0), 0
    else:
        hour, minute = int(match["h3"]), int(match["m3"] or 0)
    local_now = now.astimezone(zone)
    day = local_now.date() - (timedelta(days=1) if DAY_BACK.search(fragment) else timedelta())
    at = datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(UTC)
    occurrence = {"precision": "exact", "at": at.isoformat().replace("+00:00", "Z")}
    if entry_type != "appointment" and (at - now).total_seconds() > FUTURE_TOLERANCE_MINUTES * 60:
        yesterday = (at - timedelta(days=1)).isoformat().replace("+00:00", "Z")
        return occurrence, {
            "kind": "choose_occurrence",
            "prompt": "That time is later than now. Which did you mean?",
            "options": [
                {
                    "label": "Yesterday at that time",
                    "occurrence": {"precision": "exact", "at": yesterday},
                },
                {"label": "Now (entry time)", "occurrence": {"precision": "exact"}},
            ],
        }
    return occurrence, None


def values_for(entry_type: str, fragment: str, folded: str) -> dict:
    values: dict = {}
    if entry_type == "feeding":
        if has(folded, ("breast", "allait", "teta", "pecho", "nursed")):
            values["kind"] = "breast"
        elif has(folded, ("bottle", "biberon")):
            values["kind"] = "bottle"
        if (m := ML.search(fragment)) is not None:
            values["amount_ml"] = number(m["n"])
        if (m := MINUTES.search(fragment)) is not None:
            values["duration_min"] = int(m["n"])
        eaten = EAT_VERBS.search(fragment)
        if eaten:
            body = CLOCK.sub("", eaten["foods"])
            foods = [f.strip(" .") for f in CONJUNCTION.split(body)]
            foods = [f for f in foods if f and len(f) <= 64 and not re.search(r"\d", f)]
            if foods and "kind" not in values:
                values["kind"] = "solid"
            if foods:
                values["foods"] = foods[:12]
    elif entry_type == "diaper":
        wet, dirty = has(folded, DIAPER_WET), has(folded, DIAPER_DIRTY)
        if wet and dirty:
            values["kind"] = "both"
        elif wet:
            values["kind"] = "wet"
        elif dirty:
            values["kind"] = "dirty"
    elif entry_type == "sleep":
        if has(folded, SLEEP_ENDED):
            values["phase"] = "ended"
        elif has(folded, SLEEP_STARTED):
            values["phase"] = "started"
        if (m := MINUTES.search(fragment)) is not None:
            values["duration_min"] = int(m["n"])
        elif (m := HOURS.search(fragment)) is not None:
            values["duration_min"] = int(m["n"]) * 60
    elif entry_type == "hygiene":
        for kind, words in HYGIENE_KIND.items():
            if has(folded, words):
                values["kind"] = kind
                break
    elif entry_type == "medicine":
        values["kind"] = (
            "vitamin" if has(folded, ("vitamin", "vitamine", "vitamina")) else "medicine"
        )
        if (m := VITAMIN.search(fragment)) is not None:
            values["name"] = f"vitamin {m['l'].upper()}"
        if (m := MEDICINE_AMOUNT.search(fragment)) is not None:
            unit = m["u"].lower()
            unit = "drops" if unit.startswith(("drop", "goutte", "gota")) else unit
            values["amount"], values["unit"] = number(m["n"]), unit
    elif entry_type == "temperature":
        if (m := TEMPERATURE.search(fragment)) is not None:
            unit = next((m[g] for g in ("u1", "u2", "u3", "u4") if m[g]), None)
            if unit:
                values["value"], values["unit"] = number(m["n"]), unit.upper()
    elif entry_type == "symptom":
        for word in SYMPTOM_NAME:
            found = re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", fold(fragment))
            if found:
                values["name"] = word
                break
    elif entry_type == "mood":
        for mood, words in MOOD_WORDS.items():
            if has(folded, words):
                values["mood"] = mood
                break
    elif entry_type == "growth":
        if (m := WEIGHT_KG.search(fragment)) is not None:
            values["weight_g"] = str(round(float(number(m["n"])) * 1000, 1)).rstrip("0").rstrip(".")
        if (m := LENGTH_CM.search(fragment)) is not None:
            values["length_cm"] = number(m["n"])
    elif entry_type in {"milestone", "observation"}:
        values["text"] = fragment.strip()
    elif entry_type == "appointment":
        values["title"] = fragment.strip()[:200]
    return values


def followups_for(entry_type: str, values: dict) -> list[dict]:
    result = []
    if (
        entry_type == "feeding"
        and "amount_ml" not in values
        and values.get("kind") in {"bottle", None}
        and "foods" not in values
    ):
        result.append({"field": "amount_ml", "kind": "number", "label": "How many ml? (optional)"})
    if entry_type == "diaper" and "kind" not in values:
        result.append(
            {
                "field": "kind",
                "kind": "choice",
                "label": "Wet, dirty or both? (optional)",
                "options": ["wet", "dirty", "both"],
            }
        )
    if entry_type == "medicine" and "name" not in values:
        result.append({"field": "name", "kind": "text", "label": "Which one? (optional)"})
    return result


def question_for_types(options: list[str]) -> dict:
    return {
        "kind": "choose_type",
        "prompt": "What should this be saved as?",
        "options": options,
    }


def propose(text: str, now: datetime, zone: ZoneInfo) -> list[dict]:
    """Return proposals for ``text``. Every proposal has ``status`` clear or needs_decision."""
    proposals = []
    for index, fragment in enumerate(fragments(text), start=1):
        folded = fold(fragment)
        matches = classify(folded)
        base = {"ref": f"p{index}", "source_text": fragment[:500], "note": None, "followups": []}
        if len(matches) != 1:
            options = matches if matches else []
            if "observation" not in options and len(fragment) <= 500:
                options = [*options, "observation"]
            proposals.append(
                {
                    **base,
                    "type": None,
                    "occurrence": {"precision": "exact"},
                    "values": {},
                    "status": "needs_decision",
                    "question": question_for_types(options),
                }
            )
            continue
        entry_type = matches[0]
        occurrence, question = occurrence_for(fragment, now, zone, entry_type)
        values = values_for(entry_type, fragment, folded)
        if value_problem(entry_type, values):
            # A half-understood value is dropped rather than guessed; the text stays with the parent.
            values = {k: v for k, v in values.items() if not value_problem(entry_type, {k: v})}
            if value_problem(entry_type, values):
                values = {}
        proposals.append(
            {
                **base,
                "type": entry_type,
                "occurrence": occurrence,
                "values": canonical_values(entry_type, values)
                if not value_problem(entry_type, values)
                else {},
                "status": "needs_decision" if question else "clear",
                "question": question,
                "followups": followups_for(entry_type, values),
            }
        )
    if not all(p["type"] is None or p["type"] in ENTRY_TYPES for p in proposals):
        raise RuntimeError("care proposal produced an entry type outside ENTRY_TYPES")
    return proposals
