# Plan: spec 115

Written before the code, from [spec.md](spec.md).

## Design

- New pure module `backend/app/document_retrieval.py`: `fold`, `stem`, `search_terms`, `needed`, `rank(documents, question)` returning ranked `Passage`s and the cap flag. No imports from the app, so it cannot reach the database or the network.
- `backend/app/document_answers.py`: `select_sources(db, user, body)` reads the authorized candidate rows (existing `visible`, active, reviewed conditions, deferred `extraction_json`), ranks them, builds the evidence list under the byte budget with the existing `evidence()`, locks the chosen rows with the same conditions, rebuilds and compares, and returns `(sources, candidates, capped)`. `prepare()` calls it; everything after it (session check, plan, audit, status) is unchanged apart from the two additive metadata keys and the `retrieval` response key.
- `dispatch()`, `validate_selection()`, `answer_adapter.py`, `local_answer_transport.py` and the route are not changed.
- Web: `frontend/src/answers-api.ts` accepts eight sources and rejects only a repeated document and line range; `AnswersPanel.tsx` help text; unit test.
- `docs/DOCUMENT_ANSWERS.md` describes the new retrieval behaviour. The master, register, roadmap and feature overview are updated in the A6 step.

## Decisions and risks

| Choice | Reason | Risk |
|---|---|---|
| Fold in Python over at most 200 documents | portable, no migration, no index | archives beyond the cap are not searched; disclosed in the response |
| Window starts at the matching line, four lines | keeps `start_line` of existing tests and the UI line limit (under eight) | a label above the match is not included |
| Order by round, then score | spreads passages across documents as the brief asks | a document with three strong passages shows fewer than it could |
| Token equality instead of substring | stops `total` matching `subtotal` | a plural `es` or a verb form is not folded |
| Lock after ranking, compare | avoids `FOR SHARE` on up to 200 rows | a changed row gives 409 and the user asks again |
| No relay built | the brief requires a separate review first | the Qwen4 answer proof cannot run in Compose yet |

## Checks planned

`ruff` and the non-integration backend tests with coverage, frontend `npm test` and build, `make check` policy targets. PostgreSQL and browser tests are written or left as they are and reported as not run.
