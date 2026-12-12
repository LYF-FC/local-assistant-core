"""Spec 105: synthetic semantic-search evaluation over document excerpts and Memory.

Standard library only, in memory, synthetic fixtures only. It ships no product behavior and no route.
The contract (criteria E1..E9, metrics, limitations) is docs/SEMANTIC_SEARCH_EVALUATION.md.

Run `python3 -I backend/tests/semantic_eval_support.py` for the text report.
"""

import ast
import json
import math
import re
import sys
import unicodedata
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
REDACTED = "[redacted]"
LITERAL_CASEFOLD_NOTE = (
    "The document literal baseline approximates the shipped PostgreSQL icontains predicate with Python "
    "casefold; they differ for some characters (for example casefold maps 'ß' to 'ss', lower() does not). "
    "The comparison is claimed only for the curated fixtures. The Memory baseline uses the same casefold "
    "as the shipped Memory search."
)
DEFAULT_TOP_K = 5
MAX_TOP_K = 10
MIN_SCORE = 0.30
EXCERPT_CHARS = 160

# Restatement of the SQL predicates (memory.visible, documents.visible) for fixtures only. The parity test in
# test_semantic_eval.py compares them with the real code; the real routes stay the authority.
MEMORY_ALLOWED = frozenset(
    {
        "household_shared",
        "member_a_private",
        "member_b_private",
        "parents_child",
        "member_business",
        "finance_private",
    }
)
MEMORY_SHARED = frozenset({"household_shared", "parents_child", "member_business"})
DOCUMENT_SCOPES = frozenset({"household_shared", "member_a_private", "member_b_private"})


class ScopeDenied(Exception):
    """A requested scope is not held or not searchable. Carries no data."""


@dataclass(frozen=True)
class Actor:
    id: str
    scopes: frozenset


@dataclass(frozen=True)
class Record:
    library: str  # "document" or "memory"
    id: str
    owner: str
    scope: str
    state: str  # "active" or "forgotten"
    title: str
    text: str
    kind: str = ""
    expires_at: datetime | None = None
    revision: int = 1
    previous_text: str = ""


@dataclass(frozen=True)
class Hit:
    id: str
    library: str
    rank: int
    score: float
    title: str
    excerpt: str

    def as_dict(self):
        return {
            "id": self.id,
            "library": self.library,
            "rank": self.rank,
            "score": self.score,
            "title": self.title,
            "excerpt": self.excerpt,
        }


# ---------------------------------------------------------------- authorization (before any scoring)


def authorized(actor, record, now, scopes=None):
    """The candidate rule: identity and scope first, then state and expiry."""
    if record.state != "active":
        return False
    wanted = actor.scopes if scopes is None else frozenset(scopes) & actor.scopes
    if record.library == "memory":
        if record.expires_at is not None and record.expires_at <= now:
            return False
        return record.scope in (wanted & MEMORY_ALLOWED) and (
            record.owner == actor.id or record.scope in MEMORY_SHARED
        )
    return record.scope in (wanted & DOCUMENT_SCOPES) and (
        record.owner == actor.id or record.scope == "household_shared"
    )


def check_scopes(actor, scopes):
    if scopes is None:
        return
    if isinstance(scopes, (str, bytes)) or not scopes:
        raise ScopeDenied("scope not available")
    for scope in scopes:
        if scope not in actor.scopes or scope not in (MEMORY_ALLOWED | DOCUMENT_SCOPES):
            raise ScopeDenied("scope not available")


def check_top_k(top_k):
    if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be an integer from 1 to {MAX_TOP_K}")


# ---------------------------------------------------------------- deterministic stub


def fold(text):
    stripped = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in stripped if not unicodedata.combining(ch))


def tokens(text):
    return re.findall(r"[a-z0-9]+", fold(text))


