# Plan: spec 123

- `backend/app/document_retrieval.py` (pure): `rank(documents, question)` returns `Ranking(matches, capped, unmatched, ambiguous)`; `spread()` gives the best places with a context; `select(matches, fits)` chooses the parts under a caller-supplied size test.
- `backend/app/document_answers.py`: `select_sources()` calls both, then locks, rebuilds and compares exactly as before.
- `answer_adapter.py` adds the document title for the answers task; `local_answer_transport.py` numbers lines, holds the answers instruction and the context check; `answer_model_relay.py` accepts exactly the new source shape and limits.
- `frontend/src/answers-api.ts`, `AnswersPanel.tsx`: 400-line parts, the `retrieval` report, budget choices.
- `scripts/synthetic-answer-model.py`: the fixture cites the first line that mentions a total instead of the first line, because a whole document now starts at line 1.

- `ANSWER_SYSTEM` judges sources by title and text together (see the spec clarification). `backend/tests/test_answer_system_wording.py` pins the wording; `scripts/answers-prompt-check.py` runs 13 synthetic cases on the local model and is not part of CI.

| Choice | Reason | Risk |
|---|---|---|
| 16,384 bytes | about 5,000 to 8,000 tokens, inside the default 16,384-token context | slower first token; measure on the Mini |
| Fixed vocabulary in code | deterministic, reviewable, no index or model | must be extended by hand |
| API and relay must be deployed together | the relay refuses any other request shape | an old relay with a new API answers `unavailable`, never wrongly |
