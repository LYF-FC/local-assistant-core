# Spec 097 — convergence

Branch engineering on `codex/muse-spec097-durable`. Synthetic data only. Not pushed, not merged, not verified on a host and not accepted. No status record (master, register, roadmap, decisions) was edited; the owner decisions listed under "Needs the owner" remain open.

## Implemented

- Yearly frequency: `months` (1–12, distinct, sorted, at most 12) plus the existing `month_days`; `interval` counts years from the start year; 29 February is generated only in leap years and never clamped (`backend/app/routine_contracts.py`).
- Holiday list per scope: `routine_holidays` table, model `RoutineHoliday`, service `backend/app/routine_holidays.py`, routes `POST /api/v1/routines/holidays/query|add|remove`, cap of 64 per scope, date range yesterday to +1830 days, audit event on every add and remove.
- Worker: a planned date that is a holiday of the routine's scope gets a receipt with the new outcome `holiday`, no task and no reminder, and wins over `created`, `missed` and `dst_gap`; the processed audit event carries a `holidays` count (`backend/app/routine_worker.py`).
- Migration `0045_routine_holidays` (table, cap trigger with advisory lock, widened outcome check), runtime-role grant, head references in existing tests and `scripts/test-db-restore.sh`.
- Browser: yearly option, month and day selectors, holiday section, `holiday` receipts and briefing items parsed and labelled (`routines-api.ts`, `RoutinesPanel.tsx`, `calendars-api.ts`, `daily-overview.ts`).
- Leakage inventory: the three holiday routes are classified as credited to the scope-denial test (`backend/tests/mvp_leakage_inventory.py`).
- Documentation: `docs/RECURRING_ROUTINES.md` only.

## Settled against the open questions

Selector: new `months` field, `month_days` reused. Interval applies to yearly. 29 February skipped in non-leap years. Holidays apply to all frequencies. Existing routines unchanged, no backfill. Caps: 12 months, 64 holidays per scope; bound errors are 422, 409, 404 and 429 with the bounded body (spec.md).

## Tested, and at which level

Run in this worktree:

- `backend/tests/test_routine_yearly.py`, 36 tests, SQLite with the in-process client: yearly expansion, interval, leap day, exception interaction, every bound listed in spec.md, normalization and legacy plans, API creation and sanitized refusal, holiday add/query/remove with audit events, range, duplicate, unknown date, 64-row cap, unknown scope, cross-user and cross-scope denial, missing/forged CSRF and cleared session, audit-failure rollback (503, no row), worker skip and record, holiday over missed and dst_gap, all four frequencies, exception over holiday, other scope's holidays not applied, removed holiday not skipping, offline rendering of the 0045 upgrade and downgrade SQL.
- `backend/tests/test_mvp_leakage_inventory.py` (9 passed), `test_calendar_schema.py` head check, the existing routine, delegation and briefing suites, all inside the full non-integration pytest run.
- Frontend: `npm test` (42 files, 1118 tests, including new yearly/holiday parser and request tests and the briefing label) and `npm run build` (type check and bundle).
- `ruff check` and `ruff format --check` clean. `make policy` passed.

## Not run

- All PostgreSQL tests: the new `backend/tests/integration/test_routine_holidays_postgres.py` (runtime privileges, cap trigger, concurrent inserts, a real holiday skip under the restricted role), the added 0045 downgrade/upgrade round trip in `test_migrations.py`, the head change in `test_recovery_staging_postgres.py` and in `scripts/test-db-restore.sh`. The migration SQL has only been rendered, never applied.
- The browser test added to `frontend/e2e/routines.spec.ts` (yearly preview, holiday add and remove). That file is already run by hosted CI through `BUTLER_ROUTINES_BROWSER_TESTS=1` in `scripts/test-containers.sh`, so no script change was needed; it has not been executed here and its selectors are unproven.
- `make check` did not finish green here: the backend step stops on 54 failures and 652 errors in `test_recovery_set_*`, `test_recovery_staging`, `test_calendar_fetch` and part of the file-permission tests. They fail on key-file and environment checks of this machine (`key_file_unsafe`, a missing `__CF_USER_TEXT_ENCODING` variable) and in code this slice does not touch. They were not compared against an unmodified checkout. The three failures this slice did cause (route classification) were fixed. The frontend and policy steps were run separately and pass.
- Downgrade refusal while a `holiday` receipt exists is reasoned from the check constraint, not tested.

## Remains and risks

- Needs the owner: the new database grant (SELECT, INSERT, DELETE on `routine_holidays` to the runtime role) and migration `0045`; the application and workers share that role, as stated for spec 095. Migration number `0045` is not coordinated with other open pull requests; renumber at merge if one lands first.
- Holidays are not shown in the preview and a holiday added after a date was processed does not change its sealed receipt.
- The browser shows the generic 409 message for a duplicate holiday ("The routine changed…"), which is inaccurate for this case.
- Past holidays are never pruned; members remove them by hand when the 64-date cap is reached.
- Any member of a scope can change that scope's list; there is no per-date ownership or approval.
- Not done: delegation, shifting a skipped date, external holiday data, calendar writes, status records.
