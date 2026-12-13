# Tasks

- [x] T1 `operations-report.ts` composition (R3, R5, R6)
- [x] T2 `OperationsReportSection.tsx` generate, refresh, clear and discard (R1, R2, R6, R7)
- [x] T3 Mounted in `OperationsPanel.tsx` (R1)
- [x] T4 Limit copy per stream (R4)
- [x] T5 Unit tests `operations-report.test.ts` (R3, R5, R6)
- [x] T6 Real-stack browser case in `calendars.spec.ts` (R1–R7); first version, replaced by T12
- [x] T7 Frontend suite and build run; `make check` run
- [x] T8 convergence.md written

Review correction (A4 report points, this head):

- [x] T9 `runReport` outcome function with injected reads; component maps outcomes (R6, R7, R9)
- [x] T10 403/404/410 clears the whole report; 401 wins; parser rejection leaves one stream unavailable (R7)
- [x] T11 Pending status text, `aria-busy`, disabled action (R8)
- [x] T12 Browser cases rewritten with deterministic fixtures (eight cases, see plan); written, not run here
- [x] T13 Unit tests for expiry, missing and stale streams, all failing, 403/401, discard, read set (R6, R7, R9)
- [x] T14 `operations-report-lane.test.ts` static proof that the container lane selects the cases
- [x] T15 spec.md, plan.md, tasks.md and convergence.md updated and cross-checked
- [ ] T16 Run the browser cases and PostgreSQL operations tests on a host that has them (not possible here)

- [x] Sign-out-in-flight browser case: click the visible Sign out button while the read is held; release afterwards and confirm the report stays gone (written, browser not run).
- [x] Isolate the held work-status route in the sign-out case (fetch and validate while signed in, fulfil after sign-out; no stacked generic work handler) (written, browser not run).
