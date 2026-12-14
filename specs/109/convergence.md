# Spec 109 — convergence

Branch engineering. Synthetic data only. Not merged, verified or accepted. Based on `main` at `188a927`. Migration `0050_cert_model_observations` on `0049_connector_policy`.

## Implemented

- Migration 0050: `certificate_observations` and `model_availability_observations`, closed-key and range CHECK constraints (`ck_certificate_observation_key`, `ck_certificate_observation_expiry`, `ck_model_observation_key`, `ck_model_observation_availability`), revoke from PUBLIC, one database-clock trigger per table, and the two new audit events added to the audit summary's operations-read list. Downgrade restores the 0045 list and drops both tables and both trigger functions.
- `runtime_role.py` grants `butler_runtime` SELECT, INSERT and UPDATE on both tables. No DELETE, TRUNCATE, PUBLIC grant or new role.
- Writer modules (`record` only; nothing in the application calls them), observers, and the routes `POST /api/v1/operations/certificate-status` and `/model-status` with the technical-administrator path of the other operations views.
- Frontend parsers, readers and one section in the operations panel.
- `docs/OPERATIONS_OVERVIEW.md` section.

## Contract to evidence, and level

| Evidence | File | Level | Ran here |
| --- | --- | --- | --- |
| States, boundaries, skew, validity, one row per key, invalid key or value, write failure, authority, stale receipt, audit withholding, no caller of the recorders, grant text, offline migration SQL | `backend/tests/test_certificate_model_observation.py` | SQLite unit | Yes, 35 tests passed |
| Restricted role, DELETE and TRUNCATE denied, grants and PUBLIC, named constraints, database-set time, stale-until-recorded, second administrator, denial, audit failure | `backend/tests/integration/test_certificate_model_observation_postgres.py` (fresh `ws` database) | PostgreSQL | **Not run** |
| Round trip 0050 down and up, restored audit function body, trigger functions dropped | `backend/tests/integration/test_migrations.py` | PostgreSQL | **Not run** |
| Audit classification of both events | `backend/tests/integration/test_audit_summary_postgres.py` | PostgreSQL | **Not run** |
| Head pins, restore with fixture rows and grants | `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh` | PostgreSQL / container | **Not run** |
| Route leakage sweep | `backend/tests/mvp_leakage_inventory.py`, `mvp_leakage_support.py` | SQLite unit | Yes, inside the unit suite |
| Head pin | `backend/tests/test_calendar_schema.py` | SQLite unit | Yes |
| Parser rules, request shape, denial, sanitized errors | `frontend/src/operations-certificate-model-api.test.ts` | Vitest unit | Yes, all 1366 frontend tests passed |

## What ran, and results

- `ruff check` and `ruff format --check`: passed.
- Repository policy (`check_repository.py`) and CI scope tests: passed.
- Frontend `npm ci`, `npm test` (51 files, 1366 tests) and `npm run build`: passed.
- Backend unit suite (`pytest -m 'not integration'`): 3067 passed, 51 failed and 652 errors, all in the nine files `test_calendar_fetch.py`, `test_recovery_set_*.py` and `test_recovery_staging.py`. They fail in the test fixture that runs `generate`, before any code touched here. The Mac host harness lists exactly these nine files as a known host baseline, and hosted CI is expected to pass them. I did not run these files on the base commit, so "unrelated" rests on the file list matching and on none of them touching this change.
- `make check` as a whole therefore exits non-zero on this Mac.

## Not run

- All PostgreSQL tests above, and the restore script (Docker). The migration, trigger, grant, constraint and audit-function behavior is therefore not exercised against a real database here.
- No browser test was added. The section has parser unit tests only, and nothing in `scripts/test-containers.sh` changed. Its rendering, hidden-tab and expiry behavior are untested.
- Frontend states for stale and unavailable data were not exercised in a browser.

## Remaining

- Owner approval of the exact migration, table design and grant (see spec.md), and answers to the open questions there.
- A separately specified writer; until then every key reads `not_observed` outside tests.
- No certificate probe, model startup, provider call, trend, alert or delivery exists. Gate 10 and host acceptance stay open.
- The API and any writer share one database role, so a row cannot be attributed to a writer.
