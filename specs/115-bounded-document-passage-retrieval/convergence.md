# Convergence: spec 115

Base `main` 93d4a6c. Branch engineering only. Nothing here is merged, accepted or run on a real model.

## Implemented

| Spec item | Where |
|---|---|
| Folded, stemmed terms, stop words, needed-term table, ranking, candidate caps | `backend/app/document_retrieval.py` |
| Authorized candidate read, byte-budgeted selection, lock, rebuild and compare, additive `retrieval` and audit keys | `backend/app/document_answers.py` (`select_sources`, `prepare`, `response`) |
| Web parser for eight sources and repeated document and range, help text | `frontend/src/answers-api.ts`, `frontend/src/AnswersPanel.tsx` |
| Description of the new retrieval | `docs/DOCUMENT_ANSWERS.md` |
| Local-model configuration and relay investigation | `spec.md` only; no code, Compose file or setting was added |

Unchanged: the route, `dispatch()`, `validate_selection()`, the adapter and transport, the invoice relay, Compose files, migrations and grants. No database change, so no owner approval of one is pending.

## Tested, and at which level

Run in this worktree on macOS with SQLite test databases:

- `ruff check` and `ruff format --check` on `backend` and `pdf-worker`: clean.
- `pytest -m 'not integration'` (whole backend): 3262 passed, 51 failed, 652 errors. All failures and errors are in `test_recovery_set_*`, `test_recovery_staging` and one in `test_calendar_fetch`, code this slice does not touch; the visible causes are fixture setup errors and a macOS-only environment variable (`__CF_USER_TEXT_ENCODING`) in subprocess environments. I did not run the base commit to prove they fail there too, so "not caused by this change" rests on the files they exercise, not on a baseline run.
- Answer, retrieval, isolation, semantic, operations and MVP selections of the same run: 323 passed, plus one recovery fixture error in the keyword match.
- New: `test_document_retrieval.py` (pure functions) and `test_document_answers_retrieval.py` (route on SQLite, scripted selector); existing `test_document_answers.py` and `test_documents_isolation.py` pass unchanged. The first draft of the rule that a two-term question needs two terms broke the isolation test; the rule was relaxed (spec clarification 2) rather than the test changed.
- Frontend: `npm test` 1420 passed (one added), `npm run build` built.
- `make policy` targets (repository check, CI scope, owner and preflight scripts, readiness, recording tests): passed.
- `make check` as a whole was started once and stopped at the backend step for the failures above; the frontend and policy targets were then run separately as listed.

## Not run

- Real PostgreSQL by the author: none. The new `test_candidate_authorization_and_account_isolation_on_real_postgres` and the existing restricted answer tests were written here but not executed on this machine (no Docker).
- Later PostgreSQL evidence, reported by others and not re-run by the author: a first exact-head PostgreSQL run failed (2 failed, 1 error) because the new test turned the model on and installed a selector that fails the test, so dispatch reached it, the test failed before its cleanup, and its active shared record then appeared in the existing `test_runtime_originals_versions_search_citations_and_scrub` listing. The retrieval code was not the cause. The test now leaves the model disabled (source-only) and forgets everything it created in a `finally`. A4's review of head 4411fd7 cites A5's `validate.log` for that head as recording a pass of the PostgreSQL integration suite on a disposable database; A4 did not check it independently and the author did not inspect it. Treat that as unconfirmed by this document.
- Hosted CI for this branch: no result is recorded here; it is neither claimed passed nor failed.
- Browser: no new browser test was added, so `scripts/test-containers.sh` was not changed. The existing `frontend/e2e/answers.spec.ts` was not run; its scripted selector always cites source 1, so the ranking order of several uploaded documents could change which quotation it sees; I read the spec but did not run it, so it needs a hosted run.
- Any local model, Qwen4 or relay. The scripted fixture proves API and citation behaviour only.
- Compose, the Mini trial, real documents, family acceptance.

## Remains

1. Confirmation of the disposable PostgreSQL pass at the final head (T9) and a hosted CI run including the browser specification (T10).
2. The separate relay review and the owner's answers to the open questions in `spec.md`; then the Qwen4 pin and the synthetic Mini trial (T11).

## Follow-up after A4's review of 4411fd7

- Added `test_source_changed_between_ranking_and_locking_is_rejected` (SQLite, four cases: updated, forgotten, unreviewed, moved to another scope). It writes to the row inside `document_retrieval.rank`, after the ranking read and before the lock, without touching the request's already loaded rows, which is what another committed transaction looks like. It asserts 409, no `sources`, no quoted text in the body, no model call, an `answers.sources_changed` audit event and no `answers.prepared` event. It passed (17 in the file).
- Mutation check by the author: disabling `sources != chosen` fails the "updated" case; the other three cases are also caught by the `row is None` branch. Replacing that branch with `continue` alone is still caught by the comparison, so the two checks overlap. Both mutations were reverted; no application code changed.
- No application bug was found, so no code outside the test changed.
- Not changed, still open from A4: `retrieval.candidates` counts `min(rows read, 200)` and so can overstate when the 4-million-character cap stops ranking early; one newest document over 4 million characters gives `no_sources` with `capped: true`, with no route-level test.
- Passage fitting, stated exactly: passages are taken in rank order (at most eight, three per document); a passage that does not fit the remaining byte budget is skipped and later, smaller ones may still be taken; 413 `answers.context_limit` is returned only when something matched but no matched passage fits at all.

## Risks

- Ranking quality is lexical: a question phrased with different words than the source finds nothing and says so. One trailing-`s` fold is the only stemming.
- Candidates beyond 200 documents or 4 million characters are not read; the response flags it, but a user may still miss a document in a very large archive.
- Multiple passages from one document change what the screen shows (up to eight quotation cards); layout on mobile with eight cards was not looked at.
