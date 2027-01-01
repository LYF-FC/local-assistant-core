# Convergence

Base `6f7434d`. Branch engineering with synthetic data only. The spec number 151 is provisional (renumbered from 144, which draft #205 had claimed).

## Implemented

- R1: `check=None` hook in `restore_sessions._plan/reconcile` and `restore_execution._plan/reconcile`. Without it the plan and hash are the old ones; both `main()` functions are untouched.
- R2 to R8: `backend/app/restore_isolated.py` (`Identity`, `check_configuration`, `target_check`, `main` with `sessions` and `execution`).
- R9 to R11 hold by reuse of the existing plan, apply, receipt and audit code. No migration, grant, role, compose or workflow change.
- Operator page `docs/ISOLATED_RECOVERY_QUARANTINE.md`. Existing docs pages are not edited.
- Container drill `scripts/test-isolated-recovery.sh` with `scripts/isolated-recovery-fixtures.py`, called from `scripts/test-containers.sh` so hosted CI runs it.

Fixes for the independent review of `5b68dad`:

- F1 (R5.2): an existing database with the named live name is refused first, also `postgres` or a template.
- F2 (R7a): plans of the new command carry `environment` and `cluster_id`, and the reviewed hash covers them. Receipts are unchanged.
- F3: the drill uses a random project name per run, refuses an already used name before it registers cleanup, and cleans only its own projects and the images built for them.
- F4 (R11, R12): the operator page follows the spec 142 sequence, names `api_activated` and `dispatch_activated`, and says what the checks cannot prove.

## Tested, at which level

| Level | What | Result |
|---|---|---|
| Unit, no database (`tests/test_restore_isolated.py`) with `test_restore_sessions.py` and `test_restore_execution.py` | earlier cases; live name refused also as `postgres` or template; unidentified cluster refused; a session review refused on another cluster and on another environment (scripted fake database); the development plan's fields and hash unchanged; the drill against a fake `docker`: an existing project is left alone, two runs use different names and clean only their own | 83 passed here |
| `make check`, backend | ruff and format, then the unit suite | ruff and format clean; suite **not green on this machine**: 51 failed, 652 errors, 5192 passed. The failures are in `test_recovery_set_*`, `test_recovery_staging.py` and one case of `test_calendar_fetch.py`. None imports a module changed here. The base commit was not run for comparison, so "failing before this change" is an inference. |
| `make frontend policy` (run separately, because `make` stops at the backend) | frontend tests and build, repository policy and script checks | passed |
| `bandit` | backend and pdf-worker | clean |
| Container drill, changed version | adds live name `postgres` and a template, a second server with a copy of the same database under the same name and OID, refusal of the first server's session and execution reviews there, and refusal under `staging` | **not run**: no Docker or PostgreSQL in this session |
| Container drill at `5b68dad` | the earlier version | recorded as passed by A5, as cited in the A4 review; not seen by the author |
| PostgreSQL integration tests | none added | not applicable |
| Browser tests | none | not applicable |

## What the real-database checks must still show (A5)

Only the changed evidence: the live-name query, `pg_control_system()`, the second-server copy (`CREATE DATABASE ... OID`, `pg_dump`, `pg_restore`) and the portability refusals. From the repository root on a machine with Docker:

```sh
bash scripts/test-isolated-recovery.sh   # ends with "Isolated production-class recovery drill passed"
```

## What remains

- T6 the changed drill on Docker (A5); T7 review of the fixes and the owner's decisions; T8 status records in the A6 step.
- Awaiting the owner: enabling a production-class operator command; O1 to O8 in spec.md, among them the operator-verified separate-server boundary (O7), where the declared live name comes from (O2) and whether receipts record the isolation identity (O3).
- Known limits: physical copies of a server share the cluster identifier (O8); the live name is typed by the operator; database topology and the activity check only corroborate, and neither they nor the table locks stop a process or keep the server isolated.
