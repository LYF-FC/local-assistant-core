# Spec 097 plan and tasks

## Plan

- `routine_contracts.py`: `frequency` gains `yearly`; `months` field and validator; cross-validation as in spec.md; `eligible()` gets the yearly branch. No other change to resolve, preview or the plan format.
- `models.py`: `RoutineHoliday`; `ck_routine_outcome` gains `holiday`. Migration `0045_routine_holidays` mirrors both and adds the cap trigger; `runtime_role.py` grants the three privileges.
- New `routine_holidays.py` (service and request models) and three routes appended to `routine_routes.py`, so the shared `routines.py` is untouched.
- `routine_worker.py process()`: load the scope's holiday dates once per pass and make `holiday` the first outcome test.
- Browser: `routines-api.ts` (types, `months` parsing, `holiday` receipt, holiday list calls), `RoutinesPanel.tsx` (yearly option, month checkboxes, holiday section), and the `holiday` outcome accepted in `calendars-api.ts` and labelled in `daily-overview.ts` so a holiday receipt cannot make the briefing unreadable.
- Docs: `docs/RECURRING_ROUTINES.md`. The register row and gate entry are edited in the separate documentation step.
- Rollback limit: before rolling code back past spec 097, forget every yearly routine; downgrading `0045` fails while `holiday` receipts exist.

## Tasks

(Ticked means written and run; items marked *not run* exist but were not executed here. See convergence.md.)

- [x] Contract: yearly expansion, `months` bounds, cross-validation, 29 February, interval, exceptions (`backend/tests/test_routine_yearly.py`)
- [x] Worker: holiday receipt without task or reminder, not shifted, all frequencies, exception wins, idempotent re-run (`backend/tests/test_routine_yearly.py`)
- [x] Holiday API: add/remove/query, bounds (64, date range, duplicates, unknown), audit events, cross-user and cross-scope denials, CSRF, missing session (`backend/tests/test_routine_yearly.py`)
- [ ] (written, *not run*; PostgreSQL) Migration, grants, cap trigger (`backend/tests/integration/test_routine_holidays_postgres.py`, head updates in existing tests)
- [x] Browser parsers: `months`, `holiday` receipt and briefing outcome (`frontend/src/routines-api.test.ts`, `daily-overview.test.ts`)
- [ ] (written, *not run*; browser) Browser journey: yearly preview, holiday add/remove (`frontend/e2e/routines.spec.ts`, already enabled by `BUTLER_ROUTINES_BROWSER_TESTS=1` in `scripts/test-containers.sh`)

## Analyze (spec, plan and tasks against each other)

Every clarification maps to a task: yearly selector, interval, 29 February, exception precedence and all-frequency holidays to the first two; caps, states, audit and scope to the third; the grant and trigger to the fourth; the new outcome in the briefing to the fifth. One dependency is outside this slice: migration number `0045` must not be claimed by another open pull request first; convergence records that this has not been coordinated.
