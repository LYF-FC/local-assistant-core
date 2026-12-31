"""Spec 144: what a question asks for. Pure: no database, clock, model or storage.

A question becomes one of a fixed set of requests, by word rules or by a local model that never sees the journal. The
answer is worked out by ``care_facts`` from the entries. A question that asks for advice gets the facts, never a yes.
"""

import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app import care_proposals as rules
from app.care_facts import Period
from app.care_types import SAME_MEDICINE, medicine_identity

STARTS = re.compile(
    r"^\s*(?:when|what|which|how|did|does|has|have|is|was|were|can|could|should|may"
    r"|quand|combien|quel(?:le)?s?|est-ce|qu'est|que |quoi|comment|a-t-(?:il|elle)|il a (?:deja|dormi combien)|depuis quand|peut-on|puis-je"
    r"|cuando|cuanto|cuanta|cuantos|cuantas|que |cual|como|puedo|ha (?:comido|dormido|tomado|tenido))\b"
)
WANT = (
    ("last", r"\blast (?!night|week|month)|\bdernier|\bderniere|\bultim[oa]\b|\bsince when\b|\bdepuis quand\b"),
    ("first", r"\bfirst\b|\bpremiere? fois\b|\bprimera vez\b"),
    ("total", r"\bhow much\b|\bhow long\b|\bcombien de (?:lait|temps|ml)\b|\bcuant[oa] (?:leche|tiempo)\b"),
    ("count", r"\bhow many\b|\bcombien de\b|\bcuant[oa]s\b"),
    ("ever", r"\bever\b|\balready\b|\bdeja\b|\balguna vez\b|^\s*(?:has|did|have)\b|^\s*ha (?:comido|tomado|tenido)\b|\ba-t-(?:il|elle)\b"),
    ("usual", r"\bhow (?:did|has|does|is) (?:he|she|the baby|baby)?\s*(?:been )?sle\w*|\bcomment (?:a|il a|elle a|dort).*dor\w*|\bcomo (?:ha dormido|durmio|duerme)\b"),
    ("list", r"\bwhat\b|\bwhich\b|\bquoi\b|\bqu'est\b|\bquel|\bque (?:ha|comio)\b"),
)  # fmt: skip
SPANS = (
    ("last_night", r"\blast night\b|\bcette nuit\b|\bla nuit derniere\b|\banoche\b|\besta noche\b"),
    ("yesterday", r"\byesterday\b|\bhier\b|\bayer\b"),
    ("today", r"\btoday\b|\baujourd'?\s?hui\b|\bhoy\b"),
    ("7_days", r"\b(?:this|last|past) week\b|\bcette semaine\b|\bla semaine derniere\b|\besta semana\b|\b7 (?:days|jours|dias)\b"),
    ("28_days", r"\b(?:this|last|past) month\b|\bce mois\b|\beste mes\b|\b(?:28|30) (?:days|jours|dias)\b"),
)  # fmt: skip
# Asks what to do. Butler answers with what was recorded and says that it does not advise.
ADVICE = re.compile(
    r"\b(?:can (?:i|we)|could (?:i|we)|should (?:i|we)|may (?:i|we)|(?:is|was) (?:it|that|this) (?:ok|okay|safe|normal|enough|too)"
    r"|too much|too little|enough|puis-je|peut-on|on peut|je peux|dois-je|faut-il|est-ce normal|c'est normal|trop|assez"
    r"|puedo|podemos|debo|es normal|demasiad[oa]|suficiente)\b"
)
# Words of a question that carry nothing else. Any other word left over means that the rules did not understand it.
PLAIN = re.compile(
    r"\b(?:a|an|the|of|did|does|do|has|have|had|he|she|his|her|baby|it|is|was|were|there|been|be|get|got|take|took|taken|taking"
    r"|given|give|gave|drink|drunk|drank|eat|eaten|ate|so|far|time|in|at|for|when|what|which|how|many|much|long|ever|already|first|last"
    r"|recorded|we|i|you|her|him|dose|doses|dernier|derniere|premiere|fois|prise|quand|combien|quel|quelle|quels|quelles|de|du|des|d|la|le|les"
    r"|l|un|une|il|elle|on|t|a-t|est|ce|que|qu|quoi|etait|eu|ete|deja|pris|prise|bu|donne|son|sa|ses|bebe|depuis|y|en"
    r"|cuando|cuanto|cuanta|cuantos|cuantas|ultimo|ultima|primera|vez|fue|el|los|las|del|ha|tomado|tenido|su|sus|que|cual|alguna|he|another|more|now|again|autre|encore|donner|redonner|maintenant|otro|otra|mas|ahora|dar|darle)\b"
)
DEFAULT = {"last": "all", "first": "all", "ever": "all", "usual": "7_days"}
SAID = {
    "today": "today", "yesterday": "yesterday", "last_night": "last night", "7_days": "in the last 7 days",
    "28_days": "in the last 28 days", "all": "in the journal",
}  # fmt: skip
EXAMPLES = "“When was the last Doliprane?”, “How much milk today?” or “How did he sleep this week?”"


