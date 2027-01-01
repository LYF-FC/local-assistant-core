"""Spec 121: a deterministic local proposer for typed capture. No model, network or storage.

Its output is an untrusted proposal: the confirmation endpoint validates everything again and only a
parent's explicit Save creates events. The proposer never invents a value. It extracts only what the
text states, leaves everything else unknown, and turns any doubt (no recognised event, two possible
event types, an explicit time that would lie in the future) into an inline question with concrete
options. Keyword coverage for English, French and Spanish is deliberately small (open question Q2).
"""

import re
import unicodedata
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.care_types import (
    ENTRY_TYPES,
    FUTURE_TOLERANCE_MINUTES,
    SAME_MEDICINE,
    OccurrenceInput,
    canonical_values,
    medicine_identity,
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
        "acetaminophen",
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
        # Common brand names (C7): a brand alone is enough to recognise a medicine.
        "doliprane",
        "efferalgan",
        "dafalgan",
        "calpol",
        "nurofen",
        "advil",
        "tylenol",
        "motrin",
        "panadol",
        "dalsy",
        "apiretal",
        "junifen",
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
        "drank",
        "drinks",
        "bu",
        "boit",
        "bebio",
        "bebido",
        "biberón",
    ),
    "sleep": (
        "dodo",
        "awake",
        "up for the day",
        "wake up",
        "reveil",
        "rendormi",
        "rendort",
        "despierto",
        "despierta",
        "volvio a dormir",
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

DIAPER_DRY = ("dry", "seche", "sec", "seca", "seco")
DIAPER_WET = ("pee", "peed", "wet", "pipi", "mouille", "mouillee", "mojado", "mojada", "orina")
DIAPER_DIRTY = (
    "poop",
    "pooped",
    "poo",
    "caca",
    "selle",
    "selles",
    "dirty",
    "sale",
    "sucio",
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
SLEEP_ENDED = (
    "woke",
    "wake",
    "reveille",
    "desperto",
    "se reveille",
    "wake up",
    "reveil",
    "awake",
    "up for the day",
    "despierto",
    "despierta",
)
# Night sleep (spec 141), on folded text. Only these words mark a night: the hour never does.
ASLEEP_AGAIN = re.compile(
    r"\b(?:rendormi|rendort|asleep again|back to sleep|back asleep|slept again"
    r"|volvio a dormir(?:se)?|se durmio de nuevo)\b"
)
AWAKE = re.compile(r"\b(?:woke|awake|reveille|reveil|desperto|despierto|despierta)e?s?\b")
NIGHT_MARK = re.compile(
    r"\b(?:for the night|for the day|for good|pour la nuit|pour la journee|pour de bon"
    r"|para la noche|del todo|definitif|definitive|definitivement|definitivo|definitivamente"
    r"|final|overnight|(?:whole|full) night|nuit complete|noche completa)\b"
)
# "Nuit de 20h30 a 7h": the word night as the name of a sleep, right before its time.
NIGHT_RANGE = re.compile(
    r"\b(?<!cette )(?<!last )(?:nuit|noche|night)\b\s*:?\s*(?:de|from|desde)?\s*(?=\d)"
)
WHOLE_NIGHT = re.compile(r"\b(?:nuit complete|(?:whole|full) night|noche completa)\b")
LAST_NIGHT = re.compile(
    r"\b(?:last night|(?:la )?nuit derniere|cette nuit|anoche|(?:la )?noche pasada)\b"
)
AWAKE_FOR = re.compile(r"\b(?:awake|despiert[oa]|reveille) (?:for |pendant |durante )?\d+\s?min")
NAP = re.compile(r"\b(?:nap|naps|napped|sieste|siesta)\b")
# Put to bed is not asleep: it never starts a night by itself.
PUT_DOWN = re.compile(r"\b(?:put down|put to bed|au lit|mis au lit|acostado|acostada)\b")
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
# Which meal it was (spec 134 slice B), on folded text. "Petit dejeuner" comes first: it is not a lunch.
MEALS = {
    "breakfast": r"petit[- ]dejeuner|breakfast|desayuno",
    "lunch": r"dejeuner|lunch|almuerzo",
    "snack": r"gouter|snack|merienda",
    "dinner": r"dinner|diner|cena",
}
MEAL = re.compile(
    r"(?:\b(?:for|at|during|au|pour|comme|para|en|de|as|a)\s+)?(?:\b(?:the|a|le|el|la)\s+)?\b(?:"
    + "|".join(f"(?P<{name}>{words})" for name, words in MEALS.items())
    + r")\b"
)
AFTER_MEAL = re.compile(r"^\s*[:\u2013\u2014-]\s*(?P<foods>.+)$")
MEAL_LIST = re.compile(rf"\b(?:{'|'.join(MEALS.values())})\s*[:\u2013\u2014-]\s*\S")
# Words that say nothing more about a meal. Any other word beside a meal is shown, never dropped in silence.
MEAL_FILLER = re.compile(
    r"\b(?:"
    r"the|and|for|with|has|had|his|her|him|she|was|got|some|good|nice|fine|big|small|little"
    r"|all|finished|done|today|les|des|une|son|ses|elle|ils|pour|avec|bien|bon|bonne|petit"
    r"|petite|tout|toute|fini|aujourd|hui|los|las|del|una|con|sus|para|buen|buena|todo|toda"
    r"|hoy|meal|repas|comida|time"
    r")\b"
)
# Spoken words written out (spec 137), turned into forms the rules below already read. Only the reading uses
# them: the parent's own words are shown, and saved in a note, as they were.
MILLILITRES = re.compile(r"(?<=\d)\s*(?:millilit(?:re|er)s?|mililitros?)\b", re.IGNORECASE)
# "Midi et demi", "midi moins le quart" and "le repas de midi" are not twelve o'clock: they stay as written.
NOON = re.compile(
    r"(?<!apr[eè]s[- ])(?<!\bde )(?<!\bdu )(?:\b(?P<at>al|ce)\s+)?\b(?:noon|midday|midi|mediod[ií]a)\b"
    r"(?!\s+(?:et|moins|y|menos|and|\d|trente|quinze))",
    re.IGNORECASE,
)
# "12h05 : dodo", the way the parents write their notes: the line starts with its time.
LEADING_TIME = re.compile(r"^\s*(?=(?:[01]?\d|2[0-3])\s?h\s?(?:[0-5]\d)?\s*:\s)", re.IGNORECASE)
_CLOCK = (
    r"(?:(?P<{0}h12>\d{{1,2}})(?:[:.h](?P<{0}m12>[0-5]\d))?\s*(?P<{0}ap>[ap])\.?m(?![a-z])\.?"
    r"|(?P<{0}h24>[01]?\d|2[0-3])(?:\s*(?:h|heures?)(?![a-z])\s*(?P<{0}mh>[0-5]\d)?|:(?P<{0}mc>[0-5]\d))(?!\d))"
)
# "de 13h a 14h20", "from 1 PM to 2:20 PM", "13:00 - 14:20", on folded text. Both ends carry their own hour mark.
RANGE = re.compile(
    r"(?:\b(?:from|de|desde|at|a)\s+)?(?:\blas?\s+)?(?<![\w:.,/])"
    + _CLOCK.format("a")
    + r"\s*(?:[-–—]|\b(?:to|until|till|a|hasta|jusqu['’ ]?a)\b)\s*(?:las?\s+)?"
    + _CLOCK.format("b")
)
WRITTEN_TEXT = {"milestone", "observation", "appointment"}
# "Slept until 14h", "nap 13h": a time of day, not fourteen or thirteen hours of sleep.
UNTIL_OR_SINCE = re.compile(
    r"\b(?:at|a|las|vers|around|until|till|to|from|since|before|after|depuis|avant|apres|hasta|desde|jusqu['’ ]?a)\s*$"
)
LONGEST_WRITTEN_HOURS = 12
# "From 1 to 2:20 PM": one half of the day for both, when the first hour is the smaller one.
SHARED_HALF = re.compile(
    r"\bfrom\s+(?P<a>\d{1,2})(?P<am>:[0-5]\d)?\s+(?:to|until)\s+(?P<b>\d{1,2})(?::[0-5]\d)?\s*(?P<h>[ap])\.?m\b",
    re.IGNORECASE,
)
# "Dodo 20h30": an hour that can be no length, without "at".
BARE_HOUR = re.compile(
    r"(?<![\w:.,/-])(?<!- )(?:1[3-9]|2[0-3]|0\d)\s?h\s?(?:[0-5]\d)?(?!\w|\s*-)", re.IGNORECASE
)
ONE_CLOCK = re.compile(r"(?<![\w:.,/])" + _CLOCK.format("a"))
# What ``from_to`` writes for the start and the length of a range.
RANGE_START = re.compile(r"at (?P<h>\d{2}):(?P<m>\d{2}) \d{1,4} min\b")
LONGEST_RANGE = {"sleep": 16 * 60, "feeding": 3 * 60}
CONJUNCTION = re.compile(r"\s+(?:and|et|y|with|avec|con|&)\s+|,", re.IGNORECASE)
SPLITTERS = re.compile(
    r"[;!?\n]+|(?<!\b[ap]\.m)\.(?=\s|$)|\s+(?:then|puis|ensuite|luego|despues|después)\s+",
    re.IGNORECASE,
)
AND_SPLIT = re.compile(r"\s+(?:and|et|y)\s+", re.IGNORECASE)
CLOCK = re.compile(
    r"(?:\b(?:at|à|a las|a la|vers)\s+)?(?<![\w:.])(?P<h2>\d{1,2})(?:[:.](?P<m2>\d{2}))?\s*"
    r"(?P<ampm>[ap]\.?m(?![a-z])\.?)"
    r"|(?<![\w:])(?P<h1>[01]?\d|2[0-3]):(?P<m1>[0-5]\d)(?!\d)"
    r"|\b(?:at|à|a las|a la|vers)\s+(?P<h3>[01]?\d|2[0-3])\s*[:h]\s*(?P<m3>[0-5]\d)?(?!\d)",
    re.IGNORECASE,
)
_PART_WORD = (
    r"(?P<part>morning|afternoon|evening|night|matin|apres-midi|soir|nuit|tarde|noche|madrugada"
    r"|(?<=la )manana)(?![a-z])"
)
_PART_PREFIX = r"(?:(?:in the|of the|at|in|this|du|de la|de l['’]|del|por la|en la|de|la)\s*)?"
# "at 7 in the evening": an hour with no minutes is read only when a day-part follows it directly.
HOUR_BEFORE_PART = re.compile(
    rf"(?<![\w:.])(?:at|a las?|a|vers)\s+(?P<h>\d{{1,2}})(?=\s+{_PART_PREFIX}\b{_PART_WORD})"
)
# Day-parts beside a clock time (folded text). "last night" and "la nuit derniere" are the night
# before, which a clock on today's date would get wrong, so they are never applied (C1).
DAY_PART = re.compile(
    rf"(?P<last>\blast\s+)?{_PART_PREFIX}\b{_PART_WORD}(?P<after>\s+(?:derniere|pasada)\b)?"
)
PART_KIND = {
    **dict.fromkeys(("morning", "matin", "manana", "madrugada"), "am"),
    **dict.fromkeys(("afternoon", "evening", "apres-midi", "soir", "tarde"), "pm"),
    **dict.fromkeys(("night", "nuit", "noche"), "night"),
}
# Everything below that reads a time works on folded (lower-case, accent-free) text of equal length.
DAY_WORDS = re.compile(
    r"\b(?P<two>avant[- ]hier|day before yesterday|anteayer|antier)\b"
    r"|\b(?P<one>yesterday|hier|ayer)\b|\b(?P<zero>today|aujourd'hui|hoy)\b"
)
_HM = (
    r"(?<![\w.,:/])(?P<h>\d{1,2})\s*(?:hours?|hrs?|heures?|horas?|h)(?![a-z])"
    r"(?:\s*(?:and|et|y)?\s*(?:(?P<m>[0-5]?\d)\s*(?:minutes?|mins?|minutos?|mn)(?![a-z])"
    r"|(?<=h)(?P<m3>[0-5]\d)(?![\d.,:/])))?"
)
_MIN = r"(?<![\w.,:/])(?P<m>\d{1,4})\s*(?:minutes?|mins?|minutos?|mn)(?![a-z])"
_DAYS = r"(?<![\w.,:/])(?P<d>\d{1,3})\s*(?:days?|jours?|dias?)(?![a-z])"
SLEEP_DURATION = [re.compile(_HM), re.compile(_MIN)]
AGO = [
    *(re.compile(rf"\b(?:il y a|hace)\s+{p}") for p in (_HM, _MIN, _DAYS)),
    *(re.compile(rf"{p}\s+ago\b") for p in (_HM, _MIN, _DAYS)),
]
DATE_ISO = re.compile(r"(?<![\w/.:-])(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})(?![\w/:]|[.-]\d)")
DATE_NUM = re.compile(
    r"(?<![\w/.:-])(?P<d>\d{1,2})/(?P<mo>\d{1,2})(?:/(?P<y>\d{4}|\d{2}))?(?![\w/:]|[.-]\d)"
)
_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre"
    "|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|noviembre|diciembre"
)
WEEKDAYS = {
    **{
        n: i
        for i, n in enumerate(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        )
    },
    **{
        n: i
        for i, n in enumerate(
            ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
        )
    },
    **{
        n: i
        for i, n in enumerate(
            ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
        )
    },
}
_WD = "|".join(WEEKDAYS)
# A time-like word or number that no rule above understood. It is never ignored (C1).
TIME_HINT = re.compile(
    r"(?<![\w.,:/])\d{1,2}\s*(?:hours?|hrs?|heures?|horas?|h)(?![a-z])(?:\s*\d{2}(?![\d:]))?"
    r"|(?<![\w.,:/])\d{1,2}(?:[:.]\d{2})?\s*[ap]\.?m(?![a-z])\.?"
    r"|(?<![\w.,:/])\d{1,2}:\d{2}"
    r"|(?<![\w.,:/])\d{1,2}/\d{1,2}(?:/\d{2,4})?"
    r"|\b(?:at|a las?|vers|a)\s+\d{1,2}(?![\d.,/])"
    rf"|\b(?:\d{{1,2}}(?:st|nd|rd|th|er)?\s+(?:de\s+)?)?(?:{_MONTHS})\b"
    r"|\b(?:\d{1,3}\s*)?(?:days?|jours?|dias?|weeks?|semaines?|semanas?|months?|mois|mes|meses)\b"
    r"|\b(?:ago|il y a|hace|tonight|tomorrow|demain|noon|midnight|midi|minuit|mediodia"
    r"|medianoche|anoche|morning|afternoon|evening|night|matin|soir|nuit|apres-midi|manana"
    r"|tarde|noche|yesterday|hier|ayer|today|hoy)\b"
    rf"|\b(?:{_WD})\b"
    r"|\b(?:hours?|heures?|horas?|half|demie?|media)\b"
)
# A sleep that names a length nothing could read: the length is asked, not the time.
DURATION_UNIT = re.compile(
    r"\b(?:hours?|hrs?|heures?|horas?|minutes?|mins?|minutos?|mn|half|demie?|media|quarters?"
    r"|quarts?|cuartos?)\b|\d\s*h\b"
)
DURATION_HINT = re.compile(
    r"\b(?:hours?|heures?|horas?|half|demie?|media)\b|\dh\b|\d\s*(?:hours?|hrs?|h)\b"
)
LEFTOVER_NUMBER = re.compile(r"\d+(?:[.,:/]\d+)*")
UNITLESS_TEMPERATURE = re.compile(
    r"(?<![\w.,:/])(?P<n>\d{2,3}(?:[.,]\d{1,2})?)\s*(?:°|(?:degrees?|degres?|grados?)(?![a-z]))?(?![\w:/]|\s*[a-z]|[.,]\d)"
)
NEGATION = re.compile(
    r"\b(?:no|non|not|never|none|nothing|without|nunca|nada|ningun[oa]?|ni|sin|sans|jamais"
    r"|aucun[e]?|ne)\b|\bn['’]|\b\w+n['’]t\b|(?<!premier )(?<!premiers )(?<!premiere )\bpas\b"
)
# A planned, due or intended event has not happened (spec 129): it is never recorded as done. A line that starts with an
# instruction ("give ...", "donner ...") is one too.
PLANNED = re.compile(
    r"\b(?:should|ought|must|supposed to|meant to|needs? (?:to|an?|his|her|some|more)|needed to"
    r"|ha(?:s|ve|d) to|will|(?:going|gonna)(?! to (?:sleep|bed)\b)|about to|remember to|to give"
    r"|(?:could|can|may) (?:have|take|get)|planned|scheduled|due|next (?:dose|bottle|feed|meal)"
    r"|(?:if|as|when) needed|if necessary"
    r"|doi(?:s|t|vent)|dev(?:ons|ez|ait|aient|ra|rai|rait|rais|rions|raient)|(?:aurait|aurais) du"
    r"|il (?:faut|faudra|faudrait|fallait)|(?:penser?|pensez|pense) a|prevu(?:e|s|es)?|prevoir"
    r"|a (?:donner|prendre|refaire|changer)|(?:va|vais|allons|vont) (?:prendre|donner|manger|boire|avoir)"
    r"|(?:prendra|donnera|prendrai|donnerai)|prochaine? (?:dose|prise|repas|biberon)"
    r"|(?:au|si) besoin|(?:peut|pourra|pourrait) (?:prendre|avoir)"
    r"|deb(?:e|o|en|emos|ia|iamos|eria|eriamos)|hay que|hab(?:ia|ra|ria) que"
    r"|t(?:iene|engo|enemos|enia) que|(?:voy|va|vamos|van|iba|ibamos) a \w+(?:r|rle|rlo|rla)"
    r"|recordar|recuerda|acordarse|(?:le )?toca(?:ba)?|proxim[ao] (?:dosis|toma|biberon)"
    r"|previst[oa]|pendiente|si (?:hace falta|es necesario))\b"
    r"|\b\w+['’]ll\b"
    r"|^\s*(?:please\s+)?(?:give|donner|donnez|dar|darle|dale|prendre|tomar|administer|administrer)\b"
)
# A dose or feed the parent is not sure of (spec 129). "Almost" is read for a medicine only: "slept almost an hour" and
# "almost finished the bottle" did happen.
UNSURE = re.compile(
    r"\b(?:maybe|perhaps|possibly|probably|i think|not sure|unsure|peut[- ]etre|probablement|je crois"
    r"|je pense|quizas?|tal vez|a lo mejor|puede que|creo que|probablemente)\b"
)
ALMOST = re.compile(r"\b(?:almost|nearly|presque|faillit?|failli|casi)\b")
# A refused, missed or forgotten dose or feed did not happen as written: it is never "given".
NOT_DONE = re.compile(
    r"\b(?:refus\w*|declin\w*|reject\w*|rejet\w*|forg[eo]t\w*|miss(?:ed|es|ing)?|skip\w*|omit\w*"
    r"|oubli\w*|manqu\w*|saut(?:e|ee|er|es)|rechaz\w*|rehus\w*|olvid\w*|se nego|nego a"
    r"|salt(?:o|aron|ar))\b"
)
# Spat out or thrown up: counts only next to a medicine or feed (vomiting alone is a symptom).
GIVEN_BACK = re.compile(
    r"\b(?:spat|spit\w*|threw up|throw(?:s|ing)? up|vomit\w*|vomi|cracher?|crache\w*|recrach\w*"
    r"|rendu|escup\w*|devolv\w*|devolvi\w*|regurgit\w*)\b"
)
NO_TIME = {"precision": "unknown"}
WEEKDAY = re.compile(rf"\b(?P<day>{_WD})\b")
# "next Monday", "this Monday", "lundi prochain", "el proximo lunes": not a past day, not resolved.
WEEKDAY_NOT_PAST = re.compile(
    rf"\b(?:next|this|ce|cet|este|proximo|prochain)\s+(?:{_WD})\b"
    rf"|\b(?:{_WD})\s+(?:next|prochain|proximo)\b"
)
NUMBER_WORDS = {
    **dict.fromkeys(("a", "an", "one", "un", "une", "una", "uno"), 1),
    **dict.fromkeys(("two", "deux", "dos"), 2),
    **dict.fromkeys(("three", "trois", "tres"), 3),
    **dict.fromkeys(("four", "quatre", "cuatro"), 4),
    **dict.fromkeys(("five", "cinq", "cinco"), 5),
    **dict.fromkeys(("six", "seis"), 6),
    **dict.fromkeys(("seven", "sept", "siete"), 7),
    **dict.fromkeys(("eight", "huit", "ocho"), 8),
    **dict.fromkeys(("nine", "neuf", "nueve"), 9),
    **dict.fromkeys(("ten", "dix", "diez"), 10),
}
_NW = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
_HOUR = r"(?:hours?|heures?|horas?)"
# "an hour and a half", "2 heures et demie", "hora y media", "une heure et quart": folded text.
# "an hour and three quarters", "une heure et trois quarts", "una hora y tres cuartos" are exact too.
WORD_HOURS_PART = re.compile(
    rf"(?<![\w.,:/])(?:(?P<n>\d{{1,2}}|{_NW})\s+)?{_HOUR}(?![a-z])\s+(?:and|et|y)\s+"
    r"(?:(?P<half>a half|half|demie?|media)|(?P<three>three quarters|trois quarts|tres cuartos)"
    r"|(?P<quarter>a quarter|quart|cuarto))(?![a-z])"
)
HALF_HOUR = re.compile(r"(?<![\w.,:/])(?:half an hour|half hour|demi[- ]heure|media hora)(?![a-z])")
# "a quarter of an hour", "three quarters of an hour", "un quart d'heure", "tres cuartos de hora".
QUARTER_HOUR = re.compile(
    r"(?<![\w.,:/])(?:(?P<three>three quarters|trois quarts|tres cuartos)"
    r"|(?:(?:a|one|un|une|una)\s+)?(?:quarter|quart|cuarto))"
    r"\s+(?:of\s+an?\s+hour|d.?\s?heure|de\s+hora)(?![a-z])"
)
# "1h moins le quart", "deux heures moins le quart", "una hora menos cuarto": the hours less 15 minutes.
LESS_QUARTER = re.compile(
    rf"(?<![\w.,:/])(?P<n>\d{{1,2}}|{_NW})\s*(?:h|{_HOUR})(?![a-z])\s+(?:moins|menos)\s+"
    r"(?:le\s+|un\s+)?(?:quart|cuarto)(?![a-z])"
)
WORD_HOURS = re.compile(rf"(?<![\w.,:/])(?P<n>{_NW})\s+{_HOUR}(?![a-z])")
# A quantity word beside a duration means the duration is not what it looks like (D1): the text is
# never read as a round number, it is asked. "of" and "and" count: "an hour of", "an hour and ten".
_TENS = (
    "eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty"
    "|forty|fifty|sixty|onze|douze|treize|quatorze|quinze|seize|vingt|trente|quarante|cinquante"
    "|soixante|once|doce|trece|catorce|dieciseis|veinte|treinta|cuarenta|cincuenta|sesenta"
)
QUANTITY_BEFORE = re.compile(
    r"(?<![a-z])(?:of|and|et|y|or|ou|o|to|almost|nearly|about|around|under|over|casi|environ"
    r"|presque|less(?:\s+than)?|more(?:\s+than)?|menos(?:\s+de)?|mas(?:\s+de)?"
    r"|moins(?:\s+de|\s+d.?)?|plus(?:\s+de|\s+d.?)?|a\s+(?:bit|little))\s*$|[\d-]\s*$"
)
QUANTITY_AFTER = re.compile(
    r"^\s*(?:of|and|et|y|or|ou|o|to|less|more|plus|minus|moins|menos|mas|quarters?|quarts?"
    rf"|cuartos?|half|demie?|media|{_TENS}|two|three|four|five|six|seven|eight|nine|ten|deux|trois"
    r"|quatre|cinq|sept|huit|neuf|dix|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)(?![a-z])"
    r"|^\s*[\d-]"
)
ML = re.compile(r"(?<![\w.])(?P<n>\d{1,5}(?:[.,]\d{1,2})?)\s*ml\b", re.IGNORECASE)
MEDICINE_AMOUNT = re.compile(
    r"(?<![\w.])(?P<n>\d{1,5}(?:[.,]\d{1,2})?)\s*(?P<u>ml|mg|g|drops?|gouttes?|gotas?)\b",
    re.IGNORECASE,
)
MINUTES = re.compile(r"(?<![\w.])(?P<n>\d{1,4})\s*(?:min|mins|minutes?|mn)\b", re.IGNORECASE)
TEMPERATURE = re.compile(
    r"(?<![\w.])(?P<n>\d{2}(?:[.,]\d)?)\s*(?:°\s*(?P<u1>[cf])?|(?P<u2>[cf])\b|degrees?\s*(?P<u3>[cf])?|degr[eé]s?\s*(?P<u4>[cf])?)",
    re.IGNORECASE,
)
WEIGHT_KG = re.compile(r"(?<![\w.])(?P<n>\d{1,2}(?:[.,]\d{1,3})?)\s*kg\b", re.IGNORECASE)
LENGTH_CM = re.compile(r"(?<![\w.])(?P<n>\d{2,3}(?:[.,]\d)?)\s*cm\b", re.IGNORECASE)
# Medicine names that are kept, folded spelling to the spelling saved. The general words ("syrup", "drops") name nothing.
MEDICINE_NAMES = {
    **dict.fromkeys(("ibuprofen", "ibuprofene", "ibuprofeno"), "Ibuprofen"),
    **{word: word.capitalize() for word in SAME_MEDICINE if not word.startswith("ibuprofen")},
}
MEDICINE_WORD = re.compile(rf"(?<![a-z])(?:{'|'.join(MEDICINE_NAMES)})(?![a-z])")
# Above these an amount is shown again and confirmed, because a slipped decimal point or a missing one looks just like
# this. They catch typing mistakes only. They are not dose limits: an amount below them is not said to be right.
CHECK_ABOVE = {"ml": 20, "mg": 1000, "g": 1, "drops": 40}
CHECK_BOTTLE_ABOVE_ML = 350
CHECK_TEMPERATURE_OUTSIDE = {"C": (34, 42), "F": (93, 108)}
VITAMIN = re.compile(r"\b(?:vitamin|vitamine|vitamina)\s+(?P<l>[a-eA-E]\d?)\b", re.IGNORECASE)


def fold(text: str) -> str:
    # "Couche" is a nappy and "couché" is put to bed: only the accent tells them apart.
    lowered = re.sub(r"\bcouché(?=e?s?\b)", "couch#", text.lower())
    stripped = unicodedata.normalize("NFKD", lowered)
    return "".join(c for c in stripped if not unicodedata.combining(c))


def has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(fold(w))}(?![a-z])", text) for w in words)


