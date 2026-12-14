# Tooling 002 — plan

Tests only. Files:

1. `backend/tests/mvp_leakage_fixtures.py` — `DUE_MARGIN = 5 s`, `due_time()` uses it (R1).
2. `backend/tests/mvp_leakage_support.py` — schedule assertion message carries the status (R2).
3. `frontend/e2e/calendars.spec.ts` — drain in-flight route handlers before the discard checks in the hidden-tab report case (R4, R5).

Design notes

- Margin rather than patching the application clock during the request: the route, session touch and reminder row all use
  `identity.now_utc`, and PostgreSQL refuses to move `updated_at` backwards, so a patched earlier clock would add a new hazard.
- Cleanup cost: `Notifications.forget` already waits for the real clock to pass each due time. Rows are created in sequence, so
  only the last rows of a scenario wait, bounded by the margin.
- Browser: `unrouteAll({behavior:'wait'})` is used instead of widening a timeout or retrying; it makes the end of the test depend on
  the handlers, not on timing.

Verification plan: reproduce case 1 under a scratch stall (outside the worktree), run the leakage file focus, `make check`.
The browser and PostgreSQL lanes cannot run here and are listed as not run.

Records (project master, feature overview, roadmap, status files) are updated in the A6 step.
