# Convergence: spec 123

Branch `claude/spec-123-document-first-answers`, base `423f0ec5`. Nothing here is merged, activated, accepted or run on a real model.

## First real-model trial failed

The first trial of #170 on the pinned Qwen4 (two runs each, same evidence digest) returned insufficient for the Spanish question about the Sol Norte invoice that base `423f0ec` answered. Cause: `ANSWER_SYSTEM` told the model to use only sources whose document is the one asked about, and the model judged that by the generic title, which does not hold the company. Fix: judge by title and text together (see the spec clarification). The wording comes from a prompt comparison A1Claude ran outside this worktree: 12 of 12 synthetic questions passed on Qwen4 against 10 of 12 for the old wording, including wrong company, wrong year and unanswerable. That result is theirs and was not reproduced here.

Implemented in this slice: the new sentence, `backend/tests/test_answer_system_wording.py` and `scripts/answers-prompt-check.py` (the 12 questions plus one conflict of two reviewed documents with different totals). The invoice task prompt is unchanged.

Not run: `scripts/answers-prompt-check.py` and any real-model trial. This environment cannot reach the model; A1Claude reruns them. The conflict case has never been run on any model.

## Order of work

The defect was reproduced first and the design was agreed with the owner in outline on 24 December 2026. The code was written before these four documents, which describe it as built; the usual order was not followed.

## Ran where this was written

- The pure tests (`test_document_retrieval.py`, `test_answer_retrieval_quality.py`): passed. The first run of the 41-question gate failed two questions; the synonym weight went from 0.5 to 0.7 and two vocabulary lines were added. The held-out list then reached 14 of 16 and was not tuned further, apart from adding the function word `quand`.
- `ruff format`.

## Found by hosted CI

At `18beaf78` one existing test failed on SQLite and PostgreSQL (`test_answers_exclude_foreign_private_sources_alone_and_mixed`): `unmatched` repeated the asker's own words, and the test refuses any response that contains a marker of a withheld document. Nothing about the document was disclosed, but the response now carries word positions and the test is unchanged. Every other backend and PostgreSQL test passed at that commit.

## Not run where this was written

The backend route suites, PostgreSQL, the frontend suite and build, containers and browsers (no package network). Hosted CI on the pull request is the evidence for those; see its checks. No real model, no Mini, no real document.
