# Spec 095 — convergence

Branch engineering on the PR #124 branch. Synthetic data only. Not merged, verified on a host or accepted. Owner approval of the new grant and audit classification is pending (see spec.md).

## Contract to evidence

- States, boundaries, skew, one row per worker, loop-only beats, write failure, authority, stale receipt, audit withholding: `backend/tests/test_operations_worker_status.py` (SQLite).
- Restricted role, closed catalogue, real `--loop` process, new connection, second administrator: `backend/tests/integration/test_operations_worker_status_postgres.py`.
- Migration round trip from 0043, audit classification, grants: `test_migrations.py`, `test_audit_summary_postgres.py`.
- Restore: `scripts/test-db-restore.sh` seeds a heartbeat row, checks it survives the restore, and asserts `butler_runtime` has SELECT, INSERT and UPDATE but not DELETE or TRUNCATE on `worker_heartbeats`.
- Client parser (including the age-versus-stamps check): `frontend/src/operations-worker-api.test.ts`.
- UI journey: `frontend/e2e/calendars.spec.ts`, enabled in `scripts/test-containers.sh` by `BUTLER_CALENDAR_BROWSER_TESTS=1`.

Run results are recorded in the pull request's checks, not here.

## Not done

- No real-host observation, alerting or polling.
- No decision record yet for the runtime-role write grant and the `operations_read` classification.
- The wording "Alive" means a heartbeat recorded within 360 s; the section header and footer carry that caveat.
- The API and workers share `butler_runtime`, so a compromised API process could forge a heartbeat.
- Compose runs the calendar worker once, so it reads `never_observed` there; see Limits in spec.md.
