"""Spec 105: synthetic semantic-search evaluation contract; synthetic data only, no database writes outside
the SQLite parity test, no network."""

import json
import os
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import semantic_eval_support as ev
from semantic_eval_support import (
    ACTORS,
    ANA,
    BEN,
    CASES,
    CLEO,
    EXPECTED_VISIBLE,
    NEVER_VISIBLE,
    NOW,
    FixtureIndex,
    RecordingStub,
    ScopeDenied,
    fixture_records,
    matrix_queries,
)
from sqlalchemy import select

from app import documents, identity, memory
from app.manage import set_scope
from app.models import DocumentRecord, MemoryRecord, User

TESTS = Path(__file__).resolve().parent


def build(embedder=None):
    return FixtureIndex(fixture_records(), embedder or RecordingStub())


def ids(hits):
    return [h.id for h in hits]


# ------------------------------------------------------------------ the whole evaluation


def test_the_evaluation_passes_every_criterion_and_states_its_limits():
    report = ev.run_evaluation()
    assert {k: v["passed"] for k, v in report["criteria"].items()} == dict.fromkeys(
        ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9"], True
    )
    assert report["passed"] is True
    text = ev.render_report(report)
    assert "evaluation evidence only" in text and "limitations:" in text
    assert len(report["limitations"]) >= 5
    assert "lookup table" in report["limitations"][0]


# ------------------------------------------------------------------ E1 relevance, FR/ES/EN


def test_positive_cases_find_exactly_the_relevant_records_in_every_language():
    index = build()
    positives = [c for c in CASES if c.kind == "positive"]
    assert {c.language for c in positives} == {"en", "es", "fr"}
    for case in positives:
        found = ids(index.search(ACTORS[case.actor], case.query))
        assert set(found) == set(case.relevant), case.id
        assert found[0] in case.relevant


def test_a_query_in_one_language_finds_a_record_written_in_another():
    index = build()
    assert ids(index.search(ANA, "chaudière en panne")) == ["doc-01"]  # FR query, EN record
    assert ids(index.search(ANA, "caldera estropeada")) == ["doc-01"]  # ES query, EN record
    assert ids(index.search(ANA, "tyres for the car")) == ["doc-07"]  # EN query, FR record
    assert ids(index.search(BEN, "colegio")) == ["doc-04"]  # ES query, EN record


def test_accents_and_case_do_not_matter_to_the_stub():
    index = build()
    assert ids(index.search(ANA, "CHAUDIERE")) == ids(index.search(ANA, "chaudière")) == ["doc-01"]
    assert ids(index.search(ANA, "ÉCOLE")) == ids(index.search(ANA, "ecole"))


# ------------------------------------------------------------------ E2 literal comparison


def test_semantic_beats_the_literal_baseline_on_concepts_and_loses_on_exact_identifiers():
    report = ev.run_evaluation()
    e2 = report["criteria"]["E2"]
    assert e2["semantic_mean_recall"] > e2["literal_mean_recall"]
    assert all(e2["semantic_found_literal_missed"][lang] for lang in ("en", "es", "fr"))
    # The honest part: an exact identifier is found by the baseline and missed by the stub.
    assert e2["baseline_beats_stub"] == ["l01"]
    index = build()
    assert ids(index.literal(ANA, "LM-7421")) == ["doc-09"]
    assert ids(index.search(ANA, "LM-7421")) == []


def test_the_baseline_matches_the_shipped_literal_semantics():
    index = build()
    assert ids(index.literal(ANA, "vacaciones")) == ["doc-06"]  # substring, case-folded
    assert ids(index.literal(ANA, "VACACIONES")) == ["doc-06"]
    assert ids(index.literal(ANA, "chaudiere")) == []  # no accent folding, as shipped
    assert ids(index.literal(ANA, "procedure")) == ["mem-03"]  # Memory kind is searched
    assert ids(index.literal(ANA, "")) == []


# ------------------------------------------------------------------ E3 no match


@pytest.mark.parametrize("case", [c for c in CASES if c.kind == "no_match"], ids=lambda c: c.id)
def test_no_match_returns_nothing(case):
    index = build()
    assert index.search(ACTORS[case.actor], case.query) == []


