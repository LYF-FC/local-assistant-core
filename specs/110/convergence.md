# Spec 110 — convergence

Branch engineering on `codex/muse-spec110-durable`, no PR, nothing merged. Implementation commit `f79008c` (on base `9355df1`). This record is written in a later documentation-only commit. The status records, master, register and feature views are updated in the A6 step.

## Restore-script fix, added after base `43728054`

A standalone restore at `43728054` exited 1 at `work_storage.py:83` (PUBLIC database CREATE/TEMP invariant) because the script never applied the reviewed `runtime_role` baseline to the source database; hosted CI only passed through the earlier integration step. Fix: `scripts/test-db-restore.sh` now runs `python -m app.runtime_role` on `butler_test` before the first provisioning (spec.md clarification 13). The invariant is unchanged.

- Run here: reading `runtime_role.py`, the failure log, the CI workflow and the runner script to establish the cause.
- `make check` on this host: `uv sync`, `ruff check` and `ruff format --check` passed; the not-integration pytest step failed in `test_calendar_fetch` and the `recovery_set_*` files, the known Mac host baseline class (the same files as in the earlier run above); it was not compared against a base checkout, and the frontend, policy and later `make check` steps did not run after that failure. This change touches only a shell script and spec text, so no Python test depends on it.
- **Not run:** `bash -n` on the script and any Docker/PostgreSQL execution (no approval for those commands on this host), so the fix is **unverified by execution**. The standalone restore and full harness at the new head belong to the A5 step.
- Remaining risk: a later source-side step in the script could also rely on state from earlier tests; only a standalone run will show that.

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

## Addendum, 16 December 2026: exact-head evidence for `4085b994`

This addendum supersedes the "not run" statements above for PostgreSQL, the restore script and the full harness. Those statements stay as written because they were true when made. Prior head: `4085b9942e97f64dd862d5a527c979c5d4a9c5ab` on base `7e8011cdb49eb491ee35f0c7f5835c7baeeb610c` (the merge of PR #152, spec 109). Evidence was produced outside Git in an evidence harness; receipts are not part of the repository.

- **Full local harness:** `failures=0` at the exact head, using the Mac baseline allowance of up to 52 failed tests and 652 errors in the backend unit suite (the known host-baseline files). The baseline was not compared on a base checkout.
- **Disposable PostgreSQL integration suite:** passed inside that harness run. The PostgreSQL test file has no separate receipt of its own.
- **Linux VM restore drill:** `drill_exit=0` for restore receipt `20261216T050104Z`. The drill ran on a Lima VM with `apparmor=unconfined` on the PostgreSQL container. It is branch evidence only, not host certification.

Distinctions: these are new candidate-validation results by the evidence harness. They are not hosted CI, not independent review and not owner acceptance. A documentation-only commit follows this head, so the exact-head validation must be repeated for that commit.

**Still unrun:** hosted CI, any browser test (none added), independent review. Owner acceptance has not happened; the open wording in spec.md is unanswered. Nothing is merged and no gate status changes.