# "Bottles and diapers", "pear or kiwi": two questions in one. "Il y a" is not one of them.
JOINED = re.compile(
    r"(?<!\w)(?:and|or|et|ou|plus|versus|vs|nor|ni|as well as|compared|than)(?!\w)|[&/+]"
    r"|(?<![\w'])[ouy](?![\w'])(?! (?:a|avait)\b)|\w\s*,\s*\w[^,]*,"
)
AMOUNTS = ("last", "first", "total", "count")


def joined(text: str) -> bool:
    """More than one thing is asked. Butler answers one at a time and never leaves one out silently."""
    return JOINED.search(rules.fold(text).replace("’", "'")) is not None


def said_wants(folded: str) -> list[str]:
    """The kinds of answer the words ask for. "Combien de lait" is an amount, not also a number of times."""
    found, rest = [], folded
    for want, pattern in WANT:
        if want in AMOUNTS and re.search(pattern, rest):
            found.append(want)
            rest = re.sub(pattern, " ", rest)
    if not found and re.search(dict(WANT)["ever"], folded):
        found.append("ever")
    return found


def is_question(text: str) -> bool:
    folded = rules.fold(text).replace("’", "'").strip()
    return folded.endswith("?") or folded.startswith("¿") or STARTS.search(folded) is not None


def asks_advice(text: str) -> bool:
    return ADVICE.search(rules.fold(text).replace("’", "'")) is not None


