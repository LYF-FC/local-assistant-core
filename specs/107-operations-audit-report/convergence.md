# Convergence

Cross-check of spec.md, plan.md and tasks.md against the code, on head `68a0d53` plus the review-correction commit.
Branch engineering; synthetic data only. Nothing here is merged, independently re-reviewed or accepted.

## What this correction answers

The independent A4 report was not available to this correction. The points below come from the task text only, so
any A4 finding not in that text is **not** known to be addressed.

| Point | Where | State |
| --- | --- | --- |
| Binding 60-second expiry | `runReport` returns `expired` when `now >= expires_at` (R9); timer kept | Unit tested (at the limit, after it, earliest read limit); browser case with `page.clock` written, not run |
| Missing and stale streams | unavailable stream stays empty; stale capacity is partial | Unit tested; browser fixtures written, not run |
| All reads failing | `unavailable` outcome, fixed text, no report | Unit tested; browser case written, not run |
| Non-technical admin, zero requests | component refuses before any request; no navigation for the peer account | Browser case with a request listener written, not run. No unit or component render test: the repo has no component test tooling |
| 403 scope loss | 403/404/410 from any read clears the whole report (R7); previously the other streams stayed visible | Unit tested; browser case (403 while another read is held) written, not run |
| Sign-out while a read is in flight | abort on session change; late response discarded; a 401 signs out | Unit tested through abort and `current()`; browser case clicks the visible Sign out button while the read is held (see the second correction), written, not run |
| Accessible pending status | status text, `aria-busy`, disabled action (R8) | Browser assertions written, not run. Not checked with a screen reader |
| Deterministic fixtures incl. capacity | three streams built from the real response with fixed counts, queue states, capacity bytes; no fixed sleep | Written, not run |
| Container lane selects the case | static test `operations-report-lane.test.ts` | Run and passing; it reads files, it does not run a browser |
| Test claims | see "Corrections to earlier claims" | Done |

## Implemented

- R1, R2: unchanged. Same four reads through `readAuditSummary`, `readWorkStatus`, `readCapacityStatus`; no
  backend, route, migration, grant or audit mapping changed.
- R3–R5: unchanged composition (`composeReport`).
- R6, R9: `runReport` in `operations-report.ts` decides discard, expiry and failure; the component only maps outcomes.
- R7: 401 signs out; 403/404/410 clears all and shows the access message without signing out; other failures leave
  one stream unavailable; all four failing shows one fixed message.
- R8: pending text in the existing status line, `aria-busy`, disabled action.

## Tested, by level

- Unit (vitest, run): `make frontend` passed, 49 files, 1258 tests (earlier head: 1249 in 48 files). In
  `operations-report.test.ts` 7 tests were added for `runReport`; `operations-report-lane.test.ts` has 2. None were
  mutation-checked (no deliberately broken variant was run against them).
- Frontend build (`tsc -b && vite build`): passed, under Node 22.23.5 (the package asks for Node 26; npm warned).
  It does not type-check `e2e/`.
- Browser (Playwright, real stack): eight cases in `frontend/e2e/calendars.spec.ts`, inside the `operations overview`
  serial group that `scripts/test-containers.sh` enables through `BUTLER_CALENDAR_BROWSER_TESTS=1`. **Not run, and
  not type-checked**: running Playwright needed an approval that was not available, so its list mode did not run
  either. Selectors, expected copy, route precedence (`route.fallback` to the fixture) and `page.clock` behaviour are
  unverified against a running page. One new risk: the sign-out case revokes the cached administrator session, so it
  clears the cached cookies and the next case signs in again (one extra login).
- Lane selection: proved statically only (see above). The container script is unchanged.
- Backend (`make check`, run): ruff check and format passed. `pytest -m 'not integration'`: 3032 passed, 51 failed,
  652 errors, the same counts as on the previous head (recovery-set fixtures fail to generate their set, and
  `test_calendar_fetch` has a failure); this correction changes no backend file. The backend step therefore does
  **not** pass on this host and `make check` stops there. `make frontend` and `make policy` were run on their own and
  passed.
