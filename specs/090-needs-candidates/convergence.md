# Spec 090 convergence

Branch engineering: five identifier-only candidate rules in briefing version 2, a read-only list in the calendar and daily overview briefing views, and no migration. Synthetic data only. Not merged, not verified, not accepted; no status word changed.

## Rules after review

`document_review` lists only the viewer's own documents. The other four rules are as in `spec.md`.

## Tested

- `backend/tests/test_briefing_needs_candidates.py` (SQLite): rule boundaries, version gate, audit field, owner-only and cross-scope cases for routines, filings and notifications, reminder cycle, supersession, scrubbing and truncation.
- `backend/tests/integration/test_calendars_postgres.py`: the runtime role composes candidates within one scope, with failed filing and notification rows beside a second scope.
- Frontend parser tests and the `frontend/e2e/calendars.spec.ts` assertion (enabled through `BUTLER_CALENDAR_BROWSER_TESTS=1`).
- Run results and CI are recorded in the pull request.

## Limits

- Candidates are unconfirmed evidence. An empty list does not mean nothing is needed.
- `task_due` examines only the briefing's task list; many overdue tasks can hide it (`truncated` is then true).
- The browser asks for a one-day horizon; the API accepts 1 to 7.
- Not date-bound: document review, failed filings and failed notifications.

Open for the owner: whether this ruleset is an acceptable definition of relevant household needs; whether candidates ever become actionable (recommended: no, an action surface needs its own spec).
