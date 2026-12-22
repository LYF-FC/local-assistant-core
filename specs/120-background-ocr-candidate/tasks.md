# Tasks: spec 120 (provisional number)

`[x]` means the work was done; `[ ]` means it was not. Test levels are in `convergence.md`.

- [x] T1 Read AGENTS.md, SPEC_KIT.md, the owner record, the handoff, the PDF OCR contract, the filing worker, the documents module, the runtime role and migrations 0025, 0044, 0049 and 0055.
- [x] T2 spec.md (with clarifications and open questions), plan.md and tasks.md written before the code.
- [x] T3 Limits and gate: `upload_limits.py`, `config.py`.
- [x] T4 Parser: `guard.c`, `worker.py`, `pdf_ingestion.py`. **`guard.c` not compiled and `OCR2` not run against the real confined parser.**
- [x] T5 Migration `0056`, model, runtime role grants. **Written; not run against PostgreSQL; awaits owner approval of its concrete form.**
- [x] T6 `ocr_jobs.py` (with the worker CLI), routes, leakage-inventory classification.
- [x] T7 In-process tests `backend/tests/test_ocr_jobs.py` (28). Ran: pass.
- [x] T8 PostgreSQL module `backend/tests/integration/test_ocr_jobs_postgres.py` (fresh databases only). Written; **not run** (second fix after A1's log on `d1b4ff2`: marked results in the validator tests, application clock instead of raw timestamp updates).
- [x] T9 Frontend client, panel, vitest. Earlier run passed. The `parseExtraction` marker rule and its vitest case were added afterwards: **not run** in the follow-up session (npm was not permitted there).
- [x] T10 Stack override, cases script, browser spec switched on in `scripts/test-containers.sh`, evidence script. **Not run** (no Docker, Playwright, PostgreSQL here); the container script was not syntax-checked.
- [x] T11 `docs/PDF_OCR.md`; head references moved to `0056`.
- [x] T12 `make policy`, ruff, frontend tests and build, repository checks; document cross-check; `convergence.md`. The full backend suite has 52 failures and 652 errors in recovery-set and environment tests in this macOS environment (see convergence.md), so `make check` as a whole did not finish green here.
- [ ] T13 A4/A5 exact-candidate checks (PostgreSQL, browser phase, Mini timings with setup distinguished, restart, retries, 12-page and over-cap cases). Pending.
- [ ] T14 Owner: confirm the concrete migration (including the validator change) and grants. A8: confirm the number. A6: records. A1: review and merge. Owner acceptance is separate.