def classify(folded: str) -> list[str]:
    folded = re.sub(r"\bau reveil\b", " ", folded)  # "biberon au reveil" is a bottle
    found = [name for name, words in KEYWORDS.items() if has(folded, words)]
    night = NIGHT_RANGE.search(folded) or WHOLE_NIGHT.search(folded)
    return found or (["sleep"] if night else [])


def number(raw: str) -> str:
    return raw.replace(",", ".")


def only_details(piece: str) -> bool:
    """True for a piece that holds nothing but amounts and times: it belongs to what was said before it."""
    if classify(fold(piece)):
        return False
    for pattern in (CLOCK, MEDICINE_AMOUNT, ML, MINUTES, TEMPERATURE):
        piece = pattern.sub(" ", piece)
    return re.search(r"[^\W\d_]", DAY_WORDS.sub(" ", fold(piece))) is None


def spoken(text: str) -> str:
    """ "120 millilitres a midi" as "120 ml a 12:00" (spec 137)."""
    text = LEADING_TIME.sub("at ", MILLILITRES.sub(" ml", text))
    return NOON.sub(lambda m: "at 12:00" if m["at"] else "12:00", text)


def clock_minutes(match: re.Match, end: str) -> int | None:
    if match[f"{end}ap"]:
        hour = int(match[f"{end}h12"])
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if match[f"{end}ap"] == "p" else 0)
        return hour * 60 + int(match[f"{end}m12"] or 0)
    return int(match[f"{end}h24"]) * 60 + int(match[f"{end}mh"] or match[f"{end}mc"] or 0)


