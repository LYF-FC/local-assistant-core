# Convergence

Base `6f7434d`. Branch engineering with synthetic data only. The spec number 151 is provisional (renumbered from 144, which draft #205 had claimed).

## Implemented

- R1: `check=None` hook in `restore_sessions._plan/reconcile` and `restore_execution._plan/reconcile`. Without it the code path is the old one; both `main()` functions are untouched.
- R2 to R8: `backend/app/restore_isolated.py` (`Identity`, `check_configuration`, `target_check`, `main` with `sessions` and `execution`).
- R9 to R11 hold by reuse of the existing plan, apply, receipt and audit code. No migration, grant, role, compose or workflow change.
- Operator page `docs/ISOLATED_RECOVERY_QUARANTINE.md`. Existing docs pages are not edited.
- Container drill `scripts/test-isolated-recovery.sh` with `scripts/isolated-recovery-fixtures.py`, called from `scripts/test-containers.sh` so hosted CI runs it.

## Tested, at which level

| Level | What | Result |
|---|---|---|
| Unit, no database (`tests/test_restore_isolated.py`, 44 cases) plus the existing `test_restore_sessions.py` and `test_restore_execution.py` | identity and configuration rejections, database proof against a scripted fake connection, no connection on bad input, old entry points still reject `production`, preview and apply both pass through the proof | passed here (70 passed with the two existing files) |
| `ruff check`, `ruff format --check`, `bandit` | whole backend | clean here |
| `make check` | whole unit suite | **not green on this machine**: 51 failed and 652 errors, all in `test_recovery_set_*`, `test_recovery_staging.py` and one in `test_calendar_fetch.py`. None imports a module I changed (recovery-set `generate` returns `internal_error` on this host). I did not run the base commit for comparison, so "already failing before this change" is an inference, not a measurement. The 5179 other tests passed. |
| Container drill | refusals, preview, apply, replay on a disposable PostgreSQL server | **not passed yet.** A5 ran it at `99cbcc42`: it reached the connected-client refusal (expected exit 2, got 2) and stopped there, because the assertion expected lowercase `another client` and the command prints `Another client`. Apply and replay were not reached. The assertion now expects the full real message. **Not rerun**: no Docker or PostgreSQL in this session. |
| PostgreSQL integration tests | none added: the "only database on the server" proof cannot run in the shared test server | not applicable |
| Browser tests | none | not applicable |

## What the real-database checks must still show (A5)

The two SQL queries in `target_check` (`pg_database`, `pg_stat_activity` with the backend-type rule) have only the partial run above behind them; the apply and replay steps have never run against PostgreSQL. Exact commands, from the repository root on a machine with Docker:

```sh
bash scripts/test-isolated-recovery.sh        # the new drill alone; ends with "Isolated production-class recovery drill passed"
bash scripts/test-containers.sh               # the full containers job, which now includes it
```

## What remains

- T6 rerun of the drill on Docker (A5); T7 independent review and the owner's answers to O1 to O6; T8 status records in the A6 step.
- Not done by design: a same-server restore (O1), a recorded live-database name (O2), a receipt field naming the isolated target (O3), documentation of the family sequence (O6), reminders and routines recovery (O5).
- Known limit: the connected-client check is a point-in-time check; it does not stop a consumer started later.
