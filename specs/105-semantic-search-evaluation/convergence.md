# Spec 105 convergence

Branch engineering on `codex/muse-spec105-durable`. Not pushed, not merged, not verified on a host, not
accepted by the owner. Synthetic data only. The slice brief is a delegated planner brief, not an owner
decision. The result is evaluation evidence about a deterministic stub, nothing more.

## Implemented

- Contract with measurable criteria E1..E9, written before the code: `docs/SEMANTIC_SEARCH_EVALUATION.md`.
- `backend/tests/semantic_eval_support.py`: standard-library-only evaluation. Fixture records (10 document
  excerpts, 12 Memory records in several scopes), three actors, the authorization rule, a lexicon stub
  (FR/ES/EN), an ephemeral in-memory index that authorizes, then embeds, then scores, a literal baseline,
  metrics and a text/JSON report with limitations. `python3 -I backend/tests/semantic_eval_support.py` prints it.
- `backend/tests/test_semantic_eval.py`: 70 tests in the default (non-integration) lane, so inside `make check`.

No change under `backend/app`, no route, migration, grant, dependency, frontend or script. A migration or grant
is not needed; a later persistent index would need both, which await owner approval.

## Consistency check of spec, plan, tasks and contract

- Spec R1..R8 each map to code and tests: R3 and R4 to the index, the recording-embedder and prefix tests; R5 to
  the refused-scope tests; R6 to the baseline tests; R7 to the report test; R8 to the default lane and the
  SQLite parity test.
- Plan item 4 (determinism and egress) is covered by the cross-seed subprocess test and the stdlib-import and
  blocked-network tests.
- Three adjustments while implementing, all within the contract: expected order of case p10 was corrected after
  hand-computing the cosine of `doc-01` (the engine was right, the first expectation wrong); Memory fixtures
  use kind `preference` in the parity test because the table forbids `fact`; the report's own leakage check
  uses the hand-written oracle `EXPECTED_VISIBLE`, which a test also compares with the rule.
- `tasks.md` is updated to this state below.

## Tested, as separate facts

Run here on macOS, SQLite lane:

- `tests/test_semantic_eval.py`: 70 passed; with `test_library_search.py` and `test_record_search.py`, 135
  passed (`--allow-unix-socket`, as `make` passes it).
- Sensitivity: ten deliberately broken engines (no scope filter, embed-before-filter, embedding what another actor may read before filtering, ignoring state or
  expiry, indexing an old revision, reversed tie order, no threshold, ignoring or not validating `top_k`,
  accepting any scope) each fail the matching criterion. Changing the document sharing rule in the evaluation
  made the SQL parity test fail; the change was reverted.
- Ruff check and format check over `backend` and `pdf-worker`: clean. `make policy`: passed.
- `make check`: **did not pass here**. The backend step ended with 51 failed, 2968 passed, 652 errors, the same
  counts earlier slices recorded on this host (recovery-set, recovery-staging and one calendar-fetch test, the
  macOS environment variable `__CF_USER_TEXT_ENCODING`). None is in a file this slice touches, but I did not
  rerun them on the base commit, so that they fail there too is an inference. Make stopped at the backend step,
  so `make frontend` was not run; no frontend file changed.

Not run: PostgreSQL integration tests (no database test was added or needed), browser tests (none added; no
frontend change, so nothing to switch on in `scripts/test-containers.sh`), hosted CI.

## Review correction (PR #140 findings E8, E6, R6)

Fixture-only; nothing under `backend/app`, no migration, grant or runtime search change.

- E8: the old subprocess test used `python -I`, which ignores `PYTHONHASHSEED`, so the seeds had no effect. It
  now runs `-s -P` children with fixed seeds 0, 1 and 4242, asserts `sys.flags.ignore_environment == 0`, that the
  `hash('seed-probe')` observation differs across the three seeds and repeats for seed 1, and that the
  canonical report bytes are identical.
- E6: `RecordingStub` records (actor, query index, text); E6 fails if any record text is embedded for an actor
  who may not read it (not only texts nobody may read), and fails for an embedder that does not track calls. New
  mutation `EmbedsWhatAnotherActorMayRead` fails E6. Case hit lists in the report keep only rank for a hit the
  actor may not read (`[redacted]`); criteria diagnostics give actor, query index and rank, never an id, title
  or text. Negative assertions check canonical and rendered forms for four failing engines. Denied-scope and
  stale-data tests are unchanged and pass.
- R6: documents' literal baseline is stated as a fixture approximation of the SQL `icontains` predicate
  (Python `casefold` differs from PostgreSQL `lower()`, e.g. `ß`); Memory uses the same `casefold` as the
  product. Boundary test (`Straße`/`STRASSE`) and a test that no curated fixture string differs between
  `casefold` and `lower()`. The behavior of the real PostgreSQL predicate was not measured here.
- Run here (SQLite lane): the three search-related files, 135 passed; `ruff check` and `ruff format` clean.
  Not run: PostgreSQL, browser tests (none added), hosted CI.

## What the evaluation does and does not prove

Proves: on these fixtures the contract criteria hold for the stub, authorization precedes scoring, forbidden
and stale records never surface, and results are repeatable. The literal baseline finds one case the stub
cannot (an exact identifier). Does not prove: anything about a real embedding model, real-sized data, latency,
a persistent index, or the real routes (the parity test covers only the identity and scope predicates).

## What remains

Open questions 1..7 in `spec.md` (model, persistent index with its migration and grants, thresholds, blank
query behavior, any user-visible mode, next library, language set) are unanswered by the owner. Independent
review (A4), status and register records (updated in the A6 step), and owner acceptance are outstanding.