def time_of_day(word: str, text: str) -> bool:
    """ "13h", or "7h" in "until 7h" and "from 2h to 4h": the time is asked, not the length."""
    folded, word = fold(text), fold(word)
    hour = re.match(r"\d+", word)
    if hour is None:
        return False
    return (
        int(hour[0]) > LONGEST_WRITTEN_HOURS
        or word.startswith("0")
        or (
            re.fullmatch(r"\d+\s*h\s*\d*", word) is not None
            and UNTIL_OR_SINCE.search(folded[: folded.find(word)]) is not None
        )
        or RANGE.search(folded) is not None
    )


def length_or_start(work: str) -> str | None:
    """ "Sieste de 1h a 2h20" is an hour at 2:20 or a nap from 1:00: the parent says which."""
    found = list(RANGE.finditer(fold(work)))
    if len(found) != 1 or not may_be_length(found[0]):
        return None
    start, end = clock_minutes(found[0], "a"), clock_minutes(found[0], "b")
    if (end - start) % (24 * 60) > 5 * 60:
        return None  # "sieste de 1h30 a 14h": nobody naps from 1:30 to 14:00
    length = shown(f"{start // 60}h{start % 60:02d}")
    return (
        f"{length} is read as the length. Is that right? If not, correct the time and the length."
    )


