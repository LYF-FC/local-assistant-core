# Spec 086 plan and tasks

Recorded at review, from the plan written with the spec.

## Plan

Rules live in `routines.data` JSONB. Migration `0027_recurring_routines` was reviewed: its CHECK constraints cover version bounds, scope, state/content and occurrence revision/outcome, and its triggers cover plan shape, length (1–366), size (65000 bytes), cursor and identity. No constraint or trigger mentions `frequency`, and no later migration adds one. **No migration is added.**

The change is confined to the rule contract/resolver, the strict browser parser and editor, tests and [routine documentation](../../docs/RECURRING_ROUTINES.md). Routes, worker and persistence code are unchanged.

Rollback limit: Before rolling code back past spec 086, forget every monthly routine (a paused one still breaks the old routine list), and pause or forget routines with exception dates. A routine saved, corrected or resumed by spec 086 code cannot be resumed by older code; correct it with the older code or recreate it.

## Tasks

- [x] Short months, interval alignment and exception removal on all frequencies (`backend/tests/test_routines.py`)
- [x] Weekdays and month days exclude each other; malformed month days and exceptions are refused (`backend/tests/test_routines.py`)
- [x] Monthly receipts, pause/resume, correction and forget through the worker; one task under concurrent workers (`backend/tests/integration/test_routines_postgres.py`)
- [x] Browser parser negatives, legacy-plan reading, preview of excluded dates and short months (`frontend/src/routines-api.test.ts`, `frontend/e2e`)
- [x] Review fixes: month-day negative tests that fail when the range or type check is broken; correct rollback instruction; status records