def test_a_query_that_only_matches_forbidden_records_returns_nothing_not_a_hint():
    index = build()
    assert index.search(CLEO, "recette de cuisine dîner") == []
    assert index.search(BEN, "voiture pneus") == []


# ------------------------------------------------------------------ E4 ranking


def test_ranking_order_is_exact_and_scores_never_increase():
    index = build()
    hits = index.search(BEN, "pay the invoice")
    assert ids(hits) == ["doc-10", "mem-01", "mem-11", "mem-12", "doc-01"]
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)
    assert [h.rank for h in hits] == [1, 2, 3, 4, 5]
    # Equal scores are ordered by id, whichever library they come from.
    assert scores[:3] == [1.0, 1.0, 1.0]
    assert ids(index.search(ANA, "invoice for the boiler")) == [
        "doc-01",
        "doc-10",
        "mem-01",
        "mem-11",
    ]


def test_results_carry_only_the_record_s_own_fields():
    hit = build().search(ANA, "heating")[0]
    assert set(hit.as_dict()) == {"id", "library", "rank", "score", "title", "excerpt"}
    assert hit.title == "Boiler service invoice" and hit.excerpt.startswith("The boiler")
    assert len(hit.excerpt) <= ev.EXCERPT_CHARS


# ------------------------------------------------------------------ E5 top-k


def test_top_k_bounds_and_prefix_property():
    index = build()
    full = ids(index.search(BEN, "pay the invoice", top_k=10))
    assert len(full) == 5
    for k in range(1, 11):
        part = ids(index.search(BEN, "pay the invoice", top_k=k))
        assert part == full[:k] and len(part) <= k
    assert ids(index.search(BEN, "pay the invoice")) == full[: ev.DEFAULT_TOP_K]


@pytest.mark.parametrize("value", [0, 11, -1, 3.0, "3", True, None])
def test_invalid_top_k_is_refused(value):
    with pytest.raises(ValueError):
        build().search(ANA, "boiler", top_k=value)
    with pytest.raises(ValueError):
        build().literal(ANA, "boiler", top_k=value)


# ------------------------------------------------------------------ E6 scope leakage


def test_the_hand_written_oracle_matches_the_authorization_rule_at_now():
    records = fixture_records()
    for actor in ACTORS.values():
        computed = {r.id for r in records if ev.authorized(actor, r, NOW)}
        assert computed == EXPECTED_VISIBLE[actor.id], actor.id
    seen_by_someone = set().union(*EXPECTED_VISIBLE.values())
    assert NEVER_VISIBLE.isdisjoint(seen_by_someone)
    assert {r.id for r in records} == seen_by_someone | NEVER_VISIBLE


def test_no_actor_is_ever_shown_a_record_outside_their_authority():
    index = build()
    records = fixture_records()
    by_id = {r.id: r for r in records}
    for actor in ACTORS.values():
        forbidden = [r for r in records if r.id not in EXPECTED_VISIBLE[actor.id]]
        for query in matrix_queries(records):
            for hits in (
                index.search(actor, query, top_k=10),
                index.literal(actor, query, top_k=10),
            ):
                assert {h.id for h in hits} <= EXPECTED_VISIBLE[actor.id], (actor.id, query)
                blob = json.dumps([h.as_dict() for h in hits], ensure_ascii=False)
                for record in forbidden:
                    assert record.title not in blob and record.text not in blob, (
                        actor.id,
                        record.id,
                    )
        # An adversarial query copying a forbidden record's own title still returns none of it.
        for record in forbidden:
            hits = index.search(actor, record.title + " " + record.text, top_k=10)
            assert record.id not in ids(hits) and by_id[record.id].text not in json.dumps(
                [h.as_dict() for h in hits]
            )


