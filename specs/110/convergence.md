# Spec 110 — convergence

Branch engineering on `codex/muse-spec110-durable`, no PR, nothing merged. Implementation commit `f79008c` (on base `9355df1`). This record is written in a later documentation-only commit. The status records, master, register and feature views are updated in the A6 step.

## What is implemented

- Migration `0051_asset_version_catalogue` (after `0050_cert_model_observations`): `asset_version_targets` and `asset_version_observations`, one closed four-asset catalogue, primary key on the asset in both tables, a RESTRICT foreign key from observation to target, closed status vocabulary (`reported`, `absent`, `unreadable`) with a shape check, bounded version text, database-clock triggers on both tables, an identity guard that refuses changing an observation's asset, revoke from PUBLIC, and the `operations.asset_version_status` audit classification. Downgrade restores the 0050 mapping and drops observations before targets.
- `runtime_role.py`: SELECT, INSERT, UPDATE on observations; SELECT only on targets.
- `asset_version_observations.py` (writer boundary, nothing calls it), models, `operations.observe_assets` / `asset_version_status`, route `POST /api/v1/operations/asset-version-status`.
- Frontend parser `parseAssetVersionStatus`, reader, read-only `AssetVersionSection` (explicit load, no write control) in the operations panel.
- `docs/OPERATIONS_OVERVIEW.md` section; head pins moved to 0051 (`test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh`); restore script fixture rows and privilege checks; leakage inventory entries.

## What was tested, and at which level

| Level | What | Result |
|---|---|---|
| Unit, SQLite | `test_asset_version_observation.py` (empty state, relation, freshness/skew boundaries, catalogue bound, duplicate overwrite, invalid input, strict request, authority, stale receipt, audit failure, offline migration SQL both directions, no caller, grant source) plus head pin | 30 passed (with `test_calendar_schema.py`) |
| Unit, whole backend (`make check` backend step, not-integration) | full suite incl. leakage inventory | 3090 passed, 52 failed; every failing or erroring file is `test_calendar_fetch`, `test_recovery_set_*` or `test_recovery_staging*`, the known Mac host baseline files. `make check` therefore exits non-zero on this host. Not caused by this slice, but not proven separately on a base checkout either. |
| Lint | `ruff check` and `ruff format --check` | pass |
| Frontend | `npm test` (1404 tests incl. the new parser tests), `npm run build` | pass |
| Policy | `check_repository.py`, `test_ci_scope.py`, owner, cobrain, readiness, isolated-preflight and recording script tests | pass |

## What was not run

- **PostgreSQL tests: not run.** No Docker or PostgreSQL exists on this host. Written but unexecuted: `test_asset_version_observation_postgres.py` (grants, target-write denial, DELETE/TRUNCATE denial, identity guard, association, constraints, clock, audit; all in the fresh-database `ws` fixture), the migration round trip and audit-mapping block in `test_migrations.py`, the audit-summary case, and the restore script (`scripts/test-db-restore.sh`). Their assertions, including constraint-name matching and the trigger error text, are unverified until a disposable PostgreSQL run.
- The handoff harness `validate_head.sh ... full` was not run (the command needed approval that was not available); its pieces were run by hand as in the table.
- No browser test exists or was added, so `scripts/test-containers.sh` is unchanged. Hosted CI has not run. No independent review.

## What remains

- Disposable PostgreSQL evidence for the exact head (upgrade, downgrade, exact privileges, no PUBLIC, DELETE/TRUNCATE and target-write denial, association), then independent review, as the owner decision requires.
- Owner answers to the open questions in spec.md (assets, statuses, version format, bounds, endpoint and event names, target custody procedure, frontend before browser test).
- No writer, target-entry procedure, probe or upgrade exists; Gate 10 verification and acceptance are not affected.
- Two untracked A5 files (`test_plan.md`, `spec110_test_receipt.json`) were present at the start and are untouched. The plan names tables, roles and checks (`asset_version_entries`, `audit_log`, a `technical_admin` database role, a "Service unavailable" banner) that do not exist in this design; it does not describe the built schema.
