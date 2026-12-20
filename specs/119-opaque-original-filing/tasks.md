# Tasks: spec 119

`[x]` means the work was done; `[ ]` means it was not. Test levels are in `convergence.md`.

- [x] T1 Read AGENTS.md, SPEC_KIT.md, the constitution, Specs 112, 114 and 117, the A2 discovery, the filing, worker, folder-destination and profile code, and the filing migrations.
- [x] T2 Find whether the slice can avoid a schema change. Result: it cannot (`butler_seal_filing()` INSERT rule, migration 0039); documented in spec.md.
- [x] T3 `spec.md` (with clarifications and open questions), `plan.md`, `tasks.md`, `convergence.md`.
- [ ] T4 **Owner decision** on migration `0055_filing_opaque_original` (blocks T5-T13).
- [ ] T5 Migration `0055` with refuse-on-downgrade.
- [ ] T6 `filing.py`: purpose digest, eligibility, models, `request_original`; `consent_authorizes`.
- [ ] T7 `filing_routes.py`: `POST /request-original`.
- [ ] T8 `filing_worker.py`: opaque branch of `inspect`.
- [ ] T9 In-process tests `backend/tests/test_filing_original.py` (consent, cross-purpose, stale/revoked/restore, wrong owner/root, collision, replay, retry, invoice journey unchanged, no extraction).
- [ ] T10 Frontend: API client, `OriginalFilingPanel`, mount, wording, vitest.
- [ ] T11 Mocked-API browser spec, switched on in the CI step that runs the mocked specs.
- [ ] T12 PostgreSQL module (fresh `ws` database only): trigger accepts and refuses, runtime role, downgrade refusal, `alembic check`.
- [ ] T13 `make check` on the implemented head; cross-check spec, plan, tasks, code and tests (analyze); final `convergence.md`.
- [ ] T14 A5: recorded Mini case with a synthetic restricted PDF and the PostgreSQL negative cases; A4: review of the exact head.
- [ ] T15 A6: gate, register and derived views.