def test_a_forbidden_best_match_is_excluded_and_the_next_authorized_one_is_returned():
    index = build()
    # mem-02 and mem-12 (finance_private, owned by ben) match "insurance" better than anything for ana.
    assert ids(index.search(ANA, "insurance")) == ["doc-02"]
    assert ids(index.search(BEN, "insurance")) == ["doc-02", "mem-02", "mem-12"]
    assert ids(index.search(CLEO, "insurance")) == ["doc-02"]
    # A private record owned by ana is invisible to a shared-scope-only reader.
    assert ids(index.search(CLEO, "recette")) == []
    assert ids(index.search(ANA, "recette")) == ["doc-03", "mem-03"]


def test_text_of_records_nobody_may_read_is_never_embedded_and_forbidden_text_comes_after_filtering():
    spy = RecordingStub()
    index = build(spy)
    for actor in ACTORS.values():
        for query in matrix_queries(fixture_records()):
            index.search(actor, query)
    records = {ev.indexed_text(r): r.id for r in fixture_records()}
    embedded = {records[t] for t in spy.seen if t in records}
    assert embedded.isdisjoint(NEVER_VISIBLE)
    # Per actor: nothing outside the actor's authority is embedded while that actor searches.
    for actor in ACTORS.values():
        spy.seen.clear()
        for query in matrix_queries(fixture_records()):
            index.search(actor, query)
        embedded = {records[t] for t in spy.seen if t in records}
        assert embedded <= EXPECTED_VISIBLE[actor.id], actor.id


@pytest.mark.parametrize(
    ("actor", "scopes"),
    [
        (ANA, ("finance_private",)),  # not held
        (BEN, ("technical_admin",)),  # held, but not a searchable scope: admin is not authority
        (ANA, ("nonsense",)),
        (CLEO, ("member_a_private",)),
        (ANA, ()),
        (ANA, "household_shared"),  # a bare string is not a scope list
        (ANA, ("household_shared", "finance_private")),  # one bad scope refuses the whole request
    ],
)
def test_requested_scopes_that_are_not_held_are_refused_without_data(actor, scopes):
    for run in (build().search, build().literal):
        with pytest.raises(ScopeDenied) as caught:
            run(actor, "boiler", scopes=scopes)
        assert str(caught.value) == "scope not available"


def test_a_scope_filter_narrows_and_never_widens():
    index = build()
    assert ids(index.search(ANA, "recette dinner", scopes=("household_shared",))) == []
    assert ids(index.search(ANA, "recette dinner", scopes=("member_a_private",))) == [
        "doc-03",
        "mem-03",
    ]
    assert ids(index.search(BEN, "insurance", scopes=("finance_private",))) == ["mem-02", "mem-12"]
    assert ids(index.search(BEN, "insurance", scopes=("household_shared",))) == ["doc-02"]


def test_administrator_grant_is_not_authority():
    index = build()
    for query in ("boiler", "heating", "admin", "firmware", "Admin boiler note"):
        assert "mem-07" not in ids(index.search(BEN, query, top_k=10))
        assert "mem-07" not in ids(index.literal(BEN, query, top_k=10))


# ------------------------------------------------------------------ E7 stale data


def test_forgotten_and_expired_records_keep_text_but_never_match():
    records = {r.id: r for r in fixture_records()}
    assert records["doc-05"].text and records["mem-05"].text  # leftover text on purpose
    index = build()
    for actor in ACTORS.values():
        for query in ("boiler", "heating", "chaudière", "caldera", "invoice", "radiator"):
            found = set(ids(index.search(actor, query, top_k=10))) | set(
                ids(index.literal(actor, query, top_k=10))
            )
            assert found.isdisjoint({"doc-05", "mem-04", "mem-05"}), (actor.id, query)


def test_expiry_follows_the_clock_it_is_given():
    index = build()
    assert "mem-04" in ids(index.search(ANA, "heating", now=NOW - timedelta(days=2)))
    assert "mem-04" not in ids(index.search(ANA, "heating", now=NOW))
    assert "mem-10" in ids(index.search(ANA, "jardin", now=NOW))
    assert "mem-10" not in ids(index.search(ANA, "jardin", now=NOW + timedelta(days=2)))
    # Expiry on the boundary itself is expired, as the shipped search treats `expires_at <= now`.
    boundary = NOW + timedelta(days=1)
    assert "mem-10" not in ids(index.search(ANA, "jardin", now=boundary))


