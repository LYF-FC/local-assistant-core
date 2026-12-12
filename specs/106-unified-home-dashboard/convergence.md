# Convergence

Cross-check of spec.md, plan.md and tasks.md against the code. Based on main `3bd7733`.

## Implemented

- R1: `Home` is the first navigation button and the initial view (`RecordsWorkspace.tsx`). Nothing is read until
  **Refresh Home**. View switch, scope change, hidden tab, expiry and session/membership change discard the data.
- R2–R6: `frontend/src/home-dashboard.ts` `loadHome` composes the existing readers (`getBriefing`, `listApprovals`,
  `listReminders`, `listFiling` x2, `listNotifications` x2, `readOperations` only with `technical_admin`). Per-source
  `available`/`unavailable`; any 401/403/404/410 throws `HomeDenied` and discards everything; deadline is the minimum of
  60 s, briefing and snapshot validity and the earliest approval expiry. No backend, route, parser or audit change.
- R7–R10, R12: `HomeDashboardPanel.tsx` renders the six named widgets with their own notes and one link each. The
  approvals widget has only a link. A session without `technical_admin` gets an explicit note and `loadHome` makes no
  operations request. A `technical_admin` with no record scope reads only the infrastructure widget.
- R11: the search widget validates with `validQuery` and prefills `RecordSearchPanel` (`initialQuery`/`initialScope`);
  it does not run the search.
- Refactors: `eventFreshness` moved from `DailyOverviewPanel` into `daily-overview.ts` (same text); `labels` and
  `stateLabels` exported from `OperationsPanel.tsx`; small widget styles in `styles.css`.
- Seven existing browser specs that waited for the Memory region after sign-in now click Memory first.
- Not done: R13's native-keyboard and narrow-width behaviour rely on native buttons/inputs and the shared grid; no
  assistive-technology or keyboard walkthrough was performed.

## Tested, by level

- Unit (vitest, run): the frontend suite passed, 48 files and 1291 tests (1244 before). New `home-dashboard.test.ts`
  (47 tests): exact read set and request shape, seven reads without and eight with `technical_admin`, no operations
  request for a non-admin, admin-only read, refusal of ungranted/non-record/invalid selections before any request,
  per-source failure isolation (all eight sources), strict-validation cases, no payload/hash/policy in the approvals
  widget, denial 401/403/404/410 on four sources, abort, deadline/expiry, failure counts and "more" wording, hand-off
  validation. The tests were not mutation-checked.
- Not unit-tested: the React panel (the repository has no component test harness): generation/abort guards, timers
  and the visibility handler in `HomeDashboardPanel.tsx` are covered only by the unrun browser spec.
- Frontend build (`tsc -b && vite build`), `make policy`: passed. The `e2e/` specs are outside `tsc -b` and were
  **not type-checked**.
- `make check` as a whole did **not** pass here: backend step 51 failed, 652 errors, 2962 passed (the same 51/652 counts
  as reported for Specs 103 and 104; first failures are in calendar-fetch and recovery-set tests, none touched by this
  slice; not diagnosed or repeated on the base commit). The frontend and policy steps were then run separately and passed.

## Written but not run here

- `frontend/e2e/home-dashboard.spec.ts` (real stack, 7 tests): landing on Home with no read before refresh, real
  records in the widgets, seven reads and no decision control, no storage, 390 px width; non-admin note with zero
  operations requests; administrator observations and link; expiry with a mocked clock, view switch and hidden tab;
  one failed source; search hand-off without running; widget links. Switched on by adding it to the inbox phase in
  `scripts/test-containers.sh` (same fixtures, fresh login budget, same read-only `check`). Not run: no browser or
  container stack here. Assertions about the seeded agenda task and exact wording are expectations until hosted CI runs.
- Disposable PostgreSQL: not run; no database behaviour, migration or grant changed.
- The A5 synthetic walkthrough (desktop and narrow viewport, non-admin negative case) has not been done.

## Remaining

- Open questions in spec.md (automatic read on landing, default by scope, tasks/documents widgets, day picker,
  run-on-hand-off, Gate 2 acceptance).
- Hosted CI on the exact head, independent review, A5 walkthrough.
- Status records, the master and generated views are updated in the A6 step.