- PostgreSQL operations authorization tests: **not run** (no disposable PostgreSQL here). Unchanged.

## Corrections to earlier claims

- The earlier convergence said the browser case checked "a session without `technical_admin`" only in passing and
  "scope loss or sign-out in flight" not at all; those now have written cases, still unrun.
- The earlier case asserted real-stack values (capacity "Unavailable", "Observed 20"). Those depended on what the
  stack had recorded and are replaced by fixtures.
- The earlier case's fixed 500 ms wait after hiding could pass before the late response arrived; it now waits for
  the held response.
- The earlier statement that the whole frontend suite was 48 files, 1249 tests is superseded by 49 files, 1258.

## Remaining

- Run the eight browser cases, the PostgreSQL operations tests and the full backend suite on a host where they work,
  and record the exact head.
- Obtain the A4 report text and check it against the table above.
- Open questions in spec.md are unanswered by the owner (whether an on-demand report counts toward OPS-10, whether
  four audit events per generate are acceptable, the "Unavailable" wording for an unsampled capacity stream, and
  periodic reports, history, scheduling, delivery and retention; any migration or grant awaits owner approval).
- No periodic or scheduled reporting, no history, no trend, no Gate 10 acceptance. Status records are updated in the
  A6 step.

## Correction: browser fixture rejected by the strict parser

- The first run on a disposable Linux host reached Playwright; the first report case failed and seven were skipped.
  The work-status fixture set reminders to `stalled`, which `parseWorkStatus` rejects by design (reminders have no
  stalled state), so the work stream was unavailable. The fixture now sets approved jobs `stalled` and reminders
  `overdue`, and the paired expectation reads "Approved jobs: stalled" and "Reminders: overdue". Parser and product
  auth are unchanged. The audit and capacity fixtures were checked against their parsers by reading; they satisfy them.
- Level: frontend unit suite 49 files, 1258 tests passed after the change; repository policy check passed. The
  browser cases were not run here and need the Linux host again.

## Correction: hidden-tab browser case waited for a response that cannot exist