def may_be_length(match: re.Match) -> bool:
    """ "1h30" to "4h" can be a length; "1:30", "13h" and "1 PM" cannot."""
    return match["ah24"] is not None and match["amc"] is None and 1 <= int(match["ah24"]) <= 4


def sleep_words(
    work: str, now: datetime, zone: ZoneInfo
) -> tuple[str, int | None, str | None, str | None]:
    """Read what kind of sleep the words name: ``(text, length, part, phase)``.

    ``part`` is "night", "nap", "waking" or None when the words do not say it. "Last night" becomes the day before for
    an evening time and today for a morning one. The text keeps only what the later rules still have to read.
    """

    def half(m: re.Match) -> str:
        if not int(m["a"]) < int(m["b"]) < 12:
            return m[0]
        end = m.end("am") if m["am"] else m.end("a")
        return f"{m[0][: end - m.start()]} {m['h']}m{m[0][end - m.start() :]}"

    def without(text: str, *patterns: re.Pattern) -> str:
        for pattern in patterns:
            for m in pattern.finditer(fold(text)):
                text = text[: m.start()] + " " * (m.end() - m.start()) + text[m.end() :]
        return text

    work = SHARED_HALF.sub(half, work)
    folded = fold(work)
    if len(folded) != len(work):
        return work, None, None, None
    named, night = NAP.search(folded), NIGHT_MARK.search(folded) or NIGHT_RANGE.search(folded)
    last, again = LAST_NIGHT.search(folded), ASLEEP_AGAIN.search(folded)
    woke = AWAKE.search(folded) is not None
    ended = has(folded, SLEEP_ENDED)
    part = "nap" if named and not night else "night" if night and not named else None
    work = without(work, NIGHT_MARK, NIGHT_RANGE)
    folded = fold(work)
    bare = list(BARE_HOUR.finditer(folded))
    if (
        len(bare) == 1
        and not CLOCK.search(work)
        and not RANGE.search(folded)
        and not UNTIL_OR_SINCE.search(folded[: bare[0].start()])
    ):
        work = f"{work[: bare[0].start()]}at {work[bare[0].start() :]}"
        folded = fold(work)
    length = None
    if again:
        part = "waking"
        times = list(ONE_CLOCK.finditer(folded))
        if woke and len(times) == 2 and times[0].end() <= again.start() <= times[1].start():
            start, end = clock_minutes(times[0], "a"), clock_minutes(times[1], "a")
            same = bool(times[0]["aap"]) == bool(times[1]["aap"])
            if same and start is not None and end is not None and 1 <= (end - start) % 1440 <= 720:
                length = (end - start) % 1440
                rest = folded[: times[0].start()] + folded[times[1].end() :]
                days = " ".join(m[0] for m in DAY_WORDS.finditer(rest))
                work = f"awake at {start // 60:02d}:{start % 60:02d} {length} min {days}"
                work += " last night" if last else ""
    if length is None:
        if woke and not night and not named and RANGE.search(folded):
            part = "waking"
        work, length = from_to(work, "sleep", length_words=part not in {"night", "waking"})
        if length is None and woke and part is None and AWAKE_FOR.search(folded):
            part = "waking"
    clock = CLOCK.search(work)
    hour = read_hour(clock) if last and clock is not None else None
    # "Cette nuit", said in the evening, can be the night that begins: then the day is asked.
    begins = last is not None and "cette nuit" in last[0] and now.astimezone(zone).hour >= 18
    if hour is not None and not begins:
        work = without(work, LAST_NIGHT) + (" yesterday" if hour >= 12 else " today")
        if part is None:
            part = "waking" if ended else "night"
    if PUT_DOWN.search(folded):
        part = None
    phase = None
    if part == "night":
        phase = "slept" if length else "ended" if ended else "started"
    return work, length, part, phase


def read_hour(match: re.Match) -> int | None:
    if match["ampm"]:
        hour = int(match["h2"])
        return hour % 12 + (12 if match["ampm"][0].lower() == "p" else 0) if hour <= 12 else None
    return int(match["h1"] or match["h3"])


def from_to(work: str, entry_type: str, *, length_words: bool = True) -> tuple[str, int | None]:
    """A sleep or feeding "de 13h a 14h20" as its start and its length: "at 13:00 80 min", and the 80.

    Anything less plain is left as written, so its times are asked: two ranges, a length written as well, one
    end with am or pm and the other without, or a length no single sleep or feeding has.
    """
    folded = fold(work)
    found = list(RANGE.finditer(folded))
    if entry_type not in LONGEST_RANGE or len(found) != 1 or len(folded) != len(work):
        return work, None
    (match,) = found
    start, end = clock_minutes(match, "a"), clock_minutes(match, "b")
    rest = folded[: match.start()] + " " + folded[match.end() :]
    if (
        start is None
        or end is None
        or (length_words and may_be_length(match))
        or bool(match["aap"]) != bool(match["bap"])
        or DURATION_UNIT.search(rest)
        or CLOCK.search(rest)
    ):
        return work, None
    length = (end - start) % (24 * 60)
    if not 1 <= length <= LONGEST_RANGE[entry_type]:
        return work, None
    written = f" at {start // 60:02d}:{start % 60:02d} {length} min "
    return work[: match.start()] + written + work[match.end() :], length


def readings(day: date, clock: tuple[int, int], zone: ZoneInfo) -> list[datetime]:
    """The instants a local time can mean: one, two in the hour that is repeated in autumn, none in the one skipped."""
    wall = datetime.combine(day, time(*clock))
    found = []
    for fold_ in (0, 1):
        at = wall.replace(tzinfo=zone, fold=fold_).astimezone(UTC)
        if at not in found and at.astimezone(zone).replace(tzinfo=None) == wall:
            found.append(at)
    return found


def elapsed(starts: list[dict], work: str, length: int, zone: ZoneInfo) -> int | None:
    """Real minutes between the two local times of a range, or None when a clock change leaves them open.

    ``length`` is the difference on the clock face. Every start the parent can still choose has to give the same answer.
    """
    written = RANGE_START.search(work)
    found: set[int | None] = set()
    for occurrence in starts:
        if "at" not in occurrence or written is None:
            continue
        at = datetime.fromisoformat(occurrence["at"])
        local = at.astimezone(zone).replace(tzinfo=None)
        end = local + timedelta(minutes=length)
        ends = readings(end.date(), (end.hour, end.minute), zone)
        skipped = (
            local.hour * 60 + local.minute - int(written["h"]) * 60 - int(written["m"])
        ) % 720
        single = not skipped and len(ends) == 1
        found.add(round((ends[0] - at).total_seconds() / 60) if single else None)
    if not found:
        return length
    return found.pop() if len(found) == 1 else None