def by_rules(text: str) -> dict:
    """The request, only when every word was understood. ``{}`` otherwise: then a model may read it."""
    folded = rules.fold(text).replace("’", "'").replace("¿", " ")
    folded = re.sub(r"\s+", " ", folded.replace("?", " ").replace(",", " ")).strip()
    if joined(text):
        return {}
    if asks_advice(text):
        # "Can I give another Doliprane?" gets the last one. The answer says that Butler does not advise.
        folded = "last " + ADVICE.sub(" ", folded)
    singular = re.sub(r"\b([a-z]{3,})s\b", r"\1", folded)
    types = list(dict.fromkeys([*rules.classify(folded), *rules.classify(singular)]))
    wants = [name for name, pattern in WANT if re.search(pattern, folded)]
    spans = [name for name, pattern in SPANS if re.search(pattern, folded)]
    if len(types) > 1 or not wants or len(spans) > 1:
        return {}
    if not types and asks_advice(text):
        return {}
    if not types:
        # "Has he had pear?": the one thing it names is looked for in every kind of entry.
        rest = folded
        for _, pattern in (*WANT, *SPANS):
            rest = re.sub(pattern, " ", rest)
        name = " ".join(PLAIN.sub(" ", rest).split())
        if wants[0] in ("last", "first", "ever") and re.fullmatch(
            r"[a-z]{3,}(?: [a-z]{3,}){0,2}", name
        ):
            return {
                "want": wants[0],
                "type": "any",
                "name": name,
                **({"period": spans[0]} if spans else {}),
            }
        return {}
    request = {"want": wants[0], "type": types[0]}
    if spans:
        request["period"] = spans[0]
    rest = folded
    for _, pattern in (*WANT, *SPANS):
        rest = re.sub(pattern, " ", rest)
    if request["type"] == "medicine":
        names = [w for w in re.findall(r"[a-z]+", folded) if w in SAME_MEDICINE]
        vitamin = rules.VITAMIN.search(folded)
        if vitamin:
            request["name"] = f"vitamin {vitamin['l'].upper()}"
            rest = rest.replace(vitamin.group(), " ")
        elif len(set(names)) == 1:
            request["name"] = names[0].capitalize()
    elif request["type"] == "symptom":
        # The word itself is what is asked: a cough is not any symptom.
        names = [w for w in rules.SYMPTOM_NAME if rules.has(folded, (w,))]
        if len(names) == 1:
            request["name"] = names[0]
    elif request["type"] in ("hygiene", "mood"):
        table = rules.HYGIENE_KIND if request["type"] == "hygiene" else rules.MOOD_WORDS
        kinds = [
            k
            for k, words in table.items()
            if rules.has(folded, words) or rules.has(singular, words)
        ]
        if len(kinds) != 1:
            return {}
        request["kind"] = kinds[0]
    elif request["type"] == "sleep" and re.search(r"\b(?:naps?|siestes?|siestas?)\b", folded):
        request["kind"] = "nap"
    elif request["type"] == "feeding":
        for kind, words in (
            ("bottle", ("bottle", "bottles", "biberon", "biberons")),
            ("breast", ("breast", "tetee")),
        ):
            if rules.has(folded, words):
                request["kind"] = kind
    elif request["type"] == "diaper":
        for kind, words in (("wet", rules.DIAPER_WET), ("dirty", rules.DIAPER_DIRTY)):
            if rules.has(folded, words):
                request["kind"] = kind
                for word in words:
                    rest = re.sub(rf"\b{re.escape(rules.fold(word))}\b", " ", rest)
    for word in rules.KEYWORDS[request["type"]]:
        rest = re.sub(rf"(?<![a-z]){re.escape(rules.fold(word))}s?(?![a-z])", " ", rest)
    rest = PLAIN.sub(" ", rest)
    return {} if re.search(r"[a-z0-9]{2,}", rest) else request


# A time the fixed periods cannot express. A model may not turn it into one of them.
OTHER_TIME = re.compile(
    r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b|\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)s?\b"
    r"|\b(?:lunes|martes|miercoles|jueves|viernes|sabados?|domingos?)\b"
    r"|\b(?:january|february|march|april|june|july|august|september|october|november|december)\b"
    r"|\b(?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre)\b"
    r"|\b(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b"
    r"|\b(?:morning|afternoon|evening|tonight|matin|apres-midi|soir|manana|tarde|noon|midnight|midi|minuit)\b"
    r"|\b(?:weekend|week-end|fortnight|year|annee|ano|avant-hier|anteayer|before yesterday|birthday)\b"
    r"|\b(?:since|before|after|between|depuis|avant|apres|entre|desde|antes|despues)\b"
    r"|\b(?:\d+|two|three|four|five|six|deux|trois|quatre|cinq|dos|tres|cuatro|cinco)\s*(?:h|hours?|heures?|horas?|days?|jours?|dias?|weeks?|semaines?|semanas?|months?|mois|mes(?:es)?)\b"
    r"|\b\d{1,2}(?::\d{2}|h\d{0,2}|/\d{1,2})\b|\bin may\b"
)


def said_kind(folded: str, entry_type: str) -> str | None:
    """The kind the parent's own words name, when they name exactly one."""
    singular = re.sub(r"\b([a-z]{3,})s\b", r"\1", folded)
    tables = {
        "hygiene": rules.HYGIENE_KIND,
        "mood": rules.MOOD_WORDS,
        "diaper": {"wet": rules.DIAPER_WET, "dirty": rules.DIAPER_DIRTY},
        "feeding": {"bottle": ("bottle", "biberon"), "breast": ("breast", "breastfeed", "tetee")},
        "sleep": {"nap": ("nap", "sieste", "siesta")},
    }
    found = [
        kind
        for kind, words in tables.get(entry_type, {}).items()
        if rules.has(folded, words) or rules.has(singular, words)
    ]
    if entry_type == "medicine" and rules.VITAMIN.search(folded):
        found.append("vitamin")
    return found[0] if len(found) == 1 else None


