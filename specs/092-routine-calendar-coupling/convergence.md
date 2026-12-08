# Spec 092 convergence

Branch engineering on `codex/muse-spec092-durable`. Not merged, not verified on a host, not accepted.

## Synthetic walkthrough

Run as automated in-process tests (SQLite), not in a browser:

1. Create a finite daily routine; before the worker runs, `routines` is empty.
2. Run the routine worker once; the briefing lists one `origin: "routine"` item with an open task, and `events` stays empty.
3. Complete, reopen and cancel the task; `task_status` follows each change.
4. Forget the routine; the item disappears.

Panel labels, limit notes and the ownership guard are covered by `frontend/src/daily-overview.test.ts`; the rendered panel was not exercised.

Backend cases: `backend/tests/test_routine_briefing.py` (window and timezone, missed and skipped receipts, creator-only and scope isolation, truncation, unreadable count, version 1 unchanged).

## Results

- Frontend: 915 tests passed; build passed.
- Ruff and `make policy`: passed.
- Backend `pytest -m "not integration" --allow-unix-socket` on macOS: 2285 passed, 51 failed, 652 errors, so `make check` is not green here. The failures and errors are in `test_recovery_*` and one `test_calendar_fetch` environment assertion. Those files do not reference routines, calendars or the briefing. They were not rerun on the base commit.
- Not run: `backend/tests/integration/test_routine_briefing_postgres.py` and the other PostgreSQL suites; browser tests. No browser test was added.

## Deviations from the planned wording

- Gate 5 wording keeps "full recurrence": monthly and exception rules are not delivered here. Whether read-only exposure satisfies calendar coupling is left to the owner.
- Items also carry `owner_id` (for the client guard), `title` and `task_status` (completion lives on the task, not the receipt).
- The leakage inventory is unchanged: no operation was added.
