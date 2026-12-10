# Plan 100

1. `backend/app/needs.py`: add the rule, its source type and its `eligible` query (active, visible calendar source).
2. Migration `0048_needs_calendar_rule` and the matching `models.py` constraint. Move the pinned head in `test_calendar_schema.py`, `test_recovery_staging_postgres.py` and `scripts/test-db-restore.sh`.
3. `backend/app/calendars.py`: in the briefing's source loop keep, per source, the largest per-day event count and the source state; pass them to `needs_candidates`; add `next_actions` and its audit key; reword the notice. No extra calendar query.
4. Frontend: parser in `calendars-api.ts`, wording in `daily-overview.ts`, read-only `NextActions.tsx` used by both briefing views.
5. Tests: SQLite API tests, parser and wording tests, PostgreSQL cases for the constraint, the migration round trip and the runtime role, one browser case in `calendars.spec.ts` (already enabled in `scripts/test-containers.sh`).
6. Documents: `docs/CALENDARS.md` and this folder. Status records are updated in the A6 step.

Choice state is applied before the cap, as in spec 099. Spec 101 is in flight and also touches `calendars.py`; it adds no migration, so `0048` is free at planning time.
