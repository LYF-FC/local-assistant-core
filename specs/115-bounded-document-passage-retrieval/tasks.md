# Tasks: spec 115

Order: spec, plan and tasks first, then code, then convergence.

- [x] T1 Write spec.md (contract, local-model configuration, relay investigation, open questions) and plan.md.
- [x] T2 `document_retrieval.py`: fold, stem, terms, needed-term table, ranking, caps.
- [x] T3 `document_answers.select_sources()` and its use in `prepare()`; additive `retrieval` response and audit keys.
- [x] T4 Web parser (eight sources, repeated document and range rejected), help text, unit test.
- [x] T5 Pure retrieval tests.
- [x] T6 API tests on SQLite for the scenarios in the spec; existing answer and isolation tests kept passing.
- [x] T7 PostgreSQL candidate authorization and account isolation test (written; needs a disposable database).
- [x] T8 `docs/DOCUMENT_ANSWERS.md` retrieval paragraph.
- [ ] T9 Real PostgreSQL run of T7 and of the existing restricted answer tests (not run by the author; an A5 pass is reported in A4's review and unconfirmed here; hosted CI result not recorded).
- [x] T12 Regression for a source updated, forgotten, unreviewed or moved out of scope between ranking and locking (A4 follow-up, SQLite).
- [ ] T10 Existing browser answer specification run in hosted CI (not run here; no new browser test).
- [ ] T11 Separate review of the answer relay, then the Qwen4 pin, then the synthetic Mini trial (owner and A5).

## Cross-check of spec, plan and tasks

Every numbered item of "What changes" in the spec has a task (items 1 to 5 in T2/T3, 6 and 7 in T3, 8 unchanged code). The test table matches T5 to T7 and the unrun levels match T9 to T11. The plan lists no file the tasks omit.