- The exact-head run at 1bf9280a had 4 passed, 1 failed, 3 skipped. The failing case ("discards a response that
  arrives after the tab is hidden") timed out in `page.waitForResponse`; serial mode then skipped the 403-in-flight,
  non-admin and sign-out cases.
- Cause, by reading the code: hiding the tab calls `clear`, which aborts the in-flight read. An aborted browser
  request never yields a response event, so the wait could never resolve. This is a test defect; the product path
  (abort, then discard by generation and `document.hidden`) is correct and unchanged.
- Fix: the test now holds the work-status route, hides the tab, releases it, and waits for the route handler to
  finish (continuing an aborted request is allowed to throw), then runs the same assertions: no stream present and
  the hidden message still shown. No assertion, parser or product code was weakened or changed.
- Level: not run. The browser cases need the Linux host; the fix is unverified until the A5 exact-head rerun, which
  must show all eight cases passed and none skipped.

## Correction: non-admin browser case waited for network idle

- The exact-head run at 9baa0329 had 6 passed, 1 failed, 1 skipped. The failing case ("is not shown, and nothing is
  requested, without technical administration") timed out at its last line, `waitForLoadState('networkidle')`. The
  skipped case ("discarded when the session is signed out while a read is in flight") follows it in the same serial
  group; Playwright skips the rest of a serial group after a failure, so it is collateral, not a separate defect. This
  is read from the run record and the serial structure; the skipped case was not run separately.
- Cause, by reading: network idle is an event the page may never reach, so the wait could not be relied on. No
  distinct product defect was shown; server and client authorization are unchanged, and the finance peer 403 cases stay
  in "finance membership alone exposes no operations view and server denies access".
- Fix: the case keeps the request counter and `expect(requested).toEqual([])`. The final wait is now `load`, then one
  same-origin `/api/v1/auth/session` fetch (not an operations path) awaited inside the page, then one timer turn. That
  gives any stray operations request from the rendered view a real chance to be issued and counted first. It is a
  bounded readiness signal, not proof of absence beyond that point.
- Level: frontend typecheck, lint and unit suite are recorded in the handoff. The browser case was not run here; it is
  unverified until the A5 exact-head rerun, which must show all eight cases passed and none skipped.

## Correction: sign-out case bypassed the UI session update

- The raw Playwright run of the non-admin-corrected candidate gave 7 passed, 1 failed, 0 skipped. The sign-out case now
  executed and failed: it called `/api/v1/auth/logout` directly through the request helper, which revokes the server
  session but never runs `logout()` in `App.tsx`, so the page had no reason to show Sign in. This is read from the
  task brief's run result; I did not reproduce it here.
- Cause: a test defect, not a product defect. `App.tsx` `logout()` awaits `signOut`, then `setSession(null)`, which
  unmounts the report and aborts its reads (unit tested). No product code changed.
- Fix (`frontend/e2e/calendars.spec.ts`): the case holds the `work-status` read with a route gate and waits until the
  route has actually seen it (`held === 1`); clicks the visible `Sign out` button; waits for Sign in and for the report
  region and stream text to be gone; only then releases the gate (the handler tolerates a page-aborted request) and
  asserts again that nothing reappears. The direct-logout shortcut is gone from this case.
- Kept unchanged: revocation and 401 coverage live in the separate cases ("clears everything when one read returns
  403", "honors actual session revocation"); no denied fixture response is parsed as a success shape; no
  authorization or stale-result assertion was weakened.
- The case is in `calendars.spec.ts`, which `scripts/test-containers.sh` already runs; no switch-on change was needed.
- Level: not run here (browser). Must show all eight cases passed, none skipped, at the A5 exact-head rerun.

## Correction: held work route called the real backend after sign-out

- The Docker browser run on 6f395f66 gave 7 passed, 1 failed, 0 skipped (read from the task brief; not reproduced here). The sign-out case now executed through the real UI; its only failure was in the fixture (`calendars.spec.ts`, generic work handler): the held route's `fallback()` after sign-out reached the stacked generic work handler, whose `route.fetch()` ran without a session and returned a denial body, and `queues![0]` was dereferenced on it.
- Cause: a test fixture defect, not a product defect. No product code, authority or grant changed.
- Fix: the case registers only the audit and capacity synthetic handlers. Its own work-status route fetches the real response while signed in, asserts 200 and four queues, applies the same synthetic queue states, holds on the gate, and fulfils that copy only after sign-out (a page-aborted request is tolerated, as before). Fixture errors are not blanket-ignored; the revocation/401 and no-operations-requests cases are untouched.
- Level: frontend typecheck/lint results are in the handoff. The browser case was not run here; it must show all eight cases passed, none skipped, at the isolated rerun. `calendars.spec.ts` is already switched on in `scripts/test-containers.sh`.

## Historical record at 84028e06 (recorded, not re-run here)

- Exact head `84028e06`: the browser run recorded 8 passed, 0 skipped, 0 unexpected, 0 flaky, and the full local
  PostgreSQL run passed. These results are read from the task brief and the integrator report; I did not reproduce them
  in this correction. The raw receipts are local files on the build host and are not committed.
- This is a dated record for that one head. It does not carry to any later head: validation of any new head, including
  this documentation-only correction, is still open and must be re-run on that head.
- Earlier "not run" lines above are dated history for their own heads and are unchanged.
- Starting brief base `62b7cdd` versus reconciled main `4a612212`: the branch merged the latter; the former remains
  the brief's stated starting point.

## Still open after this correction

- Mutation evidence: no deliberately broken variant was run against the new tests; none is claimed.
- Independent verification and acceptance of this slice, and Gate 10 acceptance, are open. Owner questions in spec.md
  remain unanswered. Status records are updated in the A6 step.
- Hosted CI on the final head and a fresh browser and PostgreSQL run on any new head have not been done.
