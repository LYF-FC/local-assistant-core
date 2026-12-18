"""Deterministic bounded passage retrieval over documents that are already authorized.

Pure functions only: no database, no network, no persistent index. The caller supplies
(document id, content text) pairs it was already allowed to read; this module folds accents and
ranks short line windows. Folding is used for matching only. Quotations are always rebuilt from the
original text by the caller, so nothing here can change what a quote says.
"""

import re
import unicodedata
from dataclasses import dataclass

MAX_TERMS = 8
WINDOW_LINES = 4
MAX_PER_DOCUMENT = 3
MAX_PASSAGES = 8
MAX_DOCUMENTS = 200
MAX_CHARS = 4_000_000
MAX_LINES = 20_000

_STOP = (
    "what is the a an of in for to and how which please show tell me do does are was where when who "
    "much many que qué cuál cual es el la los las un una de en por para y cuánto cuanto dónde donde "
    "cuándo cuando quién quien le les des du quelle quel est sont une et dans sur pour comment "
    "montant combien où qui"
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


def search_terms(question):
    """At most eight distinct, folded, stemmed terms in question order, without stop words."""
    return list(dict.fromkeys(item for item in tokens(question) if item not in STOP))[:MAX_TERMS]


def needed(count):
    """Distinct terms a passage must contain: one or two terms need one, three to five need two,
    six to eight need three, so a decoy with a single common word does not qualify."""
    return 1 if count <= 2 else 2 if count <= 5 else 3


@dataclass(frozen=True)
class Passage:
    document: str
    start_line: int
    end_line: int
    score: int
    exact: int
    tier: int = 0

    @property
    def rank(self):
        return (self.tier, -self.score, -self.exact, self.document, self.start_line)


def _document_passages(identifier, text, terms, raw_terms, minimum):
    lines = text.split("\n")[:MAX_LINES]
    found = [set(terms) & set(tokens(line)) for line in lines]
    raw = [set(re.findall(r"[^\W_]+", line.casefold())) for line in lines]
    windows = []
    for index, hit in enumerate(found):
        if not hit:
            continue
        end = min(len(lines), index + WINDOW_LINES)
        union = set().union(*found[index:end])
        if len(union) >= minimum:
            exact = len(raw_terms & set().union(*raw[index:end]))
            windows.append(Passage(identifier, index + 1, end, len(union), exact))
    chosen = []
    for item in sorted(windows, key=lambda w: (-w.score, -w.exact, w.start_line)):
        if len(chosen) < MAX_PER_DOCUMENT and all(
            item.start_line > other.end_line or item.end_line < other.start_line for other in chosen
        ):
            chosen.append(item)
    return [
        Passage(item.document, item.start_line, item.end_line, item.score, item.exact, tier)
        for tier, item in enumerate(chosen)
    ]


def rank(documents, question):
    """Ranked passages across (id, text) candidates and whether the candidate cap applied.

    Candidates beyond MAX_DOCUMENTS documents or MAX_CHARS characters are not read. Ranking is by
    round (each document's best passage first, then second best), then distinct-term count, then
    terms matching with their original accents, then document id and line: a total order, so the
    same inputs always give the same output in the same order.
    """
    terms = search_terms(question)
    if not terms:
        return [], False
    wanted, raw_terms = set(terms), {item for item in re.findall(r"[^\W_]+", question.casefold())}
    minimum, spent, capped, passages = needed(len(terms)), 0, False, []
    for count, (identifier, text) in enumerate(documents):
        spent += len(text)
        if count >= MAX_DOCUMENTS or spent > MAX_CHARS:
            capped = True
            break
        passages += _document_passages(identifier, text, wanted, raw_terms, minimum)
    return sorted(passages, key=lambda item: item.rank), capped