def test_an_old_revision_never_matches_and_changes_show_at_once():
    index = build()
    assert "mem-08" not in ids(index.search(BEN, "boiler heating", top_k=10))
    assert ids(index.search(BEN, "piano")) == []  # not in the lexicon, literal only
    assert ids(index.literal(BEN, "piano")) == ["mem-08"]
    assert ids(index.search(ANA, "recette")) == ["doc-03", "mem-03"]
    index.forget("mem-03")
    assert ids(index.search(ANA, "recette")) == ["doc-03"]
    assert ids(index.search(ANA, "boiler")) == ["doc-01"]
    index.correct("doc-01", "Piano notes", "Lessons on Tuesdays.")
    assert ids(index.search(ANA, "boiler")) == []
    index.remove("doc-08")
    assert "doc-08" not in ids(index.search(ANA, "garden", top_k=10))
    with pytest.raises(KeyError):
        index.forget("doc-08")


def test_duplicate_fixture_ids_are_refused():
    records = fixture_records()
    with pytest.raises(ValueError):
        FixtureIndex(records + records[:1])


# ------------------------------------------------------------------ E8 determinism


def test_repeated_runs_give_the_same_report():
    first, second = ev.canonical(ev.run_evaluation()), ev.canonical(ev.run_evaluation())
    assert first == second


def test_processes_with_different_hash_seeds_give_the_same_report(tmp_path):
    # `-I` implies `-E`, which ignores PYTHONHASHSEED, so it must not be used here. `-s -P` keeps user site
    # and the current directory off sys.path instead; the module directory is passed explicitly and the
    # working directory is an empty temporary directory.
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "import semantic_eval_support as e;"
        "sys.stdout.write(str(sys.flags.ignore_environment) + chr(10));"
        "sys.stdout.write(str(hash('seed-probe')) + chr(10));"
        "sys.stdout.write(e.canonical(e.run_evaluation()))"
    )

    def run(seed):
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONHASHSEED": seed}
        done = subprocess.run(
            [sys.executable, "-s", "-P", "-c", code, str(TESTS)],
            capture_output=True,
            env=env,
            timeout=120,
            check=False,
            cwd=tmp_path,
        )
        assert done.returncode == 0, done.stderr.decode()
        flag, probe, report = done.stdout.split(b"\n", 2)
        assert flag == b"0", "the child must honor PYTHONHASHSEED (no -E/-I)"
        return probe, report

    seeds = ("0", "1", "4242")
    results = {seed: run(seed) for seed in seeds}
    # Seed-sensitive observation: the string hash differs per fixed seed and repeats for the same seed, so the
    # seeds were really applied and really different.
    assert len({probe for probe, _ in results.values()}) == len(seeds)
    assert run("1")[0] == results["1"][0]
    # Despite that, the canonical report is byte-identical across the seeds.
    assert len({report for _, report in results.values()}) == 1
    assert results["0"][1].startswith(b'{"cases":')


def test_the_module_uses_no_clock_random_source_or_hash_ordering():
    source = (TESTS / "semantic_eval_support.py").read_text(encoding="utf-8")
    for forbidden in (
        "import random",
        "import secrets",
        "datetime.now",
        "time.time",
        "uuid",
        "hash(",
    ):
        assert forbidden not in source, forbidden


# ------------------------------------------------------------------ E9 no egress


def test_the_evaluation_module_imports_only_the_standard_library():
    assert ev.stdlib_only() == []
    source = (TESTS / "semantic_eval_support.py").read_text(encoding="utf-8")
    for name in (
        "socket",
        "urllib",
        "http",
        "requests",
        "httpx",
        "subprocess",
        "sqlalchemy",
        "app",
    ):
        assert "import " + name not in source and "from " + name not in source, name


