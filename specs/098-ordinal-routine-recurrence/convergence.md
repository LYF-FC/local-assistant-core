# Spec 098 — convergence

Branch engineering on `fix/spec098-review` (the original commit from `codex/muse-spec098-durable`, replayed on the spec 097 pull request head). Synthetic data only. Not merged, not verified on a host and not accepted.

## Implemented

- Contract: `frequency` accepts `ordinal` with strict `nth` (1–5, 5 = last) and `weekday` (ISO 1–7), required with `months` for ordinal rules and refused otherwise; expansion in `eligible()`; `nth`/`weekday` stored only for ordinal plans (`backend/app/routine_contracts.py`).
- Browser: parser and types (`routines-api.ts`), "Nth weekday of month" option, week and weekday selects, shared months fieldset and a readable rule in the routine detail (`RoutinesPanel.tsx`).
- No change to the worker, routes, services, models, migrations or grants. Holiday skip is the existing spec 097 worker path.

## Tested, and at which level

- `backend/tests/test_routine_ordinal.py`, 43 tests, SQLite with the in-process client and a fixed clock: nth 1–4 and last, every weekday, February in leap and common years, month filter, interval, start/end and exception dates, a 366-day window across a year, skipped and repeated local times in Paris, refused combinations, stored shape, API create/correct/pause/resume/refusal, worker generation and holiday skip.
- `test_routine_yearly.py`, `test_routines.py` and `test_mvp_leakage_inventory.py` pass.
- Frontend: `npm test` passed (43 files, 1172 tests) and `tsc --noEmit` is clean.
- `make policy` passed; `ruff check` and `ruff format --check` passed.

## Not run

- PostgreSQL in this document: see the pull request for the run on the exact head.
- Browser: the new case in `frontend/e2e/routines.spec.ts`. Hosted CI already runs that file through `BUTLER_ROUTINES_BROWSER_TESTS=1` in `scripts/test-containers.sh`, so no script change was needed; its selectors are unproven.
- `make check` as a whole was not run on this head. The earlier run on the original branch reported failures only in `test_calendar_fetch.py`, `test_recovery_set_*` and `test_recovery_staging.py`, which do not import routine code; they were environment failures of that run and were not compared with an unmodified checkout. This head is judged by the focused backend run (139 passed across the four routine and inventory files), ruff, the frontend run above and the full disposable PostgreSQL suite on the exact head, whose result is recorded in the pull request, not here, because recording it would change the head.

## Remains and risks

- Owner: confirm "5 = last" (against an explicit "last" flag); confirm that `interval` counts months, filtered by `months` (proposed by A3 and awaiting owner confirmation, see spec.md); decide whether Nth weekday of the year is ever wanted.
- `docs/RECURRING_ROUTINES.md`, the gate entry, the ORG-03 register row and the generated views are updated in the same pull request (branch engineering wording only).
- Merge order: spec 097 (pull request #128) first; this branch is built on its head and must be rebased or retargeted after it merges. This slice adds no migration.
