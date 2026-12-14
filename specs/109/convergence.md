# Spec 109 — convergence

Branch engineering. Synthetic data only. Not merged, independently reviewed, verified or accepted. Migration `0050_cert_model_observations` on `0049_connector_policy`.

## Commits that matter

- `188a927` — the commit that recorded the owner decision in DECISIONS.md. This slice does not change that record. It is the earlier base of the branch.
- `7c5b372d` — current base `main` (merge of PR #151). Merged into the branch by `91c06955`.
- `330d29d` — the implementation commit.
- `91c06955` — the head this document's evidence refers to (the main merge). The documentation correction commit that adds this text is a later SHA; no test or check was run against that later SHA by this slice.

## Implemented

- Migration 0050: `certificate_observations` and `model_availability_observations`, closed-key and range CHECK constraints (`ck_certificate_observation_key`, `ck_certificate_observation_expiry`, `ck_model_observation_key`, `ck_model_observation_availability`), revoke from PUBLIC, one database-clock trigger per table, and the two new audit events added to the audit summary's operations-read list. Downgrade restores the 0045 list and drops both tables and both trigger functions.
- `runtime_role.py` grants `butler_runtime` SELECT, INSERT and UPDATE on both tables. No DELETE, TRUNCATE, PUBLIC grant or new role.
- Writer modules (`record` only; nothing in the application calls them), observers, and the routes `POST /api/v1/operations/certificate-status` and `/model-status` with the technical-administrator path of the other operations views.
- Frontend parsers, readers and one section in the operations panel.
- `docs/OPERATIONS_OVERVIEW.md` section.

## Contract to evidence, and level

| Evidence | File | Level |
| --- | --- | --- |
| States, boundaries, skew, validity, one row per key, invalid key or value, write failure, authority, stale receipt, audit withholding, no caller of the recorders, grant text, offline migration SQL | `backend/tests/test_certificate_model_observation.py` | SQLite unit (35 tests passed in the implementation step) |
| Restricted role, DELETE and TRUNCATE denied, grants and PUBLIC, named constraints, database-set time, stale-until-recorded, second administrator, denial, audit failure | `backend/tests/integration/test_certificate_model_observation_postgres.py` (fresh `ws` database) | Disposable PostgreSQL |
| Round trip 0050 down and up, restored audit function body, trigger functions dropped | `backend/tests/integration/test_migrations.py` | Disposable PostgreSQL |
| Audit classification of both events | `backend/tests/integration/test_audit_summary_postgres.py` | Disposable PostgreSQL |
| Head pins, restore with fixture rows and grants | `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh` | PostgreSQL / container (see below) |
| Route leakage sweep | `backend/tests/mvp_leakage_inventory.py`, `mvp_leakage_support.py` | SQLite unit |
| Head pin | `backend/tests/test_calendar_schema.py` | SQLite unit |
| Parser rules, request shape, denial, sanitized errors | `frontend/src/operations-certificate-model-api.test.ts` | Vitest unit (1366 frontend tests passed in the implementation step) |

## Evidence by step

**Implementation step (A3, head `330d29d`).** Ran: `ruff check` and `ruff format --check`; repository policy and CI scope tests; frontend `npm ci`, `npm test` (51 files, 1366 tests) and `npm run build`; backend unit suite `pytest -m 'not integration'`: 3067 passed, 51 failed, 652 errors. The failures and errors were all in the nine files `test_calendar_fetch.py`, `test_recovery_set_*.py` and `test_recovery_staging.py`, which the Mac host harness lists as a known host baseline. `make check` as a whole therefore exits non-zero on this Mac. PostgreSQL tests, the restore script and browser tests were not run in that step.

**A5 validation of `91c06955` (reported to this step by the task brief; the A5 report itself is not in this worktree, so its logs are not reproduced or re-verified here).**

- A5 ran the PostgreSQL integration tests against an actual disposable PostgreSQL database at `91c06955`. That is the evidence the repository rules ask for (migration, downgrade, grant and denial behavior), and it supersedes the "Not run" status of the implementation step for the three PostgreSQL files in the table above. This step did not repeat the run and does not restate per-test counts, which are not in front of it.
- The Mac unit baseline was the known 51 failures and 652 errors, the counts the local harness allows for the nine baseline files listed above. They match the implementation step's counts; they are a host baseline, not a pass. I did not run those files on the base commit, so "unrelated" rests on the file list and on none of them touching this change.
- A5's full runner did **not** establish that the standalone restore script `scripts/test-db-restore.sh` was executed. Restore-with-fixture-rows behavior through that script is therefore not shown by A5; the PostgreSQL restore-staging test may be among the files A5 ran, which this step cannot confirm.
- A5's full runner did **not** establish the SHA of this correction commit (the new post-edit SHA). Evidence for `91c06955` is not evidence for the later documentation commit. The changes since `91c06955` are documentation only, but no check run on that later SHA is claimed.
- A5's runner is not hosted CI and not a browser test.

## Open wording and technical acceptance (kept apart)

- **Owner decision:** on record in DECISIONS.md (see `188a927`): migration `0050`, two tables, SELECT/INSERT/UPDATE-only grant, closed catalogues, database timestamps, synthetic fixtures only. It is unchanged.
- **Open wording:** the revision id, table and column names, the concrete keys, bounds, endpoints and audit event names are this slice's proposals. The questions in spec.md have no recorded owner answer.
- **Technical acceptance:** the decision requires PostgreSQL evidence (reported by A5 above for `91c06955`) and independent review before merge. The review has not happened. No owner acceptance of Gate 10 or any gate exists.

## Not run / not established

- No browser test was added. The section has parser unit tests only, and nothing in `scripts/test-containers.sh` changed. Its rendering, hidden-tab and expiry behavior are untested in a browser.
- Standalone `scripts/test-db-restore.sh` execution: not established (see above).
- Any check on the correction commit's own SHA: not run.
- Hosted CI for this branch: none recorded.

## Remaining

- Independent review; owner answers to the open questions in spec.md; merge with a verified PR number and merge commit.
- A separately specified writer; until then every key reads `not_observed` outside tests.
- No certificate probe, model startup, provider call, trend, alert or delivery exists. Gate 10 and host acceptance stay open.
- The API and any writer share one database role, so a row cannot be attributed to a writer.
