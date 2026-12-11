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

### First run, before the merge of spec 099

These results are for the implementation (`2c63b06`) on base `5c7e0fe`, before spec 099 and the Node guard
were merged into the branch.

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

### Local validation of `70e58c9`, after the merge

Head `70e58c9` includes `origin/main` at `08aded0` (merge `a9fb40c`). The validation log reports:

- passed: Ruff check and format, repository policy, CI scope tests, the frontend install, tests and build,
  the owner rehearsal, Cobrain and readiness tests, and the PostgreSQL integration suite in a disposable
  container. For PostgreSQL it gives one result for the suite, with no test names, counts or database role.
- backend unit tests: 2872 passed, 51 failed, 652 errors, 1375 deselected. The validation step counts this as
  a pass because it allows only known Mac-baseline failures; the log does not list the failures.

### Review fix after `70e58c9`

Independent review found that provider-calendar hits showed the unchanging `setup_required` status and no
fetch time. They now show the sync status, blocked reason and last successful fetch. Frontend tests then
passed (44 files, 1208 tests) on Node 22, although the project requires Node 26. The production build,
`make policy`, the backend tests and PostgreSQL were not run again; the fix changes no backend code.

### Preview fix after `e63f00c`

The preview of a provider-calendar hit still showed `setup_required` and "No stored snapshot" after a
successful sync, because the protected read route did not return the sync state. It now returns the
listing's `mode` and `sync` summary and the preview shows it. New cases cover a synchronized and a
blocked synthetic provider (SQLite and frontend unit tests). **Neither they nor any lint, build or
policy check was run:** the session's permission mode refused the commands. This changes backend code,
so the earlier backend and PostgreSQL results do not cover it. A4 and A5 post-fix checks are pending.

Limits: the preview lists no synchronized events; a sync status of `ok` is not a freshness judgement
(the last successful fetch is shown, without a stale mark); the Calendar view's selected-source header
still prints the stored `setup_required` status.

### Provider display coverage after `d743672`

One browser case in the scoped-search block of `e2e/calendars.spec.ts` submits a search through **Search
records**, opens the provider calendar hit, and expects the sync status and last successful fetch in both,
with no `setup_required`. The file is already run by `scripts/test-containers.sh` with
`BUTLER_CALENDAR_BROWSER_TESTS=1`. The source is a real empty one; the hit, `mode` and `sync` are added to the real
responses, so the case proves the display, not a provider synchronization or the server's sync summary
(the latter is covered by the SQLite test). **The case has not been run or type-checked.** The frontend build
does not include `e2e/`, and the permission mode refused a standalone type check.

Local checks with this change (they also cover the `d743672` preview fix, which had none):

- `make check` did **not** pass: it stops in the backend tests. Ruff check and format passed; 2874 backend
  tests passed, 51 failed and 652 errored, in `test_recovery_set_*.py`, `test_recovery_staging.py` and
  `test_calendar_fetch.py`, the same files and failure counts as recorded above.
- `make frontend`, run separately: 44 files, 1213 tests and the production build passed, on Node 22
  (the project requires Node 26).
- `make policy`, run separately: passed (some owner rehearsal cases are skipped by the suite itself).

## Not run

- Browser tests, including the new provider case. No browser test was written for the routine or approval
  sections or the routine reread. The existing scoped-search browser tests in `e2e/calendars.spec.ts` now
  make three more real requests per search and have not been run against this change.
- PostgreSQL integration tests since the preview fix changed backend code.

## Remaining

- Hosted CI; the added sweeps and boundary cases lengthen the PostgreSQL job, which has a time budget.
- The open owner questions in `spec.md`, owner review and acceptance.
- Shared files that other search or leakage work may also change: `mvp_leakage_support.py`,
  `mvp_leakage_inventory.py`, `record-search.test.ts`.