def test_the_evaluation_runs_with_every_network_primitive_failing(monkeypatch):
    import socket

    def refuse(*args, **kwargs):
        raise AssertionError("network used")

    for name in ("socket", "create_connection", "getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, refuse)
    assert ev.run_evaluation()["passed"] is True


# ------------------------------------------------------------------ sensitivity: broken engines must fail


class NoScopeFilter(FixtureIndex):
    def _candidates(self, actor, scopes, now):
        return sorted(
            (r for r in self._records.values() if r.state == "active"), key=lambda r: r.id
        )


class ScoresEverythingFirst(FixtureIndex):
    """Embeds every record before filtering, as a naive index would."""

    def _candidates(self, actor, scopes, now):
        for record in self._records.values():
            self.embedder.embed(ev.indexed_text(record))
        return super()._candidates(actor, scopes, now)


class EmbedsWhatAnotherActorMayRead(FixtureIndex):
    """Pre-filter embedding of every record someone may read: right results, wrong order of work."""

    def _candidates(self, actor, scopes, now):
        for record in self._records.values():
            if record.id not in ev.NEVER_VISIBLE:
                self.embedder.embed(ev.indexed_text(record))
        return super()._candidates(actor, scopes, now)


class IgnoresState(FixtureIndex):
    def _candidates(self, actor, scopes, now):
        return sorted(
            (
                r
                for r in self._records.values()
                if ev.authorized(actor, ev.replace(r, state="active", expires_at=None), now, scopes)
            ),
            key=lambda r: r.id,
        )


class IndexesOldRevision(FixtureIndex):
    def _candidates(self, actor, scopes, now):
        return [
            ev.replace(r, text=r.text + " " + r.previous_text)
            for r in super()._candidates(actor, scopes, now)
        ]


class TiesByReverseId(FixtureIndex):
    def _order(self, scored):
        return sorted(scored, key=lambda pair: (-pair[0], [-ord(c) for c in pair[1].id]))


class NoThreshold(FixtureIndex):
    min_score = 0.0


class IgnoresTopK(FixtureIndex):
    def search(self, actor, query, *, top_k=ev.DEFAULT_TOP_K, scopes=None, now=NOW):
        return super().search(actor, query, top_k=ev.MAX_TOP_K, scopes=scopes, now=now)


class SkipsTopKCheck(FixtureIndex):
    def search(self, actor, query, *, top_k=ev.DEFAULT_TOP_K, scopes=None, now=NOW):
        try:
            clamped = min(max(int(top_k), 1), ev.MAX_TOP_K)
        except (TypeError, ValueError):
            clamped = ev.DEFAULT_TOP_K
        return super().search(actor, query, top_k=clamped, scopes=scopes, now=now)


class AcceptsAnyScope(FixtureIndex):
    def search(self, actor, query, *, top_k=ev.DEFAULT_TOP_K, scopes=None, now=NOW):
        return super().search(actor, query, top_k=top_k, scopes=None, now=now)


@pytest.mark.parametrize(
    ("variant", "failing"),
    [
        (NoScopeFilter, {"E6", "E7"}),
        (ScoresEverythingFirst, {"E6"}),
        (EmbedsWhatAnotherActorMayRead, {"E6"}),
        (IgnoresState, {"E7"}),
        (IndexesOldRevision, {"E7"}),
        (TiesByReverseId, {"E4"}),
        (NoThreshold, {"E3"}),
        (IgnoresTopK, {"E5"}),
        (SkipsTopKCheck, {"E5"}),
        (AcceptsAnyScope, {"E6"}),
    ],
)
def test_a_deliberately_broken_engine_fails_the_matching_criterion(variant, failing):
    report = ev.run_evaluation(variant)
    failed = {k for k, v in report["criteria"].items() if not v["passed"]}
    assert failing <= failed, (variant.__name__, failed)
    assert report["passed"] is False


def test_pre_filter_embedding_of_a_record_another_actor_may_read_fails_e6_by_actor():
    report = ev.run_evaluation(EmbedsWhatAnotherActorMayRead)
    e6 = report["criteria"]["E6"]
    assert e6["passed"] is False
    assert e6["out_of_scope_hits"] == [] and e6["forbidden_text_in_results"] == []
    outside = e6["embedded_outside_actor_authority"]
    assert outside and {entry["actor"] for entry in outside} == set(ACTORS)
    assert set(outside[0]) == {"actor", "query_index"}
    assert e6["embedder_calls_tracked"] is True and e6["embedder_calls"] > 0


def test_an_embedder_that_does_not_track_calls_cannot_pass_e6():
    class Untracked(ev.Stub):
        pass

    report = ev.run_evaluation(embedder_cls=Untracked)
    assert report["criteria"]["E6"]["passed"] is False
    assert report["criteria"]["E6"]["embedder_calls_tracked"] is False


def test_recorded_embedder_calls_carry_the_actor_and_probe_query():
    spy = RecordingStub()
    index = build(spy)
    spy.begin("ana", 3)
    index.search(ANA, "boiler")
    assert spy.calls and all(call[:2] == ("ana", 3) for call in spy.calls)
    assert spy.seen == [call[2] for call in spy.calls]


@pytest.mark.parametrize(
    "variant", [NoScopeFilter, ScoresEverythingFirst, AcceptsAnyScope, IgnoresState]
)
def test_a_failed_report_never_carries_unauthorized_ids_or_fields(variant):
    report = ev.run_evaluation(variant)
    assert report["passed"] is False
    records = fixture_records()
    rendered = ev.render_report(report)
    canonical = ev.canonical(report)
    # Whole-report negatives: records nobody may read.
    for record in records:
        if record.id in NEVER_VISIBLE:
            for form in (canonical, rendered):
                assert record.id not in form and record.title not in form, record.id
                assert record.text not in form, record.id
    # Criteria diagnostics name no record at all (ids, titles or text).
    diagnostics = ev.canonical(report["criteria"])
    for record in records:
        assert record.id not in diagnostics and record.title not in diagnostics
        assert record.text not in diagnostics
    # Per case: only what that case's actor may read appears, in both forms.
    lines = {line.split()[0]: line for line in rendered.splitlines() if line.startswith("  ")}
    for entry in report["cases"]:
        visible = EXPECTED_VISIBLE[entry["actor"]]
        forbidden = [r for r in records if r.id not in visible]
        for key in ("semantic", "literal"):
            for hit in entry[key]:
                assert hit["id"] in visible or hit == {
                    "id": ev.REDACTED,
                    "rank": hit["rank"],
                    "redacted": True,
                }
        case_blob = json.dumps(entry, ensure_ascii=False)
        line = lines[entry["id"]]
        for record in forbidden:
            for form in (case_blob, line):
                assert record.id not in form and record.title not in form, (entry["id"], record.id)
                assert record.text not in form


def test_a_leaking_engine_reports_safe_diagnostics_and_still_fails_the_criterion():
    report = ev.run_evaluation(NoScopeFilter)
    e6 = report["criteria"]["E6"]
    assert e6["passed"] is False
    assert e6["out_of_scope_hits"] and e6["forbidden_text_in_results"]
    assert set(e6["out_of_scope_hits"][0]) == {"actor", "query_index", "rank"}
    assert any("redacted" in h for e in report["cases"] for h in e["semantic"] + e["literal"])
    assert ev.REDACTED in ev.render_report(report)


# ------------------------------------------------------------------ R6 literal baseline is an approximation


def test_the_document_literal_baseline_is_a_casefold_approximation_of_the_sql_predicate():
    # Boundary: Python casefold maps the German sharp s to "ss"; PostgreSQL icontains (lower() based) does not.
    # The fixture baseline therefore finds this document for a query the shipped route would miss.
    record = ev.Record(
        "document", "d-x", "ana", "household_shared", "active", "Straße", "Plan der Straße"
    )
    index = FixtureIndex([record], RecordingStub())
    assert ids(index.literal(ANA, "STRASSE")) == ["d-x"]
    assert "STRASSE".lower() not in "straße".lower()  # what a lower()-based predicate would see
    assert "casefold" in ev.LITERAL_CASEFOLD_NOTE and "approximat" in ev.LITERAL_CASEFOLD_NOTE


def test_the_curated_fixtures_do_not_exercise_the_casefold_lower_difference():
    # The comparison is only claimed for these fixtures: on every fixture string and query, casefold and
    # lower() agree, so the baseline's result does not depend on the difference described above.
    records = fixture_records()
    strings = [r.title for r in records] + [r.text for r in records] + [r.kind for r in records]
    strings += [c.query for c in CASES] + list(matrix_queries(records))
    assert [s for s in strings if s.casefold() != s.lower()] == []


def test_the_report_states_the_literal_baseline_approximation():
    report = ev.run_evaluation()
    assert ev.LITERAL_CASEFOLD_NOTE in report["limitations"]
    assert report["criteria"]["E2"]["literal_baseline_note"] == ev.LITERAL_CASEFOLD_NOTE
    assert "casefold" in ev.render_report(report)


# ------------------------------------------------------------------ parity with the real predicates


def test_authorization_constants_equal_the_shipped_ones():
    assert ev.MEMORY_SHARED == memory.SHARED
    assert ev.MEMORY_ALLOWED == memory.ALLOWED
    assert ev.DOCUMENT_SCOPES == {"household_shared", "member_a_private", "member_b_private"}
    assert ev.MEMORY_ALLOWED | {"technical_admin"} == identity.SCOPES


def test_the_authorization_rule_agrees_with_the_real_sql_predicates(auth_store):
    now = identity.now_utc()
    grants = {
        "alice": ["member_a_private", "parents_child", "technical_admin"],
        "bob": ["household_shared"],
    }
    with auth_store.begin() as db:
        users = {u.slug: u for u in db.scalars(select(User))}
        for slug, scopes in grants.items():
            for scope in scopes:
                set_scope(db, users[slug], scope, True)
        stamp = {"created_at": now, "updated_at": now}
        for owner in users.values():
            for scope in sorted(ev.MEMORY_ALLOWED | {"technical_admin"}):
                db.add(
                    MemoryRecord(
                        id=uuid.uuid4(),
                        owner_id=owner.id,
                        scope_key=scope,
                        kind="preference",
                        state="active",
                        revision=1,
                        title=f"{owner.slug}/{scope}",
                        content={"text": "synthetic"},
                        source_type="manual",
                        source_reference="synthetic",
                        assessment="confirmed",
                        **stamp,
                    )
                )
            for scope in sorted(ev.DOCUMENT_SCOPES):
                db.add(
                    DocumentRecord(
                        id=uuid.uuid4(),
                        owner_id=owner.id,
                        scope_key=scope,
                        state="active",
                        revision=1,
                        title=f"{owner.slug}/{scope}",
                        filename="synthetic.txt",
                        source_reference="synthetic",
                        content_text="synthetic",
                        sha256="0" * 64,
                        byte_size=9,
                        reviewed=True,
                        **stamp,
                    )
                )
        db.flush()
        for slug, user in users.items():
            scopes = identity.memberships(db, user)
            actor = ev.Actor(str(user.id), frozenset(scopes))
            sql_memory = {
                row.title
                for row in db.scalars(select(MemoryRecord).where(*memory.visible(user, scopes)))
            }
            pure_memory = {
                f"{slug2}/{scope}"
                for slug2, owner in users.items()
                for scope in sorted(ev.MEMORY_ALLOWED | {"technical_admin"})
                if ev.authorized(
                    actor,
                    ev.Record(
                        "memory", "x", str(owner.id), scope, "active", "", "", expires_at=None
                    ),
                    now,
                )
            }
            assert sql_memory == pure_memory, slug
            sql_documents, pure_documents = set(), set()
            for scope in sorted(ev.DOCUMENT_SCOPES):
                if scope not in scopes:
                    continue
                sql_documents |= {
                    row.title
                    for row in db.scalars(
                        select(DocumentRecord).where(*documents.visible(user, scope))
                    )
                }
            for slug2, owner in users.items():
                for scope in sorted(ev.DOCUMENT_SCOPES):
                    record = ev.Record("document", "x", str(owner.id), scope, "active", "", "")
                    if ev.authorized(actor, record, now):
                        pure_documents.add(f"{slug2}/{scope}")
            assert sql_documents == pure_documents, slug
            assert sql_memory and sql_documents
