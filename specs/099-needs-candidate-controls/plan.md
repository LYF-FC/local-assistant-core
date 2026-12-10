# Plan 099

1. Migration `0047_needs_candidate_states` and model `NeedsCandidateState`: columns id, owner_id, scope_key, rule, source_type, source_id, state, snoozed_until, created_at, updated_at; unique (owner_id, scope_key, rule, source_type, source_id); `ck_needs_candidate_*` checks for scope, rule with its source type, and exactly one of state or snooze. Runtime role: SELECT, INSERT, UPDATE.
2. `backend/app/needs.py` holds the one definition of "which records can be a candidate for this viewer" per rule, the hidden-state filter, and the three actions. The briefing and the actions both use it, so they cannot disagree about visibility.
3. `backend/app/calendars.py` `needs_candidates()` uses those queries, adds the two rules and marks confirmed items. Reads still take no row locks.
4. Writes use `manual_tasks.authority` (session, CSRF, scope grant lock) and a single `INSERT .. ON CONFLICT DO UPDATE`, so concurrent actions cannot fail on the unique key.
5. `backend/app/needs_routes.py`, registered in `main.py`.
6. Frontend: parser and action call in `calendars-api.ts`, wording in `daily-overview.ts`, controls in `NeedsCandidates.tsx`, reload hook in `CalendarPanel.tsx` and `DailyOverviewPanel.tsx`.
7. Update the places that pin the migration head or list every table or route.

Not touched: `routine_contracts.py`, `routine_worker.py`, `RoutinesPanel.tsx` (spec 098), status records.

## Constitution check

PostgreSQL and FastAPI/React preserved; explicit one-scope reads and writes; audit committed before release; no new dependency, external effect or real data. The migration and the new grant need negative tests on disposable PostgreSQL and owner review.
