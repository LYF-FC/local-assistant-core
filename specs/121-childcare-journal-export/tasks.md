# Tasks — parent-only journal export (Spec 121 S1)

Written after a first code draft (see convergence.md). `[x]` = done and run here; `[~]` = written, not run here.

- [x] 1.1 spec.md (clarifications, requirements, open questions).
- [x] 1.2 plan.md and this file; read against each other and the code.
- [x] 2.1 `export_journal` and `export_bytes` in `app/care_journal.py`.
- [x] 2.2 `POST /export` in `app/care_routes.py`.
- [x] 2.3 Route inventory entry and matrix wording in `backend/tests/`.
- [x] 3.1 SQLite route tests `tests/test_care_export.py`.
- [~] 3.2 PostgreSQL tests `tests/integration/test_care_export_postgres.py` (cannot run here).
- [x] 4.1 `exportJournal` in `care-api.ts` with unit tests.
- [x] 4.2 "Export journal" button in `CarePanel.tsx`.
- [~] 4.3 Browser case in `e2e/care-journal.spec.ts`; fixture `check` additions; `scripts/test-containers.sh` already runs the file (cannot run here).
- [x] 5.1 `make check` was run; result in the handoff.
- [x] 5.2 Cross-check and convergence.md.
