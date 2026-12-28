"""Deterministic document-first retrieval over documents that are already authorized (spec 123).

Pure functions only: no database, no network, no persistent index. The caller supplies
(document id, content text, label) tuples it was already allowed to read. Documents are ranked
first, on their content and label together; the parts to show are chosen second, and a short
document is offered whole. Folding is used for matching only. Quotations are always rebuilt from the
original text by the caller, so nothing here can change what a quote says.
"""

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import NamedTuple

MAX_TERMS = 12
WINDOW_LINES = 6
MAX_ANCHORS = 3  # best places kept per document
MAX_SELECTED = 5  # documents offered for one question
MAX_PASSAGES = 8
MAX_DOCUMENTS = 200
MAX_CHARS = 4_000_000
MAX_LINES = 20_000
MAX_PASSAGE_LINES = 400  # one offered part; the browser enforces the same bound
CONTEXTS = (40, 12, 4, 0)  # lines kept around a place when the whole document does not fit
FIRST_SHARE = 0.6  # of the byte budget, for the best document when others also match
RELATIVE_CUT = 0.5  # a document scoring less than this share of the best one is not offered
AMBIGUOUS = 0.9  # a second document this close to the best one makes the question ambiguous
SYNONYM = 0.7  # a synonym or translation counts for less than the word itself

# Function words of the three question languages. Single letters (l', d', j') are dropped separately.
_STOP = (
    "what is the an of in for to and how which please show tell me do does did are was were be been "
    "where when who whose much many my our your his her their we you it its this that these those "
    "with on at by from or if have has had can could should will would any there i am "
    "que qué qu cuál cual es el la los las un una uno de del al en por para y o cuánto cuanto cuánta "
    "cuántos dónde donde cuándo cuando quién quien mi mis tu tus su sus nuestro nuestra con se lo "
    "debo tengo hay esta este son ser "
    "le les des du au aux quelle quel quels quelles est sont une et ou où dans sur pour par avec "
    "comment quand montant combien qui je il elle nous vous ils elles mon ma mes ton ta tes sa ses "
    "notre nos votre vos leur leurs ce cet cette ces ça ne pas si dois doit devons doivent faut "
    "peut peux puis avoir ai as avons ont suis être été fait"
)

# Small household vocabulary shared by the three languages, for matching only.
_GROUPS = (
    (
        "payer paye paiement régler pay paid payment owe due pagar pago cost coût coûte coûter cuesta "
        "costar prix price precio total montant amount importe"
    ),
    "total montant amount importe somme sum ttc",
    "facture invoice bill factura",
    "bail lease location locatif loyer rent rental tenancy alquiler arrendamiento",
    (
        "appartement logement habitation maison home house flat apartment vivienda piso casa bail lease "
        "location"
    ),
    (
        "préavis notice congé preaviso résiliation résilier terminate termination cancel cancellation "
        "rescindir rescisión"
    ),
    "quitter congé résilier résiliation leave terminate termination cancel dejar préavis notice",
    (
        "échéance expire expiration expiry expires expirer vence vencimiento caducidad limite deadline "
        "due fin end validité valid"
    ),
    "électricité electricity electricidad électrique electric luz kwh",
    "eau water agua",
    "gaz gas",
    "assurance insurance seguro assureur insurer mutuelle",
    "contrat contract contrato agreement",
    "garantie warranty guarantee garantía",
    "dépôt deposit fianza depósito caution",
    "voiture véhicule automobile auto car vehicle coche",
    "médecin docteur doctor médico",
    "école school escuela scolaire colegio cantine",
    "impôt tax taxe impuesto fiscal",
    "abonnement subscription suscripción forfait",
    "chaudière boiler caldera chauffage heating",
    "téléphone phone mobile teléfono móvil",
    "rendez appointment cita",
    "naissance birth nacimiento",
    "vaccin vaccination vaccine vacuna rappel booster",
    "prochain prochaine next próximo próxima",
)


def fold(value):
    """Lower-case, accent-free form used only for matching (Unicode NFKD, no combining marks)."""
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


STOP = frozenset(fold(word) for word in _STOP.split())


def stem(token):
    """One conservative plural fold shared by English, French and Spanish (invoices, factures)."""
    return token[:-1] if len(token) >= 5 and token.endswith("s") and token[-2] != "s" else token


def tokens(value):
    return [stem(item) for item in re.findall(r"[^\W_]+", fold(value))]


def _alternatives():
    found = {}
    for group in _GROUPS:
        words = set(tokens(group))
        for word in words:
            found.setdefault(word, set()).update(words - {word})
    return {word: frozenset(others) for word, others in found.items()}


SYNONYMS = _alternatives()


def _kept(token):
    return token not in STOP and (len(token) > 1 or token.isdigit())


def search_terms(question):
    """At most twelve distinct, folded, stemmed terms in question order, without function words."""
    return list(dict.fromkeys(item for item in tokens(question) if _kept(item)))[:MAX_TERMS]


def needed(count):
    """Distinct terms a document must contain: one or two terms need one, three to five need two,
    six or more need three, so a decoy with a single common word does not qualify."""
    return 1 if count <= 2 else 2 if count <= 5 else 3


@dataclass(frozen=True)
class Match:
    document: str
    score: float
    exact: int
    matched: int
    lines: int
    anchors: tuple  # (start line, end line) of the best places, best first

    @property
    def rank(self):
        return (-self.score, -self.exact, self.document)


