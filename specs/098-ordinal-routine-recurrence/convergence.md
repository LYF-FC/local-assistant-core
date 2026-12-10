# Spec 098 — convergence

Branch engineering on `codex/muse-spec098-durable`, on top of the unmerged spec 097 branch. Synthetic data only. Not pushed, not merged, not verified on a host and not accepted.

## Implemented

- Contract: `frequency` accepts `ordinal` with strict `nth` (1–5, 5 = last) and `weekday` (ISO 1–7), required with `months` for ordinal rules and refused otherwise; expansion in `eligible()`; `nth`/`weekday` stored only for ordinal plans (`backend/app/routine_contracts.py`).
- Browser: parser and types (`routines-api.ts`), "Nth weekday of month" option, week and weekday selects, shared months fieldset and a readable rule in the routine detail (`RoutinesPanel.tsx`).
- No change to the worker, routes, services, models, migrations or grants. Holiday skip is the existing spec 097 worker path.

## Tested, and at which level

- `backend/tests/test_routine_ordinal.py`, 43 tests, SQLite with the in-process client and a fixed clock: nth 1–4 and last, every weekday, February in leap and common years, month filter, interval, start/end and exception dates, a 366-day window across a year, skipped and repeated local times in Paris, refused combinations, stored shape, API create/correct/pause/resume/refusal, worker generation and holiday skip.
- `test_routine_yearly.py`, `test_routines.py` and `test_mvp_leakage_inventory.py` pass.
- Frontend: `make frontend` passed (42 files, 1135 tests, type check and build).
- `make policy` passed; `ruff check` and `ruff format --check` passed.

## Not run

- PostgreSQL: the new `backend/tests/integration/test_routine_ordinal_postgres.py` and the rest of the integration suite.
- Browser: the new case in `frontend/e2e/routines.spec.ts`. Hosted CI already runs that file through `BUTLER_ROUTINES_BROWSER_TESTS=1` in `scripts/test-containers.sh`, so no script change was needed; its selectors are unproven.
- `make check` did **not** finish green: the backend step reported 51 failed, 2778 passed, 652 errors. All are in `test_calendar_fetch.py`, `test_recovery_set_*` and `test_recovery_staging.py`, none of which import routine code. Spec 097 recorded failures in the same files on this machine (key-file and environment checks). No comparison run on an unmodified checkout was made, so "pre-existing" is an inference.

## Remains and risks

- Owner: confirm "5 = last" (against an explicit "last" flag); confirm that `interval` counts months, filtered by `months` (settled by A3, see spec.md); decide whether Nth weekday of the year is ever wanted.
- `docs/RECURRING_ROUTINES.md` still lists ordinal rules as open. It was outside the approved file list; the documentation step should update it, including the rollback rule (forget every ordinal routine before running older code).
- Merge order: spec 097 first, then this branch rebased. This slice adds no migration.
