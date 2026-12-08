# Spec 095 — convergence

Branch engineering on `codex/muse-spec095-durable`, based on `061128e`. Synthetic data only. Not merged, verified or accepted.

## Contract to evidence

- States, boundaries, skew, one row per worker, loop-only beats, write failure, authority, stale receipt, audit withholding: `backend/tests/test_operations_worker_status.py` (SQLite, run).
- Restricted role, closed catalogue, real `--loop` process, new connection, second administrator: `backend/tests/integration/test_operations_worker_status_postgres.py` (**not run**).
- Migration round trip, audit classification, restore and grants: `test_migrations.py`, `test_audit_summary_postgres.py`, `scripts/test-db-restore.sh` (**not run**).
- Client parser: `frontend/src/operations-worker-api.test.ts` (run).
- UI journey: `frontend/e2e/calendars.spec.ts`, already enabled in `scripts/test-containers.sh` by `BUTLER_CALENDAR_BROWSER_TESTS=1` (**not run**).

## Checks run on the developer Mac

- `make check`: the backend step reports 2552 passed, 51 failed and 652 errors, the counts recorded for this host's known failures in recovery-set, recovery-staging and calendar-fetch tests. It stops there.
- `make frontend policy`: passed (`test_mvp01_owner.py` skips 5).

## Not done

- No PostgreSQL, browser, container or hosted CI run; no real-host observation.
- No `PROJECT_MASTER.md`, decision or register edit (owner only).
- Revision `0042_worker_heartbeats` collides with unmerged spec 093 (`0042`) and 094 (`0043`). Whichever merges later must renumber and re-chain, including the audit read-event list, the head assertions and `test-db-restore.sh`.
