# Spec 090 plan and tasks

Recorded at review.

## Plan

Backend `backend/app/calendars.py` (`needs_candidates` and its call in `briefing`); frontend `NeedsCandidates.tsx`, `calendars-api.ts`, `daily-overview.ts`, `CalendarPanel.tsx` and `DailyOverviewPanel.tsx`; documentation. No migration, grant, permission or write path. Rollback: revert; no data changes.

## Tasks

- [x] The five rules and their boundaries (`backend/tests/test_briefing_needs_candidates.py`)
- [x] Version gate and notice (`backend/tests/test_briefing_needs_candidates.py`)
- [x] Audit field `needs` (`backend/tests/test_briefing_needs_candidates.py`)
- [x] Strict browser parser (`frontend/src/calendars-api.test.ts`, `frontend/src/daily-overview.test.ts`)
- [x] Restricted-role PostgreSQL cases, including failed filing and notification rows with a second scope (`backend/tests/integration/test_calendars_postgres.py`)
- [x] Real-stack browser assertion (`frontend/e2e/calendars.spec.ts`)
- [x] Documentation and status records
- [x] Review fixes: document review is the viewer's own only; tests pin routine, scope, cycle, supersession, scrub, truncation and document-state conditions