def ends_later(occurrence: dict, length: int, now: datetime, zone: ZoneInfo) -> dict | None:
    """ "Slept from 20:00 to 7:00", said at 21:00: it cannot have ended, so the day is asked."""
    if "at" not in occurrence:
        return None
    start = datetime.fromisoformat(occurrence["at"])
    if start + timedelta(minutes=length) <= now + timedelta(minutes=FUTURE_TOLERANCE_MINUTES):
        return None
    local = start.astimezone(zone)
    day, clock = local.date() - timedelta(days=1), (local.hour, local.minute)
    text = "The day before at that time"
    # The hour the clocks repeat gives two answers. For the one they skip, the parent sets the time.
    before = [
        (
            text if len(meant) == 1 else f"{text}, the {name} one",
            {"precision": "exact", "at": iso_utc(at)},
        )
        for meant in [readings(day, clock, zone)]
        for name, at in zip(("first", "second"), meant, strict=False)
    ]
    return choose_when(
        "That would end later than now. Which start did you mean?",
        [*before, *NOW_OR_NO_TIME],
    )


def listed_foods(pieces: list[str]) -> list[str]:
    """ "Ate carrots, chicken and pasta" is one meal. The words after a comma are foods only in a list that ends in
    "and", with at most three words each; "ate carrots, went to the park" stays two pieces."""

    def items(piece: str) -> list[str] | None:
        plain = CLOCK.sub(" ", spoken(piece))
        plain = MEAL.sub(" ", fold(plain))
        names = [n for n in CONJUNCTION.split(plain) if n and n.strip()]
        short = all(len(n.split()) <= 3 and not re.search(r"\d", n) for n in names)
        return names if names and short and not classify(plain) else None

    result: list[str] = []
    index = 0
    while index < len(pieces):
        end = index
        if EAT_VERBS.search(pieces[index]) or MEAL_LIST.search(fold(pieces[index])):
            for later in range(index + 1, len(pieces)):
                if items(pieces[later]) is None:
                    break
                if AND_SPLIT.search(pieces[later]):
                    end = later
                    break
        result.append(", ".join(pieces[index : end + 1]))
        index = end + 1
    return result


def same_meal(before: str, piece: str) -> bool:
    """ "Ate carrots and chicken for lunch" is one meal: "chicken for lunch" is a meal only by the word "lunch"."""
    folded = fold(piece)
    return (
        EAT_VERBS.search(before) is not None
        and MEAL.search(fold(before)) is None
        and classify(folded) == ["feeding"]
        and not classify(MEAL.sub(" ", folded))
    )


def fragments(text: str) -> list[str]:
    return [piece for piece, _ in grouped(text)]


def questioned(text: str) -> set[int]:
    """The sentences that end in a question mark: "did she get her paracetamol?" records nothing."""
    ends = enumerate(SPLITTERS.finditer(text))
    return {sentence for sentence, end in ends if "?" in end.group()}


def grouped(text: str) -> list[tuple[str, int]]:
    """The pieces of the text, each with the number of the sentence it came from (see `questioned`)."""
    result: list[tuple[str, int]] = []
    for sentence, part in enumerate(SPLITTERS.split(text)):
        pieces = [p.strip(" ,") for p in re.split(r",\s*(?=\D)", part or "")]
        for piece in listed_foods([p for p in pieces if p]):
            # "Doliprane, 2,5 ml, à 8h" is one event (spec 129).
            if result and result[-1][1] == sentence and only_details(piece):
                result[-1] = (f"{result[-1][0]}, {piece}", sentence)
                continue
            halves = AND_SPLIT.split(piece)
            # Split on a conjunction only when each side is itself a recognised event.
            if len(halves) > 1 and all(len(classify(fold(h))) == 1 for h in halves):
                for half in halves:
                    if result and result[-1][1] == sentence and same_meal(result[-1][0], half):
                        result[-1] = (f"{result[-1][0]}, {half.strip()}", sentence)
                    else:
                        result.append((half.strip(), sentence))
            else:
                result.append((piece, sentence))
    joined: list[tuple[str, int]] = []
    for piece, sentence in result:
        # "Woke at 2h, asleep again at 2h40" is one waking (spec 141).
        if (
            joined
            and joined[-1][1] == sentence
            and ASLEEP_AGAIN.search(fold(piece))
            and AWAKE.search(fold(joined[-1][0]))
        ):
            joined[-1] = (f"{joined[-1][0]}, {piece}", sentence)
        else:
            joined.append((piece, sentence))
    return joined[:20]


