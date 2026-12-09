# Spec 092 plan and tasks

Recorded at review.

## Plan

Backend `backend/app/routines.py` (`briefing_items`) and its call in `backend/app/calendars.py` (`briefing`), made before any task query; frontend `calendars-api.ts` (parser), `daily-overview.ts`, `DailyOverviewPanel.tsx` and `CalendarPanel.tsx`; documentation. No migration, grant, permission or write path. Rollback: revert; no data changes. Lock order: routine rows are read `FOR SHARE` before any task row, as every routine mutation locks; spec 090's candidate query reads routines without a lock after the tasks and must not take one.

## Tasks

- [x] Recorded occurrence labelled, follows task state, forget removes it and does not count as unreadable (`backend/tests/test_routine_briefing.py`)
- [x] Window and display timezone; zone ahead of the routine zone (`backend/tests/test_routine_briefing.py`)
- [x] Missed and skipped receipts; order by agenda key, not receipt id (`backend/tests/test_routine_briefing.py`)
- [x] Creator-only and scope isolation; tasks of another owner, scope or state never released (`backend/tests/test_routine_briefing.py`)
- [x] Truncation and unreadable counts; version 1 unchanged and reads no routines (`backend/tests/test_routine_briefing.py`)
- [x] Audit records released routines and linked tasks, no text (`backend/tests/test_routine_briefing.py`)
- [x] Overlap with spec 090 on one routine (`backend/tests/test_routine_briefing.py`)
- [x] Strict browser parser and Calendar-panel notes (`frontend/src/daily-overview.test.ts`, `frontend/src/calendars-api.test.ts`)
- [x] Restricted-role PostgreSQL: lock order, audit, second member (`backend/tests/integration/test_routine_briefing_postgres.py`)
- [x] Documentation and status records
