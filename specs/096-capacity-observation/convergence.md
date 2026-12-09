# Spec 096 — convergence

Branch engineering. Synthetic data only. Not merged, verified or accepted. Based on `main` after PR #124 (spec 095). Migration `0045_capacity_observations` on `0044_worker_heartbeats`.

## Contract to evidence

- States, boundaries, skew, one row per category, range and probe/write failure, authority, stale receipt, audit withholding, offline migration SQL (upgrade creates the table, trigger and all three read events; downgrade keeps `recovery_status` and `worker_status` and drops the trigger function), and that no application code calls the recorder: `backend/tests/test_capacity_observation.py` (SQLite).
- Restricted role, database constraints, database-set time (a runtime statement naming a future or past time ends at the database time), new connection, second administrator, audit failure: `backend/tests/integration/test_capacity_observation_postgres.py` (PostgreSQL).
- Migration round trip with the restored audit function body checked after the downgrade to 0044 and again after re-upgrade, plus audit classification, restore and grants: `integration/test_migrations.py`, `integration/test_audit_summary_postgres.py`, `integration/test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh` (its fixture row disables the clock trigger as the table owner to keep a fixed time).
- Client parser (valid-until, check time, age type, sign and consistency with the stamps, value, extra keys, scope and bounds): `frontend/src/operations-capacity-api.test.ts`. Parser mutations (valid-until, future check time, age type, age consistency) were applied by hand and each is caught.
- UI states and denial: `frontend/e2e/calendars.spec.ts`, enabled in `scripts/test-containers.sh` by `BUTLER_CALENDAR_BROWSER_TESTS=1`.

## What ran, and where

Run records (counts, heads, hosted CI) are kept in the pull request description for the exact head, not in this file, so the record does not need a source push. A hosted run on an earlier head of this branch (before the rebase onto main and the renumber) is not evidence for this tree.

## Remaining

- No probe or writer exists, so a deployment shows `not_observed`. Choosing and activating one is an owner and host step with its own spec and approval; it must define what each category measures and bound its probe.
- Latest sample only: OPS-10 trends need recorded history; reports and alerting are not started.
- The byte count is whatever a writer wrote; the API and any writer share one database role.
- The owner approved the grant, the audit classification and the bounds on 9 December 2026 ([DECISIONS.md](../../DECISIONS.md)). No gate is accepted.