def iso_utc(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def occurrence_is_valid(occurrence: dict) -> bool:
    try:
        OccurrenceInput.model_validate(occurrence)
    except ValueError:
        return False
    return True


def choose_when(prompt: str, options: list[tuple[str, dict]]) -> dict:
    return {
        "kind": "choose_occurrence",
        "prompt": prompt,
        "options": [{"label": label, "occurrence": occ} for label, occ in options],
    }


def read_dates(fw: str, today: date) -> tuple[list[tuple[date, bool]], tuple[int, int] | None]:
    """Return ([(day, year_was_written)], span) for a numeric date, or ([], None).

    ``20/12`` is day/month; ``12/20`` can only be month/day; ``03/04`` has two readings.
    """
    if (m := DATE_ISO.search(fw)) is not None:
        try:
            return [(date(int(m["y"]), int(m["mo"]), int(m["d"])), True)], m.span()
        except ValueError:
            return [], None
    if (m := DATE_NUM.search(fw)) is None:
        return [], None
    first, second = int(m["d"]), int(m["mo"])
    written = m["y"]
    year = (2000 + int(written) if len(written) == 2 else int(written)) if written else today.year
    found: list[date] = []
    for day_, month_ in ((first, second), (second, first)):
        try:
            candidate = date(year, month_, day_)
        except ValueError:
            continue
        if candidate not in found:
            found.append(candidate)
    return [(d, written is not None) for d in found], (m.span() if found else None)


def hour_for_part(hour: int, part: str, explicit_ampm: bool) -> int | None:
    """The 24-hour hour once a day-part is applied, or None when the two do not fit (asked)."""
    if explicit_ampm:  # already 0..23 from am/pm: the day-part may only agree
        agrees = {"am": 1 <= hour <= 11, "pm": 12 <= hour <= 23, "night": hour >= 18 or hour <= 5}
        return hour if agrees[part] else None
    if part == "am":
        return hour if hour <= 11 else None
    if part == "pm":
        return hour + 12 if 1 <= hour <= 11 else hour if hour >= 12 else None
    if hour >= 18:
        return hour
    return hour + 12 if 6 <= hour <= 11 else None


NO_WRITTEN_TIME = {"precision": "exact"}
NOW_OR_NO_TIME = [("Now (entry time)", {"precision": "exact"}), ("Time unknown", NO_TIME)]


def read_when(work: str, now: datetime, zone: ZoneInfo, entry_type: str | None):
    """Return (occurrence, question, blanked text, unclear time words).

    Understood time words are blanked (same length) so later steps never read them again as a
    duration or an amount. Anything time-like that no rule understands is reported, never ignored.
    """
    fw = fold(work)
    blank = list(work)
    texts: list[str] = []

    def eat(span: tuple[int, int]) -> None:
        texts.append(work[span[0] : span[1]].strip())
        blank[span[0] : span[1]] = " " * (span[1] - span[0])

    clock, explicit_ampm, spans = None, False, []
    if (match := CLOCK.search(work)) is not None:
        if match["ampm"] is not None:
            hour, minute = int(match["h2"]), int(match["m2"] or 0)
            # 19:30 am, 0:30 pm, 7:75 pm cannot be read: nothing is eaten, so it is shown as unclear.
            if 1 <= hour <= 12 and minute <= 59:
                pm = match["ampm"][0].lower() == "p"
                clock, spans = (hour % 12 + (12 if pm else 0), minute), [match.span()]
                explicit_ampm = True
        elif match["h1"] is not None:
            clock, spans = (int(match["h1"]), int(match["m1"])), [match.span()]
        else:
            clock, spans = (int(match["h3"]), int(match["m3"] or 0)), [match.span()]
    elif (match := HOUR_BEFORE_PART.search(fw)) is not None and int(match["h"]) <= 23:
        clock, spans = (int(match["h"]), 0), [match.span()]
    if clock is not None:
        parts = list(DAY_PART.finditer(fw))
        if parts:
            kinds = {PART_KIND[m["part"]] for m in parts}
            hour24 = None
            if len(kinds) == 1 and not any(m["last"] or m["after"] for m in parts):
                hour24 = hour_for_part(clock[0], kinds.pop(), explicit_ampm)
            if hour24 is None:
                clock, spans = None, []  # asked: the clock and the day-part words stay as unclear
            else:
                clock = (hour24, clock[1])
                spans += [m.span() for m in parts]
    for span in spans:
        eat(span)
    offsets = []
    for match in DAY_WORDS.finditer(fw):
        offsets.append(2 if match["two"] else 1 if match["one"] else 0)
        eat(match.span())
    ago: tuple[str, int] | None = None
    for pattern in AGO:
        if (match := pattern.search(fw)) is not None:
            groups = match.groupdict()
            if groups.get("d"):
                ago = ("days", int(groups["d"]))
            else:
                minutes = int(groups.get("h") or 0) * 60
                ago = ("minutes", minutes + int(groups.get("m") or groups.get("m3") or 0))
            eat(match.span())
            break
    today = now.astimezone(zone).date()
    dates, date_span = read_dates(fw, today)
    if date_span is not None:
        eat(date_span)
    weekdays: list[int] = []
    # An appointment may lie ahead, so a bare weekday is not read for it; "next Monday" is never read.
    if entry_type != "appointment" and WEEKDAY_NOT_PAST.search(fw) is None:
        for match in WEEKDAY.finditer(fw):
            weekdays.append(WEEKDAYS[match["day"]])
            eat(match.span())

    exact = {"precision": "exact"}
    if not (clock or offsets or ago or dates or weekdays):
        return exact, None, "".join(blank), []
    understood = [t for t in texts if t]
    if (
        len(offsets) > 1
        or len(weekdays) > 1
        or (ago and (clock or offsets or dates or weekdays))
        or (offsets and dates)
        or (weekdays and (offsets or dates))
    ):
        return exact, None, "".join(blank), understood

    def on(day: date) -> dict:
        if clock is None:
            return {"precision": "date_only", "on": day.isoformat()}
        return {
            "precision": "exact",
            "at": iso_utc(datetime.combine(day, time(*clock), tzinfo=zone)),
        }

    def choices(day: date, text: str | None = None) -> list[tuple[str, dict]]:
        """The answers one day gives: two in the hour the clocks repeat. A time they skipped says what it became."""
        if clock is None:
            return [(text or day.isoformat(), on(day))]
        meant = readings(day, clock, zone)
        told = f"{clock[0]:02d}:{clock[1]:02d}"
        where = text or day.isoformat()
        if len(meant) == 2:
            return [
                (f"{where}, the {name} {told}", {"precision": "exact", "at": iso_utc(at)})
                for name, at in zip(("first", "second"), meant, strict=True)
            ]
        occurrence = on(day)
        if not meant:
            later = datetime.fromisoformat(occurrence["at"]).astimezone(zone)
            return [(f"{where} at {later:%H:%M}, as {told} did not exist", occurrence)]
        return [(text or occurrence["at"], occurrence)]

    def is_future(occurrence: dict) -> bool:
        if entry_type == "appointment":
            return False
        if occurrence["precision"] == "date_only":
            return date.fromisoformat(occurrence["on"]) > today
        if "at" not in occurrence:  # "today" alone: exact with no instant means now
            return False
        at = datetime.fromisoformat(occurrence["at"])
        return (at - now).total_seconds() > FUTURE_TOLERANCE_MINUTES * 60

    blanked = "".join(blank)
    if ago is not None:
        if ago[0] == "days":
            occurrence = on(today - timedelta(days=ago[1]))
        else:
            occurrence = {"precision": "exact", "at": iso_utc(now - timedelta(minutes=ago[1]))}
    elif weekdays:
        back = (today.weekday() - weekdays[0]) % 7
        days = [today - timedelta(days=back or 7)]
        if back == 0:
            days.insert(0, today)
        options = [c for day in days for c in choices(day) if not is_future(c[1])]
        if not options or not all(occurrence_is_valid(o) for _, o in options):
            return exact, None, blanked, understood
        prompt = (
            "Today is that weekday. Which day did you mean?"
            if back == 0
            else ("That weekday is read as the most recent one. Which day did you mean?")
        )
        return exact, choose_when(prompt, [*options, *NOW_OR_NO_TIME]), blanked, []
    elif dates:
        usable: list[tuple[date, bool]] = []
        for day, written in dates:
            moved = False
            if day > today and entry_type != "appointment" and not written:
                try:
                    day, moved = day.replace(year=day.year - 1), True
                except ValueError:
                    continue
            if occurrence_is_valid(on(day)) and not is_future(on(day)):
                usable.append((day, moved))
        if len(usable) > 1:
            prompt = "That date can be read two ways. Which did you mean?"
            options = [c for day, _ in usable for c in choices(day)]
            return exact, choose_when(prompt, options), blanked, []
        if len(usable) == 1 and usable[0][1]:
            prompt = "That date is later than today. Which did you mean?"
            options = [*choices(usable[0][0]), *NOW_OR_NO_TIME]
            return exact, choose_when(prompt, options), blanked, []
        if not usable:
            if not occurrence_is_valid(on(dates[0][0])):
                return exact, None, blanked, understood
            prompt = "That date is later than today. Which did you mean?"
            return exact, choose_when(prompt, NOW_OR_NO_TIME), blanked, []
        occurrence = on(usable[0][0])
    else:
        back = offsets[0] if offsets else 0
        occurrence = exact if clock is None and not back else on(today - timedelta(days=back))
        if not occurrence_is_valid(occurrence):
            return exact, None, blanked, understood
        if is_future(occurrence):
            if back:
                return exact, None, blanked, understood
            earlier = choices(today - timedelta(days=1), "Yesterday at that time")
            options = [*earlier, ("Now (entry time)", exact)]
            question = choose_when("That time is later than now. Which did you mean?", options)
            return occurrence, question, blanked, []
    if not occurrence_is_valid(occurrence):
        return exact, None, blanked, understood
    if clock is not None and "at" in occurrence:
        day = datetime.fromisoformat(occurrence["at"]).astimezone(zone).date()
        meant = readings(day, clock, zone)
        if len(meant) == 2:
            shown_clock = f"{clock[0]:02d}:{clock[1]:02d}"
            options = [
                (f"The first {shown_clock}", {"precision": "exact", "at": iso_utc(meant[0])}),
                (f"The second {shown_clock}", {"precision": "exact", "at": iso_utc(meant[1])}),
            ]
            prompt = "The clocks went back then, so that time came twice. Which one?"
            return exact, choose_when(prompt, options), blanked, []
        if not meant:
            later = datetime.fromisoformat(occurrence["at"]).astimezone(zone)
            options = [(f"{later:%H:%M}", occurrence), *NOW_OR_NO_TIME]
            prompt = "The clocks went forward then, so that time did not exist. When was it?"
            return exact, choose_when(prompt, options), blanked, []
    return occurrence, None, blanked, []


def quantity_beside(folded: str, span: tuple[int, int]) -> bool:
    """True when a quantity word or number sits directly beside the duration words (D1)."""
    return (
        QUANTITY_BEFORE.search(folded[: span[0]]) is not None
        or QUANTITY_AFTER.search(folded[span[1] :]) is not None
    )


def worded_duration(folded: str) -> tuple[int, tuple[int, int]] | None:
    """Read "an hour and a half", "three quarters of an hour", "half an hour", "two hours".

    A match with a quantity word beside it is not read (None): the caller leaves the words in the
    text so they are shown as not understood, never as a round number.
    """

    def count(raw: str | None) -> int:
        return 1 if raw is None else int(raw) if raw.isdigit() else NUMBER_WORDS[raw]

    found: tuple[int, tuple[int, int]] | None = None
    if (m := LESS_QUARTER.search(folded)) is not None:
        found = count(m["n"]) * 60 - 15, m.span()
    elif (m := QUARTER_HOUR.search(folded)) is not None:
        found = (45 if m["three"] else 15), m.span()
    elif (m := WORD_HOURS_PART.search(folded)) is not None:
        extra = 30 if m["half"] else 45 if m["three"] else 15
        found = count(m["n"]) * 60 + extra, m.span()
    elif (m := HALF_HOUR.search(folded)) is not None:
        found = 30, m.span()
    elif (m := WORD_HOURS.search(folded)) is not None:
        found = NUMBER_WORDS[m["n"]] * 60, m.span()
    if found is None or quantity_beside(folded, found[1]):
        return None
    return found


def values_for(entry_type: str, fragment: str, folded: str, used: dict) -> dict:
    """Extract values. ``used`` maps each value to the (start, end) of the text it came from."""
    values: dict = {}
    if entry_type == "feeding":
        if has(folded, ("breast", "allait", "teta", "pecho", "nursed")):
            values["kind"] = "breast"
        elif has(folded, ("bottle", "biberon")):
            values["kind"] = "bottle"
        if (m := ML.search(fragment)) is not None:
            values["amount_ml"] = number(m["n"])
            used["amount_ml"] = m.span()
        if (m := MINUTES.search(fragment)) is not None:
            values["duration_min"] = int(m["n"])
            used["duration_min"] = m.span()
        written = {m.lastgroup for m in MEAL.finditer(folded)}
        if len(written) == 1:
            values["meal"] = written.pop()
        eaten = fragment
        if len(folded) == len(fragment):  # "carrots for lunch": the food is "carrots"
            for m in reversed(list(MEAL.finditer(folded))):
                eaten = eaten[: m.start()] + " " * (m.end() - m.start()) + eaten[m.end() :]
        # "Lunch: carrots and chicken" names the foods without a verb.
        eaten = EAT_VERBS.search(eaten) or (AFTER_MEAL.search(eaten) if "meal" in values else None)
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
        dry = has(folded, DIAPER_DRY)
        if dry and (wet or dirty):
            pass  # "was wet, now dry": the parent says which one is meant
        elif dry:
            values["kind"] = "dry"
        elif wet and dirty:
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
        if (found := worded_duration(folded)) is not None:
            values["duration_min"], used["duration_min"] = found
        else:
            for pattern in SLEEP_DURATION:
                if (m := pattern.search(folded)) is not None:
                    if quantity_beside(folded, m.span()):
                        break
                    groups = m.groupdict()
                    hours = int(groups.get("h") or 0)
                    # "Dodo 02h30" is half past two; "2h30" is a length.
                    clock = hours > LONGEST_WRITTEN_HOURS or m.group().startswith("0")
                    others = folded[: m.start()] + folded[m.end() :]
                    if clock or (
                        hours
                        and (
                            UNTIL_OR_SINCE.search(folded[: m.start()])
                            or re.search(r"\d\s?h\s?\d", others)
                        )
                    ):
                        break
                    minutes = int(groups.get("m") or groups.get("m3") or 0)
                    values["duration_min"] = hours * 60 + minutes
                    used["duration_min"] = m.span()
                    break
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
            used["name"] = m.span()
        else:
            words = MEDICINE_WORD.findall(folded)
            if len({medicine_identity(word) for word in words}) == 1:
                values["name"] = MEDICINE_NAMES[words[0]]
        if (m := MEDICINE_AMOUNT.search(fragment)) is not None:
            unit = m["u"].lower()
            unit = "drops" if unit.startswith(("drop", "goutte", "gota")) else unit
            values["amount"], values["unit"] = number(m["n"]), unit
            used["amount"] = m.span()
    elif entry_type == "temperature":
        if (m := TEMPERATURE.search(fragment)) is not None:
            unit = next((m[g] for g in ("u1", "u2", "u3", "u4") if m[g]), None)
            if unit:
                values["value"], values["unit"] = number(m["n"]), unit.upper()
                used["value"] = m.span()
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
            used["weight_g"] = m.span()
        if (m := LENGTH_CM.search(fragment)) is not None:
            values["length_cm"] = number(m["n"])
            used["length_cm"] = m.span()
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
        and "meal" not in values
    ):
        result.append({"field": "amount_ml", "kind": "number", "label": "How many ml? (optional)"})
    if entry_type == "feeding" and "foods" in values and "meal" not in values:
        result.append(
            {
                "field": "meal",
                "kind": "choice",
                "label": "Which meal was it? (optional)",
                "options": list(MEALS),
            }
        )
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
        result.append({"field": "name", "kind": "text", "label": "Which medicine was it?"})
    return result


