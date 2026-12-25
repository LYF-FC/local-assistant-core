# Tooling 005 — plan

Two test files, no product code.

1. `backend/tests/work_storage_helpers.py`: add `WITHDRAWAL_LOCKED_TABLES` (same eight tables as `_begin`) and
   `quiet_background_maintenance(db)`; call it at the start of `storage_case` (R1).
2. `backend/tests/integration/test_work_source_withdrawal_postgres.py`: one test holding `LOCK TABLE work.draft_revisions IN
   SHARE UPDATE EXCLUSIVE MODE` from a second connection, expecting `LockNotAvailable`, then asserting the reloption is set on
   all eight tables (R2, R3).
3. Not done on purpose: retry, sleep, timeout or product lock changes (R4).

Verification plan: ruff, `make check` (PostgreSQL tests are skipped on this host), then hosted CI for the PostgreSQL lane.