class Ranking(NamedTuple):
    matches: list
    capped: bool
    unmatched: list  # positions (from 0) of the question words that no candidate contains
    ambiguous: bool  # another document fits the question about as well as the best one


def _weight(term, present):
    if term in present:
        return 1.0
    return SYNONYM if SYNONYMS.get(term, frozenset()) & present else 0.0


def _anchors(lines, weights):
    """Up to three non-overlapping short windows that hold the most of the question."""
    useful = set(weights) | set().union(*(SYNONYMS.get(term, frozenset()) for term in weights))
    found = [set(tokens(line)) & useful for line in lines]
    windows = []
    for index, hit in enumerate(found):
        if not hit:
            continue
        end = min(len(lines), index + WINDOW_LINES)
        union = set().union(*found[index:end])
        value = sum(rarity * _weight(term, union) for term, rarity in weights.items())
        windows.append((round(value, 6), index + 1, end))
    chosen = []
    for value, start, end in sorted(windows, key=lambda item: (-item[0], item[1])):
        if len(chosen) == MAX_ANCHORS:
            break
        if all(start > b or end < a for _, a, b in chosen):
            chosen.append((value, start, end))
    return chosen


def rank(documents, question):
    """Rank whole documents for one question; see `Ranking`.

    Documents beyond MAX_DOCUMENTS or MAX_CHARS characters are not read. A document is scored on
    how much of the question it holds, each term counting more the fewer documents hold it, with
    a bonus for terms in its label and for terms found close together. Ties are broken by terms that
    match with their original accents and then by id: a total order, so the same inputs always give
    the same output.
    """
    terms = search_terms(question)
    if not terms:
        return Ranking([], False, [], False)
    raw_terms = {item for item in re.findall(r"[^\W_]+", question.casefold())}
    raw_terms = {item for item in raw_terms if _kept(stem(fold(item)))}
    spent, capped, read = 0, False, []
    for count, (identifier, text, *label) in enumerate(documents):
        spent += len(text)
        if count >= MAX_DOCUMENTS or spent > MAX_CHARS:
            capped = True
            break
        title = label[0] if label else ""
        read.append((identifier, text, title, set(tokens(text)), set(tokens(title))))
    holders = {
        term: sum(1 for *_, body, title in read if _weight(term, body | title)) for term in terms
    }
    weights = {
        term: math.log(1 + (len(read) + 1) / (holders[term] + 0.5))
        for term in terms
        if holders[term]
    }
    minimum, matches = needed(len(terms)), []
    for identifier, text, title, body, named in read:
        held = [term for term in weights if _weight(term, body | named)]
        if len(held) < minimum:
            continue
        lines = text.split("\n")[:MAX_LINES]
        anchors = _anchors(lines, weights)
        score = sum(weights[term] * (_weight(term, body) + _weight(term, named)) for term in held)
        score += anchors[0][0] / 2 if anchors else 0
        raw = set(re.findall(r"[^\W_]+", (title + "\n" + text).casefold()))
        matches.append(
            Match(
                identifier,
                round(score, 6),
                len(raw_terms & raw),
                len(held),
                len(lines),
                tuple((start, end) for _, start, end in anchors) or ((1, min(len(lines), 1)),),
            )
        )
    matches.sort(key=lambda item: item.rank)
    if matches:
        floor = matches[0].score * RELATIVE_CUT
        matches = [item for item in matches if item.score >= floor]
    ambiguous = len(matches) > 1 and matches[1].score >= matches[0].score * AMBIGUOUS
    missing = {term for term in terms if not holders[term]} if not capped else set()
    unmatched, reported = [], set()
    for position, word in enumerate(re.findall(r"[^\W_]+", question)):
        term = stem(fold(word))
        if term in missing and term not in reported:
            reported.add(term)
            unmatched.append(position)
    return Ranking(matches, capped, unmatched, ambiguous)


def spread(match, context):
    """The best places with `context` lines around each, merged where they touch, in line order."""
    parts = []
    for start, end in sorted(match.anchors):
        start, end = max(1, start - context), min(match.lines, end + context)
        if parts and start <= parts[-1][1] + 1 and end - parts[-1][0] < MAX_PASSAGE_LINES:
            parts[-1] = (parts[-1][0], max(end, parts[-1][1]))
        elif parts and start <= parts[-1][1]:
            if end > parts[-1][1]:
                parts.append((parts[-1][1] + 1, end))
        else:
            parts.append((start, end))
    return parts


def select(matches, fits):
    """Choose the parts to offer as (document, start line, end line), best document first.

    `fits(parts, share)` says whether those parts together stay inside that share of the caller's
    byte budget. A document is offered whole when it fits; otherwise the largest context around
    its best places that fits; otherwise whichever single places still fit.
    """
    chosen = []
    considered = matches[:MAX_SELECTED]
    for position, match in enumerate(considered):
        share = FIRST_SHARE if position == 0 and len(considered) > 1 else 1.0
        options = [spread(match, context) for context in CONTEXTS]
        if match.lines <= MAX_PASSAGE_LINES:
            options.insert(0, [(1, match.lines)])
        for option in options:
            trial = chosen + [(match.document, start, end) for start, end in option]
            if len(trial) <= MAX_PASSAGES and fits(trial, share):
                chosen = trial
                break
        else:
            for start, end in match.anchors:
                for size in (end, start):
                    trial = [*chosen, (match.document, start, size)]
                    if len(trial) <= MAX_PASSAGES and fits(trial, 1.0):
                        chosen = trial
                        break
    return chosen