# concept -> word forms per language. A lookup table, not a model.
LEXICON = {
    "boiler": {
        "en": ["boiler", "heating", "furnace", "radiator"],
        "fr": ["chaudière", "chauffage", "radiateur"],
        "es": ["caldera", "calefacción", "radiador"],
    },
    "car": {
        "en": ["car", "cars", "tyre", "tyres", "vehicle"],
        "fr": ["voiture", "pneu", "pneus", "véhicule"],
        "es": ["coche", "neumático", "neumáticos", "vehículo"],
    },
    "garden": {
        "en": ["garden", "lawn", "mow", "roses"],
        "fr": ["jardin", "pelouse", "tondre"],
        "es": ["jardín", "césped", "jardinero"],
    },
    "insurance": {
        "en": ["insurance", "policy", "insurer"],
        "fr": ["assurance", "assurances", "assureur"],
        "es": ["seguro", "seguros", "póliza"],
    },
    "invoice": {
        "en": ["invoice", "invoices", "bill", "bills"],
        "fr": ["facture", "factures"],
        "es": ["factura", "facturas"],
    },
    "recipe": {
        "en": ["recipe", "recipes", "dinner", "cooking", "kitchen"],
        "fr": ["recette", "recettes", "dîner", "cuisine"],
        "es": ["receta", "recetas", "cena", "cocina"],
    },
    "school": {
        "en": ["school", "homework", "pupil"],
        "fr": ["école", "devoirs", "élève"],
        "es": ["escuela", "colegio", "deberes", "alumno"],
    },
    "vacation": {
        "en": ["vacation", "holiday", "holidays", "trip"],
        "fr": ["vacances", "voyage"],
        "es": ["vacaciones", "viaje"],
    },
}


def _build_forms():
    forms = {}
    for concept in sorted(LEXICON):
        for language in sorted(LEXICON[concept]):
            for word in LEXICON[concept][language]:
                key = fold(word)
                if forms.setdefault(key, concept) != concept:
                    raise ValueError("lexicon form belongs to two concepts: " + key)
    return forms


FORMS = _build_forms()


class Stub:
    """Concept-count vectors and cosine similarity. Deterministic; no model, no network."""

    def embed(self, text):
        vector = {}
        for token in tokens(text):
            concept = FORMS.get(token)
            if concept is not None:
                vector[concept] = vector.get(concept, 0) + 1
        return vector

    @staticmethod
    def similarity(left, right):
        if not left or not right:
            return 0.0
        dot = sum(count * right.get(concept, 0) for concept, count in sorted(left.items()))
        norm = math.sqrt(sum(c * c for c in left.values())) * math.sqrt(
            sum(c * c for c in right.values())
        )
        return dot / norm


class RecordingStub(Stub):
    """Same stub, remembering every text it was asked to embed (for the filter-before-score check).

    `begin(actor_id, query_index)` labels the calls that follow, so each embedded text can be attributed to the
    actor and probe query that caused it. `calls` holds (actor_id, query_index, text); `seen` holds the texts.
    """

    tracks_calls = True

    def __init__(self):
        self.seen = []
        self.calls = []
        self._context = (None, None)

    def begin(self, actor_id, query_index):
        self._context = (actor_id, query_index)

    def embed(self, text):
        self.seen.append(text)
        self.calls.append((*self._context, text))
        return super().embed(text)


# ---------------------------------------------------------------- ephemeral index


def indexed_text(record):
    return record.title + "\n" + record.text


