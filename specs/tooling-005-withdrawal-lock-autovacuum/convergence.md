# Tooling 005 — convergence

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

## Database proof (A1Claude, 25 Dec 2026; recorded here, not run by A3)

Source: `/Users/lyf/Developer/butler-muse-handoff/durable/receipts/tooling-lock-flake-a1claude/result.txt` (per-run logs
`base-N.txt`, `fix-N.txt` named there). A3 read the receipt and the task brief; A3 did not rerun it.

| Check | Level | Result |
| --- | --- | --- |
| Withdrawal PostgreSQL tests on base `423f0ec` | disposable `postgres:17`, autovacuum forced (naptime 1 s, thresholds 0), 4 runs | failed in 2 of 4 runs with `LockNotAvailable` (3 tests) |
| Same tests on `1fee646` (this fix) | same setup, 4 runs | passed 4 of 4 (46 tests) |
| Migration round trip (downgrade/upgrade) | fresh database, run alone, with and without the fix | passes in both cases |

The receipt file itself states the runs, the forced settings and the limit below; the 46-test count and the round-trip
result are from the task brief and are not in the receipt text.

Limits of this proof:

- Autovacuum was forced with aggressive settings, not the hosted ones; this shows the failure is reproducible and the fix
  removes it under that pressure, not that hosted runs were autovacuum.
- The hosted run's log never recorded autovacuum, so the cause on the hosted runner stays "likely, not proven".
- The full hosted PostgreSQL job has not run on `1fee646`.

## Not run

- All PostgreSQL tests on this host (no PostgreSQL here), including the new test and the original failing test. A3 did not
  reproduce the flake; the only database evidence is the A1Claude proof above. Hosted CI has not yet run the PostgreSQL lane
  with the fix.
- Browser tests: none added, none run.
- Frontend and policy steps of `make check`.

## Remains / open risks

- If the real cause was not autovacuum, the flake can recur; then the next step is to log `pg_locks` on failure, not a retry.
- Wraparound autovacuum and manual VACUUM would still conflict (none found in backend tests).
- The reloption persists in the shared migrated test database until it is dropped; harmless to the downgrade tests as far as
  read, but not run. Status records are updated in the A6 step.
