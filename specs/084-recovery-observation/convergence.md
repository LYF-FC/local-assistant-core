# Spec 084 convergence

**Implemented:** the table, the route, the audit mapping and the panel described in [spec.md](spec.md). Nothing records events, so a real installation shows "none observed".

**Tested, synthetic only:**
- SQLite: categories and boundaries, authority, audit failure (`backend/tests/test_operations_recovery_status.py`).
- PostgreSQL: restricted role, refused times, uniqueness, age buckets, audit release (`backend/tests/integration/test_recovery_status_postgres.py`, `test_migrations.py`).
- Parser: `frontend/src/operations-recovery-api.test.ts`. Panel: the recovery case in `frontend/e2e/calendars.spec.ts`.
- Restore: observation rows, guards and role rights in `scripts/test-db-restore.sh`.

**Not verified or accepted:** no real backup, restore, host or recorder. No gate or register status changes.

**Left open:** a later failed backup does not invalidate an earlier successful one (no backup identity yet); newest rows are hidden if the application clock lags the database by more than 5 seconds; no retention or export.
