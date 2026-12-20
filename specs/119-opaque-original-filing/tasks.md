# Tasks: spec 119

`[x]` means the work was done; `[ ]` means it was not. Test levels are in `convergence.md`.

- [x] T1 Read AGENTS.md, SPEC_KIT.md, the constitution, Specs 112, 114 and 117, the A2 discovery, the filing, worker, folder-destination and profile code, and the filing migrations.
- [x] T2 Find whether the slice can avoid a schema change. Result: it cannot (`butler_seal_filing()` INSERT rule, migration 0039); documented in spec.md.
- [x] T3 `spec.md` (with clarifications and open questions), `plan.md`, `tasks.md`, `convergence.md` (design commit `4ba59dd`).
- [x] T4 Owner decision on migration `0055_filing_opaque_original`: given, relayed in the implementation brief `t_7e142568`; recorded in spec.md.
- [x] T5 Migration `0055` with refuse-on-downgrade (written; not run against PostgreSQL).
- [x] T6 `filing.py`: purpose digest, eligibility, models, `request_original`; `consent_authorizes`.
- [x] T7 `filing_routes.py`: `POST /request-original`.
- [x] T8 `filing_worker.py`: original branch of `inspect`.
- [x] T8a `documents.py`: scrub filings when a document is forgotten (found while writing T9: an original has no review to scrub it).
- [x] T9 In-process tests `backend/tests/test_filing_original.py` (consent, cross-purpose, stale/revoked/restore, wrong owner/root, collision, replay, retry, request limit, invoice journey unchanged, no extraction, forgetting, migration text). Ran: pass.
- [x] T10 Frontend: API client, wording, `OriginalFilingPanel`, mount, vitest. Ran: pass.
- [x] T11 Browser specs written and switched on: mocked-API spec in the hosted-CI step for the mocked specs; real-stack negative spec in `scripts/test-containers.sh`. **Not run** (browser tests do not run in the authoring environment).
- [x] T12 PostgreSQL module (fresh `ws` database only): seal accepts and refuses, runtime role, downgrade refusal and round trip, `alembic check`, no new grant, revoked/restored authority, wrong root, collision, retry. Written; **not run**.
- [x] T13 `make check` on the implemented head; cross-check of spec, plan, tasks, code and tests; final `convergence.md`.
- [ ] T14 A5: recorded Mini browser case with a synthetic restricted PDF and the PostgreSQL negative cases; A4: review of the exact head.
- [ ] T15 A6: gate, register and derived views.
- [ ] T16 A1: final PR review and merge; then, separately, the private owner-authorized walkthrough with the actual PDF. Owner acceptance is separate.