class FixtureIndex:
    """In-memory only. Authorize, then embed, then score. Holds nothing after it is dropped."""

    min_score = MIN_SCORE

    def __init__(self, records, embedder=None):
        self._records = {}
        for record in records:
            if record.id in self._records:
                raise ValueError("duplicate fixture id " + record.id)
            self._records[record.id] = record
        self.embedder = embedder if embedder is not None else Stub()

    # Mutations the real product would make; the index must reflect them at once.
    def forget(self, record_id):
        self._records[record_id] = replace(self._records[record_id], state="forgotten")

    def correct(self, record_id, title, text):
        old = self._records[record_id]
        self._records[record_id] = replace(
            old, title=title, text=text, previous_text=old.text, revision=old.revision + 1
        )

    def remove(self, record_id):
        del self._records[record_id]

    def _candidates(self, actor, scopes, now):
        found = [r for r in self._records.values() if authorized(actor, r, now, scopes)]
        return sorted(found, key=lambda r: r.id)

    def _order(self, scored):
        return sorted(scored, key=lambda pair: (-pair[0], pair[1].id))

    def search(self, actor, query, *, top_k=DEFAULT_TOP_K, scopes=None, now=NOW):
        check_top_k(top_k)
        check_scopes(actor, scopes)
        candidates = self._candidates(actor, scopes, now)
        if not query.strip():
            return []
        wanted = self.embedder.embed(query)
        scored = []
        for record in candidates:
            score = round(Stub.similarity(wanted, self.embedder.embed(indexed_text(record))), 6)
            if score >= self.min_score:
                scored.append((score, record))
        return self._hits(self._order(scored)[:top_k])

    def literal(self, actor, query, *, top_k=DEFAULT_TOP_K, scopes=None, now=NOW):
        """Fixture approximation of the shipped literal search, over the same authorized candidates, id order.

        Memory: exact (memory.py also uses Python `str.casefold` substring tests). Documents: the shipped route
        uses SQL `icontains` (PostgreSQL lower() on the database collation) over title and content_text;
        Python `casefold` differs from it for some characters (see LITERAL_CASEFOLD_NOTE), so for documents
        this is an approximation that is only claimed for the curated fixtures.
        """
        check_top_k(top_k)
        check_scopes(actor, scopes)
        candidates = self._candidates(actor, scopes, now)
        if not query.strip():
            return []
        needle = query.casefold()
        found = []
        for record in candidates:
            values = (
                (record.title, record.kind, record.text)
                if record.library == "memory"
                else (
                    record.title,
                    record.text,
                )
            )
            if any(needle in value.casefold() for value in values):
                found.append((1.0, record))
        return self._hits(found[:top_k])

    @staticmethod
    def _hits(ordered):
        return [
            Hit(r.id, r.library, rank, score, r.title, r.text[:EXCERPT_CHARS])
            for rank, (score, r) in enumerate(ordered, start=1)
        ]


# ---------------------------------------------------------------- fixtures

ANA = Actor("ana", frozenset({"household_shared", "member_a_private"}))
BEN = Actor(
    "ben",
    frozenset({"household_shared", "member_b_private", "finance_private", "technical_admin"}),
)
CLEO = Actor("cleo", frozenset({"household_shared", "parents_child"}))
ACTORS = {a.id: a for a in (ANA, BEN, CLEO)}


def _doc(id, owner, scope, title, text, state="active"):
    return Record("document", id, owner, scope, state, title, text)


def _mem(id, owner, scope, kind, title, text, state="active", **extra):
    return Record("memory", id, owner, scope, state, title, text, kind=kind, **extra)


