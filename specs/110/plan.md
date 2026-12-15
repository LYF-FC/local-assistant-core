# Spec 110 — plan and checklist

## Plan

Spec 109 observer shape, additive, no new dependency.

- Migration `0051_asset_version_catalogue`: two tables, foreign key, constraints, revoke from PUBLIC, one clock trigger and function per table, one identity guard on observations, and `operations.asset_version_status` added to the audit read events. Downgrade restores the 0050 mapping, then drops observations, targets and the trigger functions (in that order, because of the foreign key).
- `app/asset_version_observations.py`: catalogue, statuses, version check and `record` (writer boundary only; nothing calls it).
- `models.py`, `operations.py`, `operations_routes.py`, `runtime_role.py`: two models, one observer reusing `freshness` and `recorded_view`, one route, the two grants.
- Frontend: `operations-api.ts` parser and reader, `AssetVersionSection.tsx`, one line in `OperationsPanel.tsx`.
- Tests: SQLite behaviour, offline migration SQL, PostgreSQL in the fresh-database `ws` fixture (privileges, denial, identity, association, audit), migration round trip and audit mapping both ways, head pins, restore script, leakage inventory, client parser.
- `docs/OPERATIONS_OVERVIEW.md` section.
- Files that pin the migration head move from 0050 to 0051: `test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh`.
- The status records, the master, the register and the feature views are updated in the A6 step.

## Plan: restore-script fix (t_324f317f)

- `scripts/test-db-restore.sh`: run `python -m app.runtime_role` (synthetic password, same as the existing later call) against `butler_test` immediately before the first `python -m app.work_storage`. Idempotent, so the existing later call on the restored database is unchanged.
- Not changed: `work_storage.py` (the PUBLIC database CREATE/TEMP invariant stays), migrations, grants, application code.
- Order effect: the baseline is now in the dump, so the restored database already carries it; the existing explicit re-application after `createdb` stays, as createdb has its own default PUBLIC TEMP.
- Check: standalone run on a fresh disposable PostgreSQL 17 (migrations then the script), then the full harness. Neither can run on this host; they run in the A5 step at the new head.

## Checklist

- [x] Synthetic data only; no connector, probe, outbound call or credential.
- [x] Bounded storage and response: four-asset closed catalogue in code and database.
- [x] Stable unique identity: primary key on both tables, foreign key, identity guard trigger.
- [x] Runtime privileges exactly as in the owner decision; targets read-only to the runtime role.
- [x] Same authority path and commit-before-release audit as the other operations views.
- [x] Negative paths planned: denial, strict request, audit failure, write failure, invalid asset/status/version, skew, least privilege, backdating, identity change, duplicate write, target write, delete/truncate.
- [x] Tests that create undeletable rows run in the fresh-database `ws` fixture, never in the shared migrated database.
- [x] Migration and grants are described in spec.md against the owner decision and await technical acceptance; the concrete wording is listed there as open.
- [x] No browser test is added, so nothing needs switching on in `scripts/test-containers.sh`.
