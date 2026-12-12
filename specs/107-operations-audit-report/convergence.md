# Convergence

Cross-check of spec.md, plan.md and tasks.md against the code, on main `8890007`. Branch engineering; synthetic data
only. Nothing here is merged, independently reviewed or accepted.

## Implemented

- R1, R2: `OperationsReportSection` in the Operations panel, rendered only with `technical_admin`; **Generate
  operations audit report** (**Refresh** once shown) reads `audit-summary` 24h, `audit-summary` 7d, `work-status`
  and `capacity-status` through the existing `readAuditSummary`, `readWorkStatus` and `readCapacityStatus`. No
  backend, route, migration, grant or audit mapping changed.
- R3, R4: per-stream observation time, coverage (complete for what the read covers, partial, unavailable) and
  limit text (combined access-change category, no particular-error breakdown, overlapping windows not combined,
  queue states without counts, a latest capacity sample is not a trend).
- R5: `composeReport` keeps only totals, access changes and denied access per window; no actor id, event detail or
  derived count.
- R6, R7: same generation counter, abort, 60-second timer, hidden-tab and user/CSRF/scope-membership clearing as
  the sibling sections; a late response is dropped unread; 401 signs out; one failed read leaves its stream
  unavailable; four failures show one fixed message.
- Deviation from the sibling pattern: none intended. Differences are that the section issues four reads and takes
  the earliest `valid_until`.

## Tested, by level

- Unit (vitest, run): the whole frontend suite passed (48 files, 1249 tests). New `operations-report.test.ts`
  (5 tests): coverage rules for audit, work and capacity, windows kept separate and uncombined, failed window or
  read shown unavailable and empty, no identifier keys, capacity shape without a trend field, expiry as the earliest
  limit. These tests were not mutation-checked.
- Frontend build (`tsc -b && vite build`): passed. It does not cover `e2e/`.
- Backend (`pytest -m 'not integration'`, run): 3032 passed, 51 failed, 652 errors, the same counts as earlier
  slices on this host (recovery-set fixtures fail to generate their set). This slice changes no backend file, so
  these are not from it, but the backend step of `make check` therefore does **not** pass here and stops the target.
  ruff check and format passed. `make frontend` and `make policy` were run on their own and passed.
- Browser (Playwright, real stack): case "operations audit report is explicit, shows coverage and limits per
  stream, and discards stale responses" written in `frontend/e2e/calendars.spec.ts` (nothing before the click,
  four POSTs with windows, coverage and limit copy, failed 7d window, failed capacity read, response discarded
  after hiding, keyboard Enter, no horizontal overflow at 320 px). It sits in the `operations overview` group that
  `scripts/test-containers.sh` runs through `BUTLER_CALENDAR_BROWSER_TESTS=1`, so no script change was needed.
  **Not run here**, and not type-checked (the attempt needed approval that was not available). Its selectors and
  expected copy are unverified against a running page.
- Not exercised: a session without `technical_admin` (the finance-peer case never shows the panel, and the browser
  case does not assert zero requests for it); scope loss or sign-out while a read is in flight (only the hidden-tab
  path is covered in the browser; the shared clearing code is the same); the narrow-viewport layout was checked
  only by an overflow assertion, not by sight.
- PostgreSQL operations authorization tests: **not run** (no disposable PostgreSQL here). They are unchanged and
  cover each read.

## Remaining

- Run the browser case, the PostgreSQL operations tests and `make check` on a host where they work, and record the
  exact head.
- Open questions in spec.md are unanswered by the owner: whether an on-demand report counts toward OPS-10, whether
  four audit events per generate are acceptable, the "Unavailable" wording for an unsampled capacity stream, and
  periodic reports, history (migration 0050), scheduling, delivery and retention (any migration or grant awaits owner approval).
- No periodic or scheduled reporting, no history, no trend, and no Gate 10 acceptance. Status records are updated in
  the A6 step.