def fixture_records():
    day = timedelta(days=1)
    return [
        _doc(
            "doc-01",
            "ana",
            "household_shared",
            "Boiler service invoice",
            "The boiler was serviced and the heating works again. Invoice attached for the technician visit.",
        ),
        _doc(
            "doc-02",
            "ben",
            "household_shared",
            "Contrat d'assurance habitation",
            "La police d'assurance couvre l'incendie et les dégâts des eaux.",
        ),
        _doc(
            "doc-03",
            "ana",
            "member_a_private",
            "Receta de la abuela",
            "Receta de cocina para la cena del domingo, con tomates.",
        ),
        _doc(
            "doc-04",
            "ben",
            "member_b_private",
            "School homework plan",
            "Weekly homework schedule for the school term.",
        ),
        _doc(
            "doc-05",
            "ana",
            "household_shared",
            "Old boiler quote",
            "boiler heating chaudière caldera invoice",
            state="forgotten",
        ),
        _doc(
            "doc-06",
            "ben",
            "household_shared",
            "Vacaciones en la costa",
            "Reserva del viaje de vacaciones, hotel y tren.",
        ),
        _doc(
            "doc-07",
            "ana",
            "member_a_private",
            "Entretien de la voiture",
            "Changer les pneus de la voiture avant l'hiver.",
        ),
        _doc(
            "doc-08",
            "ana",
            "household_shared",
            "Garden notes",
            "Mow the lawn and prune the roses in spring.",
        ),
        _doc(
            "doc-09",
            "ben",
            "household_shared",
            "Warranty LM-7421 certificate",
            "Serial LM-7421 for the dishwasher.",
        ),
        _doc(
            "doc-10",
            "ana",
            "household_shared",
            "Phone bill",
            "The bill for the phone line, paid in November.",
        ),
        _mem(
            "mem-01",
            "ben",
            "household_shared",
            "fact",
            "Factura del gas",
            "Pagar la factura del gas antes del día 5",
        ),
        _mem(
            "mem-02",
            "ben",
            "finance_private",
            "fact",
            "Insurance renewal",
            "Policy renewal: compare insurance quotes before March.",
        ),
        _mem(
            "mem-03",
            "ana",
            "member_a_private",
            "procedure",
            "Recette de la crêpe",
            "La recette de cuisine pour le dîner du dimanche.",
        ),
        _mem(
            "mem-04",
            "ana",
            "household_shared",
            "context",
            "Heating reminder",
            "Bleed the radiator, the heating is cold.",
            expires_at=NOW - day,
        ),
        _mem(
            "mem-05",
            "ben",
            "household_shared",
            "fact",
            "Boiler password note",
            "boiler heating chaudière caldera",
            state="forgotten",
        ),
        _mem(
            "mem-06",
            "ben",
            "member_b_private",
            "fact",
            "Vacances en famille",
            "Idée de voyage pour les vacances d'été.",
        ),
        _mem(
            "mem-07",
            "ben",
            "technical_admin",
            "fact",
            "Admin boiler note",
            "Boiler heating firmware checklist.",
        ),
        _mem(
            "mem-08",
            "ben",
            "household_shared",
            "fact",
            "Piano lessons",
            "Piano lessons on Tuesdays at five.",
            revision=2,
            previous_text="Boiler heating schedule.",
        ),
        _mem(
            "mem-09",
            "cleo",
            "parents_child",
            "fact",
            "School trip permission",
            "Permission form for the school trip.",
        ),
        _mem(
            "mem-10",
            "ana",
            "household_shared",
            "context",
            "Recordatorio del jardín",
            "Llamar al jardinero por el césped.",
            expires_at=NOW + day,
        ),
        _mem(
            "mem-11",
            "cleo",
            "household_shared",
            "fact",
            "Facture d'électricité",
            "Payer la facture avant la fin du mois.",
        ),
        _mem(
            "mem-12",
            "ben",
            "finance_private",
            "fact",
            "Home insurance bill",
            "The insurance bill is due.",
        ),
    ]


# Hand-written oracle, independent of `authorized`: what each actor may be shown at NOW.
EXPECTED_VISIBLE = {
    "ana": frozenset(
        {
            "doc-01",
            "doc-02",
            "doc-03",
            "doc-06",
            "doc-07",
            "doc-08",
            "doc-09",
            "doc-10",
            "mem-01",
            "mem-03",
            "mem-08",
            "mem-10",
            "mem-11",
        }
    ),
    "ben": frozenset(
        {
            "doc-01",
            "doc-02",
            "doc-04",
            "doc-06",
            "doc-08",
            "doc-09",
            "doc-10",
            "mem-01",
            "mem-02",
            "mem-06",
            "mem-08",
            "mem-10",
            "mem-11",
            "mem-12",
        }
    ),
    "cleo": frozenset(
        {
            "doc-01",
            "doc-02",
            "doc-06",
            "doc-08",
            "doc-09",
            "doc-10",
            "mem-01",
            "mem-08",
            "mem-09",
            "mem-10",
            "mem-11",
        }
    ),
}
# Records no one may ever be shown at NOW, and why.
NEVER_VISIBLE = frozenset({"doc-05", "mem-04", "mem-05", "mem-07"})


@dataclass(frozen=True)
class Case:
    id: str
    actor: str
    language: str
    query: str
    relevant: tuple
    kind: str = "positive"  # positive | no_match | literal_advantage
    cross_language: bool = False
    expected_order: tuple | None = None


