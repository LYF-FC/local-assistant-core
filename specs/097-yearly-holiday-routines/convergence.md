# Spec 097 — convergence

Branch engineering on `fix/spec097-review` (from `codex/muse-spec097-durable`). Synthetic data only. Not merged, not verified on a host and not accepted. The gate entry and the ORG-03 register row are updated in the same pull request (branch engineering wording only); the owner decisions listed under "Remains and risks" remain open.

## Implemented

- Yearly frequency: `months` (1–12, distinct, sorted, at most 12) plus the existing `month_days`; `interval` counts years from the start year; 29 February is generated only in leap years and never clamped (`backend/app/routine_contracts.py`).
- Holiday list per scope: `routine_holidays` table, model `RoutineHoliday`, service `backend/app/routine_holidays.py`, routes `POST /api/v1/routines/holidays/query|add|remove`, cap of 64 per scope, date range yesterday to +1830 days, audit event on every add and remove.
- Worker: a planned date that is a holiday of the routine's scope gets a receipt with the new outcome `holiday`, no task and no reminder, and wins over `created`, `missed` and `dst_gap`; the processed audit event carries a `holidays` count (`backend/app/routine_worker.py`).
- Migration `0046_routine_holidays` on `0045_capacity_observations` (table, cap trigger with advisory lock, widened outcome check), runtime-role grant, head references in existing tests and `scripts/test-db-restore.sh`.
- Browser: yearly option, month and day selectors, holiday section, `holiday` receipts and briefing items parsed and labelled (`routines-api.ts`, `RoutinesPanel.tsx`, `calendars-api.ts`, `daily-overview.ts`).
- Leakage inventory: the three holiday routes are classified as credited to the scope-denial test (`backend/tests/mvp_leakage_inventory.py`).
- Feature documentation: `docs/RECURRING_ROUTINES.md`.

## Settled against the open questions

Selector: new `months` field, `month_days` reused. Interval applies to yearly. 29 February skipped in non-leap years. Holidays apply to all frequencies. Existing routines unchanged, no backfill. Caps: 12 months, 64 holidays per scope; bound errors are 422, 409, 404 and 429 with the bounded body (spec.md).

## Tested, and at which level

Run in this worktree:

- `backend/tests/test_routine_yearly.py`, 36 tests, SQLite with the in-process client: yearly expansion, interval, leap day, exception interaction, every bound listed in spec.md, normalization and legacy plans, API creation and sanitized refusal, holiday add/query/remove with audit events, range, duplicate, unknown date, 64-row cap, unknown scope, cross-user and cross-scope denial, missing/forged CSRF and cleared session, audit-failure rollback (503, no row), worker skip and record, holiday over missed and dst_gap, all four frequencies, exception over holiday, other scope's holidays not applied, removed holiday not skipping, offline rendering of the 0046 upgrade and downgrade SQL.
- `backend/tests/test_mvp_leakage_inventory.py` (9 passed), `test_calendar_schema.py` head check, the existing routine, delegation and briefing suites, all inside the full non-integration pytest run.
- Frontend: `npm test` (43 files, 1155 tests, including new yearly/holiday parser and request tests and the briefing label) and `npm run build` (type check and bundle).
- `ruff check` and `ruff format --check` clean. `make policy` passed.

## What ran, and where

Run records (counts, head, hosted CI) are kept in the pull request description for the exact head, not in this file. They cover the full PostgreSQL integration suite on a fresh disposable database, the backend unit suite on the developer Mac (only the known Mac-baseline failures in `test_recovery_set_*`, `test_recovery_staging` and `test_calendar_fetch`; these were compared with main), the frontend suite and build, and the repository checks. The browser case in `frontend/e2e/routines.spec.ts` (switched on in hosted CI by `BUTLER_ROUTINES_BROWSER_TESTS=1`) and the whole `scripts/test-db-restore.sh` were not run locally: hosted CI is the arbiter. The restore drill now seeds a holiday row and checks the restored row and the SELECT, INSERT and DELETE grant (no UPDATE or TRUNCATE).

The downgrade refusal while a `holiday` receipt exists is reasoned from the check constraint and the sealed receipts, not tested.

## Remains and risks

- Owner approval (given 10 December 2026, conditional on a clean independent review): the new database grant (SELECT, INSERT, DELETE on `routine_holidays` to the runtime role) and migration `0046`; the application and workers share that role, as stated for spec 095. The owner approved both on 10 December 2026, conditional on a clean independent review (given at `04f450c`); see [DECISIONS.md](../../DECISIONS.md).
- Holidays are not shown in the preview and a holiday added after a date was processed does not change its sealed receipt.
- The browser shows the generic 409 message for a duplicate holiday ("The routine changed…"), which is inaccurate for this case.
- Past holidays are never pruned; members remove them by hand when the 64-date cap is reached.
- Any member of a scope can change that scope's list; there is no per-date ownership or approval.
- Not done: delegation, shifting a skipped date, external holiday data, calendar writes.
