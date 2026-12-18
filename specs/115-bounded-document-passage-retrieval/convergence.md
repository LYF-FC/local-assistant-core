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

- Real PostgreSQL: the new `test_candidate_authorization_and_account_isolation_on_real_postgres` and the existing restricted answer tests. The new test was written but never executed anywhere, so even its syntax against a live database is unproven.
- Correction after the first exact-head PostgreSQL run (2 failed, 1 error): the new test turned the model on and also installed a selector that fails the test, so dispatch reached it, the test failed before its cleanup, and its active shared record then appeared in the existing `test_runtime_originals_versions_search_citations_and_scrub` listing. The retrieval code was not the cause. The test now leaves the model disabled (source-only) and forgets everything it created in a `finally`. This fix has not been run against PostgreSQL here (no Docker on this machine); the rerun of both affected tests and the full exact-head check is still required.
- Browser: no new browser test was added, so `scripts/test-containers.sh` was not changed. The existing `frontend/e2e/answers.spec.ts` was not run; its scripted selector always cites source 1, so the ranking order of several uploaded documents could change which quotation it sees; I read the spec but did not run it, so it needs a hosted run.
- Any local model, Qwen4 or relay. The scripted fixture proves API and citation behaviour only.
- Compose, the Mini trial, real documents, family acceptance.

## Remains

1. Disposable PostgreSQL run (T9) and a hosted CI browser run (T10).
2. The separate relay review and the owner's answers to the open questions in `spec.md`; then the Qwen4 pin and the synthetic Mini trial (T11).
3. Master, register, roadmap and feature overview entries for this slice are updated in the A6 step.

## Risks

- Ranking quality is lexical: a question phrased with different words than the source finds nothing and says so. One trailing-`s` fold is the only stemming.
- Candidates beyond 200 documents or 4 million characters are not read; the response flags it, but a user may still miss a document in a very large archive.
- Multiple passages from one document change what the screen shows (up to eight quotation cards); layout on mobile with eight cards was not looked at.