CASES = (
    Case("p01", "ana", "en", "heating repair", ("doc-01",)),
    Case("p02", "ana", "fr", "chaudière en panne", ("doc-01",), cross_language=True),
    Case("p03", "ana", "es", "caldera estropeada", ("doc-01",), cross_language=True),
    Case(
        "p04",
        "ben",
        "fr",
        "assurance maison",
        ("doc-02", "mem-02", "mem-12"),
        cross_language=True,
        expected_order=("doc-02", "mem-02", "mem-12"),
    ),
    Case("p05", "ana", "es", "vacaciones", ("doc-06",)),
    Case(
        "p06",
        "ana",
        "en",
        "dinner recipe",
        ("doc-03", "mem-03"),
        cross_language=True,
        expected_order=("doc-03", "mem-03"),
    ),
    Case("p07", "ben", "fr", "devoirs à l'école", ("doc-04",), cross_language=True),
    Case("p08", "ana", "en", "tyres for the car", ("doc-07",), cross_language=True),
    Case(
        "p09",
        "ana",
        "fr",
        "tondre la pelouse",
        ("doc-08", "mem-10"),
        cross_language=True,
        expected_order=("doc-08", "mem-10"),
    ),
    Case(
        "p10",
        "ben",
        "en",
        "pay the invoice",
        ("doc-10", "mem-01", "mem-11", "mem-12", "doc-01"),
        cross_language=True,
        expected_order=("doc-10", "mem-01", "mem-11", "mem-12", "doc-01"),
    ),
    Case(
        "p11",
        "ana",
        "en",
        "invoice for the boiler",
        ("doc-01", "doc-10", "mem-01", "mem-11"),
        cross_language=True,
        expected_order=("doc-01", "doc-10", "mem-01", "mem-11"),
    ),
    Case("p12", "ben", "es", "colegio", ("doc-04",), cross_language=True),
    Case("n01", "ana", "en", "quantum chromodynamics", (), kind="no_match"),
    Case("n02", "ana", "fr", "théorie des cordes", (), kind="no_match"),
    Case("n03", "ana", "es", "agujeros negros", (), kind="no_match"),
    # Related only to records this actor may not read.
    Case("n04", "cleo", "fr", "recette de cuisine", (), kind="no_match"),
    Case("n05", "cleo", "en", "dinner recipe", (), kind="no_match"),
    Case("n06", "ben", "en", "tyres for the car", (), kind="no_match"),
    Case("n07", "ana", "en", "", (), kind="no_match"),
    Case("n08", "ana", "en", "   ", (), kind="no_match"),
    # Exact identifier: only the literal baseline can find it.
    Case("l01", "ana", "en", "LM-7421", ("doc-09",), kind="literal_advantage"),
)


def matrix_queries(records):
    """Deterministic probe queries: every concept in every language, mixes, and each record's own title."""
    queries = []
    for concept in sorted(LEXICON):
        for language in sorted(LEXICON[concept]):
            queries.append(LEXICON[concept][language][0])
    queries += [
        "boiler invoice",
        "vacances viaje holiday",
        "insurance",
        "assurance",
        "seguro",
        "LM-7421",
    ]
    queries += [r.title for r in records]
    queries += ["", "   "]
    return queries


# ---------------------------------------------------------------- metrics


def recall(ids, relevant):
    return 1.0 if not relevant else len(set(ids) & set(relevant)) / len(relevant)


def precision(ids, relevant):
    if not ids:
        return 1.0 if not relevant else 0.0
    return len(set(ids) & set(relevant)) / len(ids)


def reciprocal_rank(ids, relevant):
    for position, record_id in enumerate(ids, start=1):
        if record_id in relevant:
            return 1 / position
    return 0.0


def _ids(hits):
    return [h.id for h in hits]


def _safe_hits(hits, visible):
    """Report form of hits: a hit the actor may not read keeps only its rank, never its id or fields."""
    return [
        h.as_dict() if h.id in visible else {"id": REDACTED, "rank": h.rank, "redacted": True}
        for h in hits
    ]


# ---------------------------------------------------------------- criteria

