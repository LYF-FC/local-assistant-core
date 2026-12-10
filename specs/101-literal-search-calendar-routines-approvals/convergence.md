# Spec 101 convergence

Branch engineering on `codex/muse-spec101-durable`. Not pushed, not merged, not verified on a host, not
accepted by the owner. Synthetic data only. The slice brief is a delegated planner brief, not an owner
decision.

## Implemented

- `search` on `POST /api/v1/calendars/query`, `/routines/query` and `/approvals/query`
  (`calendars.py`, `routines.py`, `approvals.py` and their contracts). Blank search is the unchanged listing.
- Calendar, Routine and Approval sections in **Search records**; reread for calendar and routine hits.
- Leakage suite: `calendar-search`, `routine-search`, `approval-search` surfaces, declared in
  `SEARCH_VARIANTS`; PostgreSQL boundary cases go from 34 to 41.
- `docs/SCOPED_RECORD_SEARCH.md`. Status records are updated in the A6 step.

No new endpoint, table, migration, grant, audit event kind or dependency.

## Consistency check of spec, plan and tasks

The requirements table in `spec.md` matches the code. Two additions were made while implementing: search
responses of calendars and routines carry `checked_at`, and the tests live in new files instead of the spec
091 ones (recorded in `spec.md` and `plan.md` respectively).

## Tested, as separate facts

- Default lane (SQLite): `tests/test_record_search.py` (40 cases), the leakage sweep, boundary cases,
  inventory and control tests (58 passed).
- Sensitivity: breaking, one at a time, calendar matching, calendar case folding, the display-range refusal,
  routine matching, trimming of routine hits, approval matching and approval wildcard escaping each failed at
  least one test.
- Frontend: all 44 files (1192 tests) and the production build passed.
- `make policy` and Ruff check and format passed.
- `make check` did **not** pass here: it stopped in the backend tests with 51 failures and 652 errors, all in
  `test_recovery_set_*.py`, `test_recovery_staging.py` and one `test_calendar_fetch.py` case (the child
  process sees the macOS variable `__CF_USER_TEXT_ENCODING`). This slice changes none of those tests or the
  recovery or fetch code. They were **not** rerun on the base commit, so that they fail there too is an
  inference, not a result.
- `make frontend` was not run as a target; `npm ci`, `npm test` and `npm run build` were run directly.

## Not run

- PostgreSQL under the restricted role, including the new leakage sweeps and boundary cases (only the
  boundary-list assertion was run, which needs no database).
- Browser tests. None was written for the new sections or the calendar and routine reread. The existing
  scoped-search browser tests in `e2e/calendars.spec.ts` now make three more real requests per search and
  have not been run against this change.

## Remaining

- Hosted CI; the added sweeps and boundary cases lengthen the PostgreSQL job, which has a time budget.
- The open owner questions in `spec.md`, owner review and acceptance.
- Shared files that other search or leakage work may also change: `mvp_leakage_support.py`,
  `mvp_leakage_inventory.py`, `record-search.test.ts`.
