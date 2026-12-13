# Plan

Frontend only. Backend, migrations, grants and audit mappings are unchanged: the four reads already supply
authority, scope, strictness and audit-before-release (R2).

1. `frontend/src/operations-report.ts`: pure `composeReport(inputs, started)` over already-parsed reads. Each read is
   `{ok, value}` or `{ok: false}`. It keeps only `totals`, `access_change` and `denied_access` from each audit window,
   derives coverage per R3, drops identifiers, and computes `expires_at` per R6. No request, storage or clock reading
   other than the `started` it is given.
   Review correction: `runReport(reads, started, signal, current, now)` takes the four reads as functions and returns
   one outcome (`report`, `discarded`, `expired`, `unauthorized`, `access_lost`, `unavailable`). It holds every
   decision the component used to make inline (discard, 401, 403/404/410, all failed, binding expiry), so each is
   unit-testable with injected reads and no browser.
2. `frontend/src/OperationsReportSection.tsx`: same generation counter, `AbortController`, 60-second timer,
   hidden-tab and session-change clearing as the sibling sections. It calls `runReport` with the existing
   `readAuditSummary` (24h, 7d), `readWorkStatus` and `readCapacityStatus`, and only maps each outcome to state and
   message. Pending status (R8): fixed text in the existing `role="status"` line, `aria-busy` on the region, button
   disabled. Renders nothing without `technical_admin`.
3. `frontend/src/OperationsPanel.tsx`: mount the section after the capacity section (unchanged).
4. Tests:
   - vitest `operations-report.test.ts`: the earlier composition cases plus `runReport`: expiry at the limit and
     after it, earliest read limit, missing stream, stale capacity, all four failing, one failing, 403/404/410 and 401
     (401 wins), abort and non-current discard, each read issued once for 24h and 7d only.
   - vitest `operations-report-lane.test.ts`: reads `scripts/test-containers.sh`, `scripts/test-ci-browser.sh` and
     `calendars.spec.ts` as text and checks the container line runs `calendars.spec.ts` with
     `BUTLER_CALENDAR_BROWSER_TESTS=1`, that the file's one skip is that variable gate, that all eight report cases
     are named exactly once inside the `operations overview` group, and that none is skipped or focused. This is a
     static check of selection, not a browser run.
   - Playwright (real stack) in `frontend/e2e/calendars.spec.ts`, same `operations overview` serial group, eight
     cases. The three streams are fixtures built from the real response with fixed counts, queue states and capacity
     bytes, so assertions are exact text and do not depend on what the stack recorded. Cases: explicit action,
     pending status and exactly four POSTs, exact per-window counts, queue states, partial and unsampled capacity,
     keyboard and 320 px; missing streams; all four failing; expiry through `page.clock`; discard after hiding
     (waits for the held response instead of a fixed sleep); 403 while another read is in flight; no requests for a
     session without `technical_admin`; sign-out while a read is in flight (the cached admin cookies are dropped
     afterwards because the session is revoked).
   No new browser file, so `scripts/test-containers.sh` is unchanged; it already enables `calendars.spec.ts` through
   `BUTLER_CALENDAR_BROWSER_TESTS=1`.
5. Backend authorization tests are unchanged; they already cover each read (Specs 072, 073, 096).

Migrations and grants: none, and none proposed. The status records are updated in the A6 step.

## Correction: sign-out browser case

The browser case signs out through the visible Sign out button (App.tsx `logout()`), not a direct logout request, with the read held by a route gate until after sign-out. Revocation and 401 stay in their own cases. Tests only; no product change.

## Correction: held work route in the sign-out case

The sign-out case registers only the audit and capacity synthetic handlers. Its own work-status route does `route.fetch()` while signed in, asserts status 200 and four queues, applies the same synthetic queue states, waits on the gate, then `route.fulfill`s (tolerating a page-aborted request). Test only; no product change.
