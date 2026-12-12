# Tasks

- [x] Contract with measurable criteria before code (`docs/SEMANTIC_SEARCH_EVALUATION.md`)
- [x] Fixtures: FR/ES/EN documents and Memory, three actors, stale and forbidden records
- [x] Deterministic lexicon stub, ephemeral index (authorize, then embed, then score), literal baseline
- [x] Evaluation report with criteria, per-case results, baseline comparison and limitations
- [x] Tests: relevance, literal comparison, no-match, ranking, top-k, scope leakage, stale, determinism, egress
- [x] Sensitivity tests: broken index variants fail the criteria
- [x] SQLite parity test of the authorization rules against the real predicates
- [x] Spec, plan, tasks cross-check and convergence
- [x] Review correction E8: cross-seed subprocess test uses fixed, different seeds without `-I`, seed-sensitive probe
- [x] Review correction E6: per-actor embedder tracking, new mutation test, redacted failure reports, negative assertions
- [x] Review correction R6: document literal baseline qualified as a casefold approximation; boundary test
- [ ] `make check` clean in one run on this machine (not met: backend step fails with the 51 failures and 652 errors listed in convergence)
- [ ] Independent review of what the evaluation proves (A4)
- [ ] Documentation and status records (A6 step)
- [ ] Owner decisions on the open questions in `spec.md`
- [ ] Owner acceptance
