# Tooling 002 — Two failing test cases on main (Foundation CI 49182435081)

Tooling batch, not a product feature. Source: the slice brief (task t_81b84d80, alert 14322 / 14336), released under the
owner's standing delegation; this text does not treat that as owner acceptance of the slice. Based on `main` at
`c3313e1` (PR #150 merged). Synthetic data only. This text is not a review verdict or acceptance.

Folder name: `tooling-` prefix as in `tooling-001-`, because the two cases belong to two features (087 leakage coverage and
107 operations audit report) and no product behaviour changes.

## Evidence used

Hosted CI logs for run 49182435081 as supplied read-only by A1/Muse (backend job 151298444363, containers job 151298444365).
Nothing was fetched with `gh` by this worker.

## Case 1 — `test_mvp_leakage.py::test_page_boundaries[notifications]`

Observed: `POST /api/v1/reminders/schedule` inside `Notifications.create_row` (`backend/tests/mvp_leakage_support.py`) answered
`{"detail":"Access denied"}`; the assertion printed only the body.

Finding. The body is not a 403 signature. `identity.denied` returns the same `"Access denied"` body for every status except 429 (401,
403, 404, 409 and 422 alike), and the log does not show the status. The brief's "HTTP 403" is therefore **not evidenced**; the
public log does not say which branch fired and this spec does not claim to know from the body alone.

Cause supported by runtime evidence: the fixture picks `when = now + 1 s` (`fixtures.due_time`) and the route then re-reads its own
clock; `task_reminders.operate` refuses with 422 (`reminders.invalid_time`, same generic body) unless `now < when`. On a loaded
runner (the case ran at the end of a 650 s run) more than one second can pass between the two readings. A scratch run on
Mac (Python 3.14) with an artificial 1.2 s stall between computing `when` and sending the request failed with exactly the CI message at the
CI line; with the status added to the message and a 5.5 s stall it showed `(422, '{"detail":"Access denied"}')`.

What the evidence does **not** show: that this was the branch on the hosted runner. The hosted status code is unknown. The
change below makes the next occurrence say which status it was.

### Requirements

- R1. `fixtures.due_time()` returns a time far enough ahead (5 s) that a stalled request still schedules in the future. Delivery
  still runs under a clock frozen at that time, and cleanup still waits until it (`wait_until`), so the added cost is bounded by the
  margin once per scenario tail.
- R2. The schedule assertion stays `== 200` and now also reports the status code.
- R3. No access rule, route, policy, audit or database change. No retry.

## Case 2 — `e2e/calendars.spec.ts` "operations audit report discards a response that arrives after the tab is hidden"

Observed: `route.fetch: Test ended` at `calendars.spec.ts:278:108`, ran at [30/54]; five later cases did not run. Column 108 of
line 278 is the `await route.fetch()` of the shared synthetic `audit-summary` handler, not the held `work-status` handler.

Finding (static reading; the browser lane did not run here). One click starts four reads: two `audit-summary` windows, `work-status`
and `capacity-status`. Hiding the tab aborts the page-side requests, but a handler's `route.fetch()` runs in the test's API request context and is
not cancelled. The test waits only for the held `work-status` handler (`settled`), so on a slow stack the test body can end while an `audit-summary`
(or capacity) fetch is still running, which Playwright reports as "Test ended". The 0.47 s between the case start and the failure is consistent
with this; it is not proof.

### Requirements

- R4. Before the discard checks the test lets every in-flight route handler finish (`page.unrouteAll({behavior:'wait'})`), so the
  checks cover the arrival of every late response. A late fulfil of an aborted request is expected to throw and is ignored there,
  exactly as the existing held handler already ignores its aborted continue.
- R5. The held `work-status` response, the "hidden" status text, the zero `audit` regions and the unhidden end state are unchanged. The next
  three cases of the serial group are untouched.
- R6. No new retry, skip, timeout change, recording change or `scripts/test-containers.sh` change (the case is already in the lane).

## Clarifications

- Q1. Is the hosted failure a 403? Open: the log does not show it. No change relies on it.
- Q2. Does `unrouteAll({behavior:'wait'})` complete without throwing when a late fulfil hits an aborted request? Open: unknown without the
  browser lane; the `.catch` covers the throw. If the lane still shows "Test ended", the drain is not enough and the cause is elsewhere.
- Q3. Should the 5 s margin be a different value? Open for the owner or reviewer; it is a test-time cost, not a product setting.

## Owner approval

No migration, database grant, permission or product change is part of this slice, so nothing here awaits owner approval.
