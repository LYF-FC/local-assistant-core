# Spec 098 plan

- `backend/app/routine_contracts.py`: `frequency` gains `ordinal`; optional strict `nth` (1–5) and `weekday` (1–7); `valid_rule` requires both for ordinal only, requires `months` for yearly and ordinal; `eligible()` gains the ordinal branch (aligned month by interval, month in `months`, weekday match, then `(day - 1) // 7 + 1 == nth`, or for 5 no later same weekday in the month); `resolve()` leaves `nth`/`weekday` out of the stored values of other frequencies. The expansion loop itself is unchanged.
- `routine_worker.py`, `routine_routes.py`, `routines.py`, `routine_holidays.py`, models, migrations: **no change**. The worker consumes the stored plan and applies holidays to every frequency; the routes validate through the contract models. Tests prove both.
- `frontend/src/routines-api.ts`: types, parsing and validation of `nth`/`weekday` (absent read as null), `months` required for ordinal, plan days checked against the ordinal rule.
- `frontend/src/RoutinesPanel.tsx`: "Nth weekday of month" option, two selects (which one, weekday), the months fieldset shared with yearly, a readable rule in the routine detail.
- Tests: `backend/tests/test_routine_ordinal.py` (SQLite, in-process), `backend/tests/integration/test_routine_ordinal_postgres.py`, `frontend/src/routines-api.test.ts`, one browser case in `frontend/e2e/routines.spec.ts` (already switched on by `BUTLER_ROUTINES_BROWSER_TESTS=1` in `scripts/test-containers.sh`).
- `docs/RECURRING_ROUTINES.md` is outside the approved file list and is left for the documentation step.
