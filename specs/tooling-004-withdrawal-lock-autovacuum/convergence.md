# Tooling 004 — convergence

Base `main` 423f0ec, branch `work/tests/a3-withdrawal-lock-flake`. Spec, plan and tasks were written before the final
cross-check: R1 → T2; R2,R3 → T3; R4 is "no change".

## Implemented

- `backend/tests/work_storage_helpers.py`: `WITHDRAWAL_LOCKED_TABLES` and `quiet_background_maintenance`; `storage_case` sets
  `autovacuum_enabled=false` on the eight locked tables (disposable test database only).
- `backend/tests/integration/test_work_source_withdrawal_postgres.py`: new test that a SHARE UPDATE EXCLUSIVE holder still makes
  the command raise `LockNotAvailable`, and that the reloption is set on all eight tables.
- Product code, `NOWAIT`, timeouts, retries, migrations, grants, CI: unchanged. The cause stays "likely, not proven".

## Tested, and at which level

| Check | Level | Result |
| --- | --- | --- |
| `ruff check`, `ruff format --check` on the two test files | backend, macOS | passed |
| `make check` | macOS | **failed, not caused by this change**: 51 failed, 652 errors, 3698 passed, 1478 deselected (recovery-staging and related macOS cases; the same failure counts recorded in tooling-003 convergence). Frontend and policy steps did not run because the backend step stopped the target. |
| Leaked-connection review | reading only | no leaked lock holder found; not executed |

## Not run

- All PostgreSQL tests, including the new one and the original failing test: no PostgreSQL on this host. The flake was not
  reproduced, and the fix is unverified until hosted CI runs the PostgreSQL lane.
- Browser tests: none added, none run.
- Frontend and policy steps of `make check`.

## Remains / open risks

- If the real cause was not autovacuum, the flake can recur; then the next step is to log `pg_locks` on failure, not a retry.
- Wraparound autovacuum and manual VACUUM would still conflict (none found in backend tests).
- The reloption persists in the shared migrated test database until it is dropped; harmless to the downgrade tests as far as
  read, but not run. Status records are updated in the A6 step.
