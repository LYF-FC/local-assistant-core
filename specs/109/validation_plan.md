# Spec 109 Validation Plan

> **SUPERSEDED.** This draft is kept unchanged below as history. It was written before the implementation and uses guessed table, column, constraint and event names, and commands and a base commit (`d8ad8bee`) that do not match what was built. The current contracts are [spec.md](spec.md), [plan.md](plan.md) and [tasks.md](tasks.md); the tests and their evidence for the exact head `91c06955` are in [convergence.md](convergence.md). Do not run the commands below.

## Overview
This plan describes the exact set of tests and checks that must be executed by the **E2E Validation Architect (A5)** before the Spec 109 migration and grant changes can be merged.  It covers all required positive and negative cases, the exact command invocations, the synthetic data used, and the evidence that must be captured.  No code changes, pushes or merges are performed by this task.

## 1. Preconditions – Harness Smoke‑Check
1.1. Verify that the local development environment is ready:
- `make check` passes.
- Docker is available and can start the disposable PostgreSQL suite (`docker ps` shows `butler-a5-pg-*`).
- The `postgres` Docker image `postgres:17` is present locally.
- The local `butler_test` database is empty.

Command:
```bash
make check
```

Evidence: `make check` output captured in `artifacts/check_stdout.txt`.

## 2. PostgreSQL Upgrade / Downgrade Cycle
**Goal:** Confirm that upgrading from migration 0049 to 0050 and downgrading back preserves data and classification.

2.1. **Setup** – Clone a fresh clone of the repo at the current base (`d8ad8bee`), run `alembic upgrade head` to apply migration 0050.

```bash
git clone https://github.com/LYF-FC/local-assistant-core.git test_repo
cd test_repo
git checkout d8ad8bee
pip install -r requirements-dev.txt
pip install alembic
alembic upgrade head
```

Evidence: `alembic upgrade head` log in `artifacts/alembic_upgrade.txt`.

2.2. **Record** – Insert a synthetic observation record into each new table.

```bash
psql -d butler_test -c "INSERT INTO certificate_observations (certificate_key,label,issuer,not_before,not_after) VALUES ('cert-001','Test','TestIssuer','2024-01-01','2025-01-01');"
psql -d butler_test -c "INSERT INTO model_availability (model_key,category,state) VALUES ('model-001','local_model','available');"
```

Evidence: `psql` outputs in `artifacts/insert_sql.txt`.

2.3. **Validate** – Query the tables to confirm the data is present.

```bash
psql -d butler_test -c "SELECT * FROM certificate_observations;"
psql -d butler_test -c "SELECT * FROM model_availability;"
```

Evidence: `artifacts/select_sql.txt`.

2.4. **Downgrade** – Run `alembic downgrade 0049`.

```bash
alembic downgrade 0049
```

Evidence: `artifacts/alembic_downgrade.txt`.

2.5. **Post‑downgrade Check** – Ensure the tables no longer exist.

```bash
psql -d butler_test -c "SELECT tablename FROM pg_tables WHERE schemaname='public';"
```

Evidence: `artifacts/post_downgrade_tables.txt`. The output must not contain `certificate_observations` or `model_availability`.

## 3. Audit‑Summary Classification Restoration
**Goal:** Verify that upgrading to 0050 extends the `READ_EVENTS` list, and downgrading restores the original six‑event list.

3.1. **Check Event List after Upgrade** – Inspect the `READ_EVENTS` table or the in‑memory mapping in `backend/app/operations.py`.

```bash
python - <<'PY'
from backend.app import operations
print(operations.READ_EVENTS)
PY
```

Evidence: `artifacts/read_events_upgrade.txt`. The output must include the two new literals added in Spec 109.

3.2. **Check Event List after Downgrade** – Repeat the same command after downgrade.

Evidence: `artifacts/read_events_downgrade.txt`. The output must match exactly the six literals defined in 0045.

## 4. Role Grants and Denial Tests
**Goal:** Ensure that the runtime role has only SELECT, INSERT, UPDATE and no DELETE or TRUNCATE permissions on the new tables.

4.1. **Grant Verification** – Query the PostgreSQL `information_schema.role_table_grants` for `butler_runtime` on the two tables.

```bash
psql -d butler_test -c "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee='butler_runtime' AND table_name IN ('certificate_observations','model_availability');"
```

Evidence: `artifacts/role_grants.txt`. The output must contain only `SELECT`, `INSERT`, `UPDATE`.

4.2. **Negative Denial Tests** – Attempt DELETE and TRUNCATE as `butler_runtime` and confirm failure.

```bash
psql -d butler_test -U butler_runtime -c "DELETE FROM certificate_observations WHERE certificate_key='cert-001';"
psql -d butler_test -U butler_runtime -c "TRUNCATE TABLE model_availability;"
```

Evidence: `artifacts/delete_truncate_failures.txt`. Each command must raise a `permission denied` error.

