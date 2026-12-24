# Convergence: spec 123

Branch `claude/spec-123-document-first-answers`, base `423f0ec5`. Nothing here is merged, activated, accepted or run on a real model.

## Order of work

The defect was reproduced first and the design was agreed with the owner in outline on 24 December 2026. The code was written before these four documents, which describe it as built; the usual order was not followed.

## Ran where this was written

- The pure tests (`test_document_retrieval.py`, `test_answer_retrieval_quality.py`): passed. The first run of the 41-question gate failed two questions; the synonym weight went from 0.5 to 0.7 and two vocabulary lines were added. The held-out list then reached 14 of 16 and was not tuned further, apart from adding the function word `quand`.
- `ruff format`.

## Not run where this was written

The backend route suites, PostgreSQL, the frontend suite and build, containers and browsers (no package network). Hosted CI on the pull request is the evidence for those; see its checks. No real model, no Mini, no real document.