def said_name(folded: str, entry_type: str) -> str | None:
    if entry_type == "medicine":
        vitamin = rules.VITAMIN.search(folded)
        if vitamin:
            return f"vitamin {vitamin['l'].upper()}"
        names = {w for w in re.findall(r"[a-z]+", folded) if w in SAME_MEDICINE}
        return names.pop().capitalize() if len(names) == 1 else None
    if entry_type == "symptom":
        names = [w for w in rules.SYMPTOM_NAME if rules.has(folded, (w,))]
        return names[0] if len(names) == 1 else None
    return None


def checked(request: dict, text: str) -> dict:
    """A model's request, held to the parent's words. ``{}`` when it asks for something else than they say.

    What the words name stands: the period, the kind of entry, its kind and the medicine. The model only fills in what
    the rules could not read, and the answer always says what it looked for.
    """
    if not request:
        return {}
    folded = re.sub(r"\s+", " ", rules.fold(text).replace("’", "'"))
    singular = re.sub(r"\b([a-z]{3,})s\b", r"\1", folded)
    found = {k: v for k, v in request.items() if k in ("want", "type", "period")}
    types = {*rules.classify(folded), *rules.classify(singular)}
    if joined(text) or len(types) > 1 or (types and found["type"] not in types):
        return {}
    spans = [name for name, pattern in SPANS if re.search(pattern, folded)]
    rest = folded
    for _, pattern in SPANS:
        rest = re.sub(pattern, " ", rest)
    if len(spans) > 1 or OTHER_TIME.search(re.sub(r"\bsince when\b|\bdepuis quand\b", " ", rest)):
        return {}
    if spans:
        found["period"] = spans[0]
    wants = said_wants(folded)
    if len(wants) > 1:
        return {}
    if wants:
        allowed = {wants[0]}
        if wants[0] == "ever":  # "Did he sleep well?" starts like "did he ever"
            allowed |= {"list"} | ({"usual", "total"} if found["type"] == "sleep" else set())
        if found["want"] not in allowed:
            return {}
    kind = said_kind(folded, found["type"])
    if kind and found["type"] != "medicine":
        found["kind"] = kind
    if found["type"] == "medicine":
        named = {SAME_MEDICINE[w] for w in re.findall(r"[a-z]+", folded) if w in SAME_MEDICINE}
        if len(named) + len(rules.VITAMIN.findall(folded)) > 1:
            return {}
    name, told = request.get("name"), said_name(folded, found["type"])
    if name is not None:
        if not all(
            re.search(rf"(?<![a-z]){re.escape(w)}", folded) for w in rules.fold(name).split()
        ):
            return {}
        found["name"] = name
    if told and not (name is not None and medicine_identity(name) == medicine_identity(told)):
        if name is not None and found["type"] == "medicine":
            return {}  # two medicines, or a name the rules read in another way
        found["name"] = told
    if found["want"] == "usual" and found["type"] != "sleep":
        found["want"] = "list"
    return found


def period_of(request: dict, now: datetime, zone: ZoneInfo) -> Period:
    chosen = request.get("period") or DEFAULT.get(request["want"], "today")
    today = now.astimezone(zone).date()

    def at(days_back: int, hour: int = 0) -> datetime:
        return datetime.combine(today - timedelta(days=days_back), time(hour), tzinfo=zone)

    if chosen == "all":
        return Period(SAID[chosen], None, now)
    if chosen == "yesterday":
        return Period(SAID[chosen], at(1), at(0) - timedelta(microseconds=1))
    if chosen == "last_night":
        # From the evening before until noon: a night ends in the morning it belongs to.
        return Period(SAID[chosen], at(1, 18), min(now, at(0, 12)))
    back = {"today": 0, "7_days": 6, "28_days": 27}[chosen]
    return Period(SAID[chosen], at(back), now)