## 5. Database‑Clock Proof
**Goal:** Confirm that the `recorded_at` and `checked_at` timestamps are set by the database clock and cannot be back‑dated.

5.1. **Attempt Back‑date Insert** – Use a fake timestamp in the INSERT statement and verify it is overridden.

```bash
psql -d butler_test -c "INSERT INTO certificate_observations (certificate_key,label,issuer,not_before,not_after,checked_at) VALUES ('cert-002','Test','TestIssuer','2024-01-01','2025-01-01','2000-01-01 00:00:00');"
psql -d butler_test -c "SELECT checked_at FROM certificate_observations WHERE certificate_key='cert-002';"
```

Evidence: `artifacts/backdate_insert.txt`. The `checked_at` value must be close to the current transaction timestamp, not `2000‑01‑01`.

## 6. Named CHECK Constraints
**Goal:** Ensure that violating constraints are rejected with the correct constraint names.

6.1. **Category Outside Closed Catalogue** – Attempt to insert an invalid category.

```bash
psql -d butler_test -c "INSERT INTO model_availability (model_key,category,state) VALUES ('model-002','invalid_category','available');"
```

Evidence: `artifacts/invalid_category.txt`. The error message must reference `ck_model_availability_category`.

6.2. **State Outside Closed Set** – Similar test for `state`.

```bash
psql -d butler_test -c "INSERT INTO model_availability (model_key,category,state) VALUES ('model-003','local_model','invalid_state');"
```

Evidence: `artifacts/invalid_state.txt`. The error message must reference `ck_model_availability_state`.

6.3. **Invalid Window** – Insert with `not_after <= not_before`.

```bash
psql -d butler_test -c "INSERT INTO certificate_observations (certificate_key,label,issuer,not_before,not_after) VALUES ('cert-003','Test','TestIssuer','2025-01-01','2024-01-01');"
```

Evidence: `artifacts/invalid_window.txt`. The error must reference `ck_certificate_observation_window`.

## 7. API Layer Scope Denial
**Goal:** Verify that a non‑technical‑administrator receives a 403/401 error when calling the new endpoints.

7.1. **Setup** – Run the application in the test environment and obtain a JWT for a regular user (not a technical administrator). This step uses the existing test harness and is assumed to produce `user_token`.

7.2. **Call New Endpoint** – Use `curl` to POST to `/operations/certificate-observations` and `/operations/model-availability`.

```bash
curl -s -X POST http://localhost:8000/operations/certificate-observations -H "Authorization: Bearer $user_token" -H "Content-Type: application/json" -d '{}'
```

Evidence: `artifacts/api_scope_denial.txt`. The HTTP status code must be 403, and the response body must contain the phrase `Forbidden`.

## 8. Synthetic‑Only / No Outbound Effects
**Goal:** Ensure the writer functions perform no external network calls.

8.1. **Network Monitoring** – Start the test harness with `netstat -an` in the background, run the writer via the API, and then capture the listening sockets.

```bash
netstat -an | grep LISTEN > /tmp/prev_netstat.txt
# call API as in 7.2
netstat -an | grep LISTEN > /tmp/post_netstat.txt
```

Evidence: `artifacts/netstat_before_after.txt`. The set of listening sockets must be unchanged.

## 9. Frontend Empty / Stale / Unavailable States
**Goal:** Confirm that the frontend shows empty placeholders when no observations exist, and that stale or unavailable states are clearly indicated.

9.1. **Run the frontend in a headless browser** – Use the existing Playwright test harness `tests/frontend/test_empty_state.spec.ts` and record the console output.

```bash
npx playwright test tests/frontend/test_empty_state.spec.ts --reporter=line
```

Evidence: `artifacts/frontend_empty_state.txt`. The output must contain the text `No observations recorded`.

9.2. **Stale State** – Manually set a `checked_at` timestamp to more than 30 days ago and refresh the page, verifying that a `Stale` label appears.

Evidence: `artifacts/frontend_stale_state.txt`.

9.3. **Unavailable State** – Simulate a backend failure (stop the DB) and observe the frontend displays an `Unavailable` banner.

Evidence: `artifacts/frontend_unavailable_state.txt`.

## 10. Summary of Expected Passes
- All SQL commands succeed or fail as documented.
- API responses match the expected HTTP status codes.
- Frontend pages display the correct labels.
- No outbound network activity occurs during the writer calls.
- The audit‑summary mapping contains the correct event literals after upgrade and downgrade.

## 11. Skipped / Not Applicable Cases
- Integration tests against real certificate probes or model activation are **skipped** per the task body restriction.
- Tests that require external provider APIs are omitted.
- The full integration suite (`pytest -m integration`) is run; any tests outside the scope of Spec 109 are ignored.

---

**Execution Notes**
- All command outputs are captured to `artifacts/*.txt` for later attachment.
- The plan deliberately uses explicit paths and environment variables; no implicit assumptions.
- The plan is intended for local execution; no CI or remote actions are invoked.

---

*End of Spec 109 Validation Plan*