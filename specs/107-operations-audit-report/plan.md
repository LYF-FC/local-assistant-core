# Plan

Frontend only. Backend, migrations, grants and audit mappings are unchanged: the four reads already supply
authority, scope, strictness and audit-before-release (R2).

1. `frontend/src/operations-report.ts`: pure `composeReport(inputs, started)` over already-parsed reads. Each read is
   `{ok, value}` or `{ok: false}`. It keeps only `totals`, `access_change` and `denied_access` from each audit window,
   derives coverage per R3, drops identifiers, and computes `expires_at` per R6. No request, storage or clock reading
   other than the `started` it is given.
2. `frontend/src/OperationsReportSection.tsx`: same generation counter, `AbortController`, 60-second timer,
   hidden-tab and session-change clearing as the sibling sections. `Promise.allSettled` over `readAuditSummary`
   (24h, 7d), `readWorkStatus` and `readCapacityStatus`; the result is dropped unless generation, signal and
   visibility still match. A 401 clears and calls `onUnauthorized`; all four failing shows one fixed message.
   Renders nothing without `technical_admin`.
3. `frontend/src/OperationsPanel.tsx`: mount the section after the capacity section.
4. Tests:
   - vitest `operations-report.test.ts`: coverage rules, both windows kept separate, failed window or stream
     unavailable and empty, no identifier keys, capacity latest-only shape, expiry as the earliest limit;
   - Playwright (real stack) in `frontend/e2e/calendars.spec.ts`, in the existing `operations overview` serial group
     that `scripts/test-containers.sh` already runs through `BUTLER_CALENDAR_BROWSER_TESTS=1`: nothing requested
     before the click, exactly four POSTs and their windows, per-stream coverage and limit copy, a failed 7d window,
     a failed capacity read, a response discarded after the tab is hidden, keyboard activation and no horizontal
     overflow at 320 px.
   No new browser file, so the container script is unchanged and the case runs in hosted CI.
5. Backend authorization tests are unchanged; they already cover each read (Specs 072, 073, 096).

Migrations and grants: none. Status records are updated in the A6 step.
