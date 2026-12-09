# Spec 096 — convergence

Branch engineering on `codex/muse-spec096-durable`, based on `50c74f2`. Synthetic data only. Not merged, verified or accepted.

## Contract to evidence

- States, boundaries, skew, one row per category, range and probe/write failure, authority, stale receipt, audit withholding, offline migration SQL: `backend/tests/test_capacity_observation.py` (SQLite, run: 30 passed).
- Restricted role, database constraints, new connection, second administrator: `backend/tests/integration/test_capacity_observation_postgres.py` (collected only, **not run**).
- Migration round trip, audit classification, restore and grants: `test_migrations.py`, `test_audit_summary_postgres.py`, `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh` (**not run**).
- Client parser: `frontend/src/operations-capacity-api.test.ts` (run).
- UI states and denial: `frontend/e2e/calendars.spec.ts`, already enabled in `scripts/test-containers.sh` by `BUTLER_CALENDAR_BROWSER_TESTS=1` (**not run**). The panel was not rendered locally; the frontend build passed.

## Checks run on the developer Mac

- `make check`: stops at the backend step with 2554 passed, 51 failed, 652 errors. Every failure and error is in `test_recovery_set_*`, `test_recovery_staging` or `test_calendar_fetch`, which this change does not touch; spec 095 recorded the same counts on this host. No clean-base run was made here to compare.
- `make frontend` (945 passed, build succeeded) and `make policy` (passed, 5 skips) run separately.

## Remaining

- PostgreSQL, browser, container and hosted CI runs.
- No probe or writer exists, so a deployment shows `not_observed`. Choosing and activating one is an owner/host step.
- Latest sample only: OPS-10 trends need recorded history, and reports and alerting are not started.
- Revision 0042 collides with unmerged specs 093 and 095 (094 uses 0043). Whichever merges later must renumber and re-chain, including the audit read-event list (or it drops the sibling's event), the head assertions and `test-db-restore.sh`.
- The gate entry and register rows are updated in the documentation step; no decision record is edited.