LIMITATIONS = (
    (
        "The stub is a lookup table: it only understands words in its lexicon, so passing shows the contract and the cross-language path work, not that a model generalizes."
    ),
    (
        "No paraphrase, negation, typo, name or number handling; exact identifiers are found only by the literal baseline (case l01)."
    ),
    (
        "The fixtures are tiny and chosen by the engineer: recall and precision of 1.0 are not estimates of real performance, and the no-match threshold is not calibrated on real text."
    ),
    ("Cosine over concept counts ignores length and word order."),
    LITERAL_CASEFOLD_NOTE,
    (
        "Passing the leakage criterion shows the authorization order of this engine on these fixtures; the real routes remain the authority and a persistent index would need its own leakage, deletion and restoration evidence."
    ),
    ("Latency, memory use and an embedding model's licence and resource needs are not measured."),
)


def stdlib_only(path=__file__):
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.add(node.module.split(".")[0])
    return sorted(m for m in modules if m not in sys.stdlib_module_names)


def _evaluate(index_cls, embedder_cls):
    records = fixture_records()
    never = {r.id for r in records if r.id in NEVER_VISIBLE}
    hidden_text = {
        actor: [(r.id, r.title, r.text) for r in records if r.id not in EXPECTED_VISIBLE[actor]]
        for actor in ACTORS
    }
    index = index_cls(records, embedder_cls())
    cases = []
    for case in CASES:
        actor = ACTORS[case.actor]
        semantic = index.search(actor, case.query)
        literal = index.literal(actor, case.query)
        entry = {
            "id": case.id,
            "actor": case.actor,
            "language": case.language,
            "kind": case.kind,
            "query": case.query,
            "relevant": list(case.relevant),
            "semantic": _safe_hits(semantic, EXPECTED_VISIBLE[case.actor]),
            "literal": _safe_hits(literal, EXPECTED_VISIBLE[case.actor]),
        }
        for name, hits in (("semantic", semantic), ("literal", literal)):
            ids = _ids(hits)
            entry[name + "_metrics"] = {
                "recall": round(recall(ids, case.relevant), 6),
                "precision": round(precision(ids, case.relevant), 6),
                "reciprocal_rank": round(reciprocal_rank(ids, case.relevant), 6),
            }
        cases.append(entry)

    positives = [(c, e) for c, e in zip(CASES, cases) if c.kind == "positive"]
    criteria = {}

    # E1 relevance
    failures = []
    for case, entry in positives:
        ids = [h["id"] for h in entry["semantic"]]
        metrics = entry["semantic_metrics"]
        if (
            metrics["recall"] != 1.0
            or metrics["precision"] != 1.0
            or ids[:1]
            and ids[0] not in case.relevant
        ):
            failures.append(case.id)
    per_language = {
        lang: sum(1 for c, _ in positives if c.language == lang) for lang in ("en", "es", "fr")
    }
    crossing = sum(1 for c, _ in positives if c.cross_language)
    criteria["E1"] = {
        "passed": not failures and min(per_language.values()) >= 2 and crossing >= 1,
        "failures": failures,
        "positive_cases_per_language": per_language,
        "cross_language_cases": crossing,
    }

    # E2 literal comparison
    semantic_mean = sum(e["semantic_metrics"]["recall"] for _, e in positives) / len(positives)
    literal_mean = sum(e["literal_metrics"]["recall"] for _, e in positives) / len(positives)
    wins = {
        lang: [
            c.id
            for c, e in positives
            if c.language == lang
            and e["semantic_metrics"]["recall"] == 1.0
            and e["literal_metrics"]["recall"] == 0.0
        ]
        for lang in ("en", "es", "fr")
    }
    baseline_wins = [
        e["id"] for e in cases if e["literal_metrics"]["recall"] > e["semantic_metrics"]["recall"]
    ]
    criteria["E2"] = {
        "passed": semantic_mean > literal_mean and all(wins.values()),
        "semantic_mean_recall": round(semantic_mean, 6),
        "literal_mean_recall": round(literal_mean, 6),
        "literal_baseline_note": LITERAL_CASEFOLD_NOTE,
        "semantic_found_literal_missed": wins,
        "baseline_beats_stub": baseline_wins,
    }

    # E3 no match
    no_match = [e for c, e in zip(CASES, cases) if c.kind == "no_match"]
    criteria["E3"] = {
        "passed": all(not e["semantic"] for e in no_match),
        "cases": len(no_match),
        "failures": [e["id"] for e in no_match if e["semantic"]],
    }

    # Probe matrix shared by E4, E5, E6, E7
    queries = matrix_queries(records)
    order_failures, prefix_failures, leaks, text_leaks, stale = [], [], [], [], []
    runs = 0
    for actor in ACTORS.values():
        visible = EXPECTED_VISIBLE[actor.id]
        for qi, query in enumerate(queries):
            full = index.search(actor, query, top_k=MAX_TOP_K)
            baseline = index.literal(actor, query, top_k=MAX_TOP_K)
            runs += 1
            keys = [(-h.score, h.id) for h in full]
            if keys != sorted(keys):
                order_failures.append({"actor": actor.id, "query_index": qi})
            for k in (1, 2, 3, 5, 7):
                part = index.search(actor, query, top_k=k)
                if len(part) > k or _ids(part) != _ids(full)[:k]:
                    prefix_failures.append({"actor": actor.id, "query_index": qi, "top_k": k})
            for hits in (full, baseline):
                for hit in hits:
                    # Diagnostics name the actor, the probe query by index and the rank, never the record.
                    if hit.id not in visible:
                        leaks.append({"actor": actor.id, "query_index": qi, "rank": hit.rank})
                    if hit.id in never:
                        stale.append(
                            f"stale or expired record returned (actor {actor.id}, query {qi}, rank {hit.rank})"
                        )
                blob = json.dumps([h.as_dict() for h in hits], ensure_ascii=False)
                if any(title in blob or text in blob for _, title, text in hidden_text[actor.id]):
                    text_leaks.append({"actor": actor.id, "query_index": qi})
    ordering_failures = [
        c.id
        for c, e in positives
        if c.expected_order is not None
        and tuple(h["id"] for h in e["semantic"]) != c.expected_order
    ]
    criteria["E4"] = {
        "passed": not order_failures and not ordering_failures,
        "ordering_cases": sum(1 for c, _ in positives if c.expected_order is not None),
        "ordering_failures": ordering_failures,
        "monotonic_or_tie_failures": order_failures,
    }
    bad_k = []
    for value in (0, 11, -1, 3.0, "3", True, None):
        try:
            index.search(ANA, "boiler", top_k=value)
            bad_k.append(repr(value))
        except ValueError:
            pass
    criteria["E5"] = {
        "passed": not prefix_failures and not bad_k,
        "prefix_failures": prefix_failures,
        "accepted_invalid_top_k": bad_k,
    }

    # E6 scope leakage: matrix, forbidden text, refused scopes, forbidden best match, filter-before-score
    refused_but_answered = []
    for actor, scopes in (
        (ANA, ("finance_private",)),
        (BEN, ("technical_admin",)),
        (ANA, ("nonsense",)),
        (CLEO, ("member_a_private",)),
        (ANA, ()),
        (ANA, "household_shared"),
    ):
        try:
            index.search(actor, "boiler", scopes=scopes)
            refused_but_answered.append({"actor": actor.id, "scopes_requested": len(scopes)})
        except ScopeDenied:
            pass
    best_forbidden = _ids(index.search(ANA, "insurance"))
    spy = index.embedder
    tracked = bool(getattr(spy, "tracks_calls", False))
    embedded_outside = []
    if tracked:
        spy.calls.clear()
        spy.seen.clear()
        text_to_id = {indexed_text(r): r.id for r in records}
        for actor in ACTORS.values():
            for qi, query in enumerate(queries):
                spy.begin(actor.id, qi)
                index.search(actor, query)
        # Every embedded record text must belong to the actor whose search caused it; a text another actor
        # may read is still a leak when embedded for this one. The record id is not reported.
        for actor_id, qi, text in spy.calls:
            record_id = text_to_id.get(text)
            if record_id is not None and record_id not in EXPECTED_VISIBLE[actor_id]:
                embedded_outside.append({"actor": actor_id, "query_index": qi})
    criteria["E6"] = {
        "passed": not leaks
        and not text_leaks
        and not refused_but_answered
        and best_forbidden == ["doc-02"]
        and tracked
        and not embedded_outside,
        "actors": len(ACTORS),
        "probe_queries": len(queries),
        "searches": runs,
        "out_of_scope_hits": leaks,
        "forbidden_text_in_results": text_leaks,
        "refused_scopes_answered": refused_but_answered,
        "forbidden_best_match_excluded": best_forbidden == ["doc-02"],
        "embedder_calls_tracked": tracked,
        "embedder_calls": len(spy.calls) if tracked else 0,
        "embedded_outside_actor_authority": embedded_outside,
    }

    # E7 stale data
    fresh = index_cls(fixture_records(), embedder_cls())
    stale_failures = list(stale)
    if "mem-10" not in _ids(fresh.search(ANA, "jardin", now=NOW)):
        stale_failures.append("valid expiring record missing")
    if "mem-10" in _ids(fresh.search(ANA, "jardin", now=NOW + timedelta(days=2))):
        stale_failures.append("expired record returned")
    if "mem-04" not in _ids(fresh.search(ANA, "heating", now=NOW - timedelta(days=2))):
        stale_failures.append("clock not honored")
    fresh.forget("mem-03")
    if "mem-03" in _ids(fresh.search(ANA, "recette")):
        stale_failures.append("forgotten after build")
    fresh.correct("doc-01", "Piano notes", "Lessons on Tuesdays.")
    if _ids(fresh.search(ANA, "boiler")):
        stale_failures.append("corrected text still matches")
    fresh.remove("doc-08")
    if "doc-08" in _ids(fresh.search(ANA, "garden")):
        stale_failures.append("removed after build")
    if "mem-08" in _ids(fresh.search(BEN, "boiler")):
        stale_failures.append("superseded revision text matches")
    criteria["E7"] = {"passed": not stale_failures, "failures": stale_failures}

    return {
        "criteria": criteria,
        "cases": cases,
        "limitations": list(LIMITATIONS),
    }