def one_night(proposals: list[dict], sentences: list[int]) -> None:
    """ "Endormi a 20h30, reveil definitif a 7h" is one night: the end the parent named also names the start."""
    for index in range(len(proposals) - 1):
        first, second = proposals[index], proposals[index + 1]
        if (
            sentences[index] == sentences[index + 1]
            and first["type"] == second["type"] == "sleep"
            and first["values"].get("phase") == "started"
            and "part" not in first["values"]
            and second["values"].get("phase") == "ended"
            and second["values"].get("part") == "night"
        ):
            first["values"]["part"] = "night"
            first["followups"] = [f for f in first["followups"] if f["field"] != "part"]


def which_sleep(
    entry_type: str, values: dict, occurrence: dict, now: datetime, zone: ZoneInfo
) -> list[dict]:
    """Ask what a sleep was only where it could belong to a night. The hour decides to ask, never the answer."""
    if entry_type != "sleep" or "part" in values or occurrence["precision"] != "exact":
        return []
    at = datetime.fromisoformat(occurrence["at"]) if "at" in occurrence else now
    hour = at.astimezone(zone).hour
    if not (hour < 12 if values.get("phase") == "ended" else hour >= 18 or hour < 4):
        return []
    return [
        {
            "field": "part",
            "kind": "choice",
            "label": "Night, nap, or a waking during the night? (optional)",
            "options": ["night", "nap", "waking"],
        }
    ]


def amount_check(entry_type: str, values: dict) -> str | None:
    """Ask again for a value that is far outside the usual, because it is most often a typing mistake (spec 129)."""
    if entry_type == "medicine" and "amount" in values:
        limit = CHECK_ABOVE.get(values["unit"])
        if limit is not None and Decimal(values["amount"]) > limit:
            return (
                f"Check the amount: {shown(values['amount'] + ' ' + values['unit'])}. Is it right?"
            )
    if entry_type == "feeding" and Decimal(values.get("amount_ml", 0)) > CHECK_BOTTLE_ABOVE_ML:
        return f"Check the amount: {shown(values['amount_ml'] + ' ml')}. Is it right?"
    if entry_type == "temperature" and "value" in values:
        low, high = CHECK_TEMPERATURE_OUTSIDE[values["unit"]]
        if not low <= Decimal(values["value"]) <= high:
            shown_value = shown(f"{values['value']} °{values['unit']}")
            return f"Check the temperature: {shown_value}. Is it right?"
    return None


def share_times(proposals: list[dict], sentences: list[int]) -> None:
    """ "Doliprane and vitamin D at 8:00" writes the time once. For a medicine the other time is asked, not set to now."""
    for index, item in enumerate(proposals):
        if item["type"] != "medicine" or item["question"] or item["occurrence"] != NO_WRITTEN_TIME:
            continue
        for later in range(index + 1, len(proposals)):
            other = proposals[later]
            if sentences[later] != sentences[index]:
                break
            if other["type"] == "medicine" and other["occurrence"] != NO_WRITTEN_TIME:
                options = [] if other["question"] else [("The same time", other["occurrence"])]
                prompt = (
                    "The time is written once, after the other medicine. When was this one given?"
                )
                item["question"] = choose_when(prompt, [*options, *NOW_OR_NO_TIME])
                item["status"] = "needs_decision"
                break


def type_options(matches: list[str], negated: bool) -> list[str]:
    """Observation first when nothing was recognised or the text says it did not happen (C2, C7)."""
    others = [name for name in ENTRY_TYPES if name != "observation"]
    if negated:
        return ["observation", *matches]
    if matches:
        return [*matches, "observation"]
    return ["observation", *others]


def question_for_types(options: list[str]) -> dict:
    return {
        "kind": "choose_type",
        "prompt": "What should this be saved as?",
        "options": options,
    }


def shown(token: str) -> str:
    token = " ".join(token.split())
    return f"“{token[:30]}”"


def unit_check(leftover: str, values: dict) -> tuple[str | None, list[dict], str]:
    """A temperature with no unit is confirmed as °C when plausible, otherwise asked (C8).

    Returns (sentence for the question, followups, leftover with the number blanked).
    """
    match = UNITLESS_TEMPERATURE.search(fold(leftover))
    if match is None:
        return None, [], leftover
    leftover = (
        leftover[: match.start()] + " " * (match.end() - match.start()) + leftover[match.end() :]
    )
    raw = number(match["n"])
    candidate = {"value": raw, "unit": "C"}
    if not value_problem("temperature", candidate):
        values.update(candidate)
        return f"No unit given: {shown(match['n'])} is read as °C. Is that right?", [], leftover
    return (
        f"No unit given for {shown(match['n'])}. Enter the value and unit below.",
        [
            {"field": "value", "kind": "number", "label": "Temperature value"},
            {
                "field": "unit",
                "kind": "choice",
                "label": "Unit: C or F?",
                "options": ["C", "F"],
            },
        ],
        leftover,
    )


def unclear_parts(entry_type: str, leftover: str) -> tuple[list[str], list[str]]:
    """Return (time words, numbers) that nothing understood or used (C1, C3).

    Types whose text is kept whole (milestone, observation, appointment) never lose a number.
    """
    times = []
    for match in TIME_HINT.finditer(fold(leftover)):
        times.append(leftover[match.start() : match.end()])
        leftover = (
            leftover[: match.start()]
            + " " * (match.end() - match.start())
            + leftover[match.end() :]
        )
    if entry_type in {"milestone", "observation", "appointment"}:
        return times, []
    return times, LEFTOVER_NUMBER.findall(leftover)


def ask_question(
    question: dict | None,
    occurrence: dict,
    unclear_time: list[str],
    unclear: list[str],
    sentence: str | None,
    keep_label: str | None = None,
) -> dict | None:
    """Fold every doubt about one fragment into a single inline question the parent can answer."""
    if question is None and not (unclear_time or unclear or sentence):
        return None
    parts = []
    if unclear_time or unclear:
        words = [*unclear_time, *unclear][:4]
        parts.append("Not understood: " + ", ".join(shown(t) for t in words) + ".")
    if sentence:
        parts.append(sentence)
    if question is not None:
        parts.append(question["prompt"])
        options = question["options"]
    elif unclear_time:
        parts.append("When did this happen?")
        options = [{"label": label, "occurrence": occ} for label, occ in NOW_OR_NO_TIME]
    else:
        if not sentence:
            parts.append("Check it before saving.")
        label = keep_label or ("Yes, keep it" if sentence else "Save as shown")
        options = [{"label": label, "occurrence": occurrence}]
    return {"kind": "choose_occurrence", "prompt": " ".join(parts)[:200], "options": options}