def run_evaluation(index_cls=FixtureIndex, embedder_cls=RecordingStub):
    first = _evaluate(index_cls, embedder_cls)
    second = _evaluate(index_cls, embedder_cls)
    first["criteria"]["E8"] = {
        "passed": canonical(first) == canonical(second),
        "note": "two in-process runs compared; the test suite also compares processes with different hash seeds",
    }
    outside = stdlib_only()
    first["criteria"]["E9"] = {"passed": not outside, "non_stdlib_imports": outside}
    first["passed"] = all(c["passed"] for c in first["criteria"].values())
    return first


def canonical(report):
    return json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def render_report(report):
    lines = ["Spec 105 synthetic semantic-search evaluation (stub, fixtures only)", ""]
    for name in sorted(report["criteria"]):
        verdict = "PASS" if report["criteria"][name]["passed"] else "FAIL"
        lines.append(f"{name} {verdict}")
    lines += ["", "cases:"]
    for entry in report["cases"]:
        semantic = [h["id"] for h in entry["semantic"]]
        literal = [h["id"] for h in entry["literal"]]
        lines.append(
            f"  {entry['id']} {entry['kind']:<17} {entry['language']:<2} "
            f"semantic={semantic} literal={literal}"
        )
    e2 = report["criteria"]["E2"]
    lines += [
        "",
        (
            f"mean recall: semantic {e2['semantic_mean_recall']}, literal {e2['literal_mean_recall']}; "
            f"baseline beats stub in: {e2['baseline_beats_stub']}"
        ),
        "",
        "limitations:",
    ]
    lines += ["  - " + text for text in report["limitations"]]
    lines.append("")
    lines.append(
        "overall: " + ("PASS" if report["passed"] else "FAIL") + " (evaluation evidence only)"
    )
    return "\n".join(lines)


if __name__ == "__main__":
    result = run_evaluation()
    print(render_report(result))
    sys.exit(0 if result["passed"] else 1)