def blank_proposal(index: int, fragment: str) -> dict:
    return {
        "ref": f"p{index}",
        "source_text": fragment[:500],
        "note": None,
        "followups": [],
        "when_question": None,
    }


def doubtful(folded: str, matches: list[str], *, asked: bool) -> bool:
    """The text says or suggests that it did not happen: refused, planned, a question, or not sure."""
    given = bool({"medicine", "feeding"} & set(matches))
    return (
        NEGATION.search(folded) is not None
        or NOT_DONE.search(folded) is not None
        or asked
        or ("medicine" in matches and ALMOST.search(folded) is not None)
        or (given and UNSURE.search(folded) is not None)
        or (matches != ["appointment"] and PLANNED.search(folded) is not None)
        or (given and GIVEN_BACK.search(folded) is not None)
    )


def bare_hours(word: str, now: datetime, zone: ZoneInfo) -> list[tuple[str, dict]]:
    """ "At 10" as the times it can mean today: 10:00 and 22:00, without the ones that have not come yet."""
    match = re.fullmatch(r"(?:at|a las?|vers|a)\s+(\d{1,2})", fold(word).strip())
    if match is None or int(match[1]) > 23:
        return []
    hour, today, found = int(match[1]), now.astimezone(zone).date(), []
    for candidate in sorted({hour, (hour + 12) % 24} if 1 <= hour <= 12 else {hour}):
        for at in readings(today, (candidate, 0), zone)[:1]:
            if (at - now).total_seconds() <= FUTURE_TOLERANCE_MINUTES * 60:
                found.append((f"{candidate:02d}:00", {"precision": "exact", "at": iso_utc(at)}))
    return found


def read_as(
    fragment: str, entry_type: str, now: datetime, zone: ZoneInfo, base: dict
) -> tuple[dict, dict]:
    """One fragment read as one known type: the proposal, and what was not understood (``why``)."""
    folded = fold(fragment)
    # A text that is saved keeps the parent's own words.
    heard = fragment if entry_type in WRITTEN_TEXT else spoken(fragment)
    part, phase = None, None
    if entry_type == "sleep":
        work, length, part, phase = sleep_words(heard, now, zone)
    else:
        work, length = from_to(heard, entry_type)
    work = work if len(fold(work)) == len(work) else fold(work)
    occurrence, question, blanked, unclear_time = read_when(work, now, zone, entry_type)
    minutes = length
    if length:
        asked_starts = [o["occurrence"] for o in question["options"]] if question else []
        minutes = elapsed(asked_starts or [occurrence], work, length, zone)
        if question is None:
            question = ends_later(occurrence, minutes or length, now, zone)
            if question is not None:
                asked_starts = [o["occurrence"] for o in question["options"]]
                minutes = elapsed(asked_starts, work, length, zone)
    used: dict = {}
    values = values_for(entry_type, blanked, fold(blanked), used)
    if part:
        values["part"] = part
        if part == "waking" and "duration_min" in values:
            values.pop("phase", None)
        elif part == "night":
            values["phase"] = phase
    clock_change = length is not None and minutes is None and "duration_min" in values
    if clock_change:
        del values["duration_min"]
    elif length is not None and "duration_min" in values:
        values["duration_min"] = minutes
    if value_problem(entry_type, values):
        # A half-understood value is dropped rather than guessed; it is then shown as unused.
        values = {k: v for k, v in values.items() if not value_problem(entry_type, {k: v})}
        if value_problem(entry_type, values):
            values = {}
    leftover = blanked
    for key, (start, end) in used.items():
        if key in values or (key == "duration_min" and clock_change):
            leftover = leftover[:start] + " " * (end - start) + leftover[end:]
    sentence, extra_followups = None, []
    if entry_type == "temperature" and "value" not in values:
        sentence, extra_followups, leftover = unit_check(leftover, values)
    if entry_type == "sleep" and "duration_min" in values and length is None:
        sentence = length_or_start(heard)
    if (check := amount_check(entry_type, values)) is not None:
        sentence = f"{sentence} {check}" if sentence else check
    if entry_type == "feeding" and set(values) == {"meal"}:
        rest = TIME_HINT.sub(" ", MEAL.sub(" ", fold(leftover)))
        if re.search(r"[^\W\d_]{3,}", MEAL_FILLER.sub(" ", rest)):
            unread = f"Not saved as food: {shown(' '.join(rest.split()))}."
            sentence = f"{sentence} {unread}" if sentence else unread
    hint_words, numbers = unclear_parts(entry_type, leftover)
    keep_label, length_followups = None, []
    ask_length = {
        "field": "duration_min",
        "kind": "number",
        "label": "How long, in minutes? (optional)",
    }
    if clock_change:
        change = "The clocks changed then. Enter the length after, or save without it."
        sentence = f"{sentence} {change}" if sentence else change
        keep_label = "Save without the length"
        length_followups = [ask_length]
    elif entry_type == "sleep" and "duration_min" not in values and DURATION_UNIT.search(folded):
        # The length was written but not read: ask for the length, never for the time.
        length = [
            w for w in hint_words if DURATION_HINT.search(fold(w)) and not time_of_day(w, heard)
        ]
        words = [*length, *numbers][:4]
        if words:
            hint_words = [w for w in hint_words if w not in length]
            numbers = []
            shown_words = ", ".join(shown(w) for w in words)
            length_sentence = f"Not understood: {shown_words}. Enter the sleep length after, or"
            if sentence is None and not (unclear_time or hint_words):
                sentence = f"{length_sentence} save without it."
                keep_label = "Save without the length"
            else:
                sentence = f"{length_sentence} leave it out."
                keep_label = None
            length_followups = [ask_length]
    if question is None and not unclear_time and occurrence == NO_WRITTEN_TIME:
        hours = bare_hours(hint_words[0], now, zone) if len(hint_words) == 1 else []
        if hours:
            question = choose_when(
                f"Not understood: {shown(hint_words[0])}. Which time was it?",
                [*hours, *NOW_OR_NO_TIME],
            )
            hint_words = []
    why = {
        "question": question,
        "time": [*unclear_time, *hint_words],
        "numbers": numbers,
        "sentence": sentence,
        "keep_label": keep_label,
    }
    question = ask_question(
        question, occurrence, [*unclear_time, *hint_words], numbers, sentence, keep_label
    )
    return (
        {
            **base,
            "type": entry_type,
            "occurrence": occurrence,
            "values": canonical_values(entry_type, values)
            if not value_problem(entry_type, values)
            else {},
            # A medicine without a name has no question of its own: the card asks for the name (spec 129).
            "status": "needs_decision"
            if question or (entry_type == "medicine" and "name" not in values)
            else "clear",
            "question": question,
            "followups": [
                *followups_for(entry_type, values),
                *which_sleep(entry_type, values, occurrence, now, zone),
                *extra_followups,
                *length_followups,
            ],
        },
        why,
    )


def propose(text: str, now: datetime, zone: ZoneInfo) -> list[dict]:
    """Return proposals for ``text``. Every proposal has ``status`` clear or needs_decision."""
    proposals = []
    pieces, asked = grouped(text), questioned(text)
    for index, (fragment, sentence_number) in enumerate(pieces, start=1):
        folded = fold(fragment)
        matches = classify(folded)
        negated = doubtful(folded, matches, asked=sentence_number in asked)
        base = blank_proposal(index, fragment)
        if negated or len(matches) != 1:
            options = type_options(matches, negated)
            # The time is read here too (D2): a clear time is carried to whatever type is chosen; a
            # time that needs a question, or was not understood, is asked in its own question and
            # the item is not ready until that is answered.
            heard = spoken(fragment)
            work = heard if len(fold(heard)) == len(heard) else fold(heard)
            occurrence, when_q, blanked, unclear_time = read_when(work, now, zone, None)
            hint_words, _ = unclear_parts("observation", blanked)
            when_question = ask_question(when_q, occurrence, [*unclear_time, *hint_words], [], None)
            if len(fragment) > 500:
                options = [o for o in options if o != "observation"]
            proposals.append(
                {
                    **base,
                    "type": None,
                    "occurrence": occurrence,
                    "values": {},
                    "status": "needs_decision",
                    "question": question_for_types(options),
                    "when_question": when_question,
                }
            )
            continue
        proposals.append(read_as(fragment, matches[0], now, zone, base)[0])
    share_times(proposals, [sentence for _, sentence in pieces])
    one_night(proposals, [sentence for _, sentence in pieces])
    if not all(p["type"] is None or p["type"] in ENTRY_TYPES for p in proposals):
        raise RuntimeError("care proposal produced an entry type outside ENTRY_TYPES")
    return proposals
