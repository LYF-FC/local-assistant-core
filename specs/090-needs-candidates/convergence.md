# Convergence

Spec 090 is implemented on its branch: five identifier-only candidate rules in briefing version 2, a read-only list in the calendar and daily overview briefing views, and no migration. Branch engineering only: not merged, hosted CI not run, and no gate or register status changed.

Local results on a macOS development host:

- `make -k check`: backend 2,291 passed, 51 failed, 652 errors, 1,260 integration cases deselected. The failures seen are in the recovery-set, recovery-staging and calendar-fetch child tests that the delivery workflow records as macOS-only baseline failures. Frontend 911 passed and build passed. Repository policy stage passed.
- New `backend/tests/test_briefing_needs_candidates.py`: 13 passed on SQLite, with no provider store configured. Existing calendar and MVP leakage tests passed apart from the one baseline calendar-fetch case.

Not run: the new PostgreSQL restricted-role case in `backend/tests/integration/test_calendars_postgres.py`, and the new assertions in `frontend/e2e/calendars.spec.ts` (already enabled in `scripts/test-containers.sh` through `BUTLER_CALENDAR_BROWSER_TESTS=1`). Both need hosted CI.

Open for the owner: whether this ruleset is an acceptable definition of relevant household needs; whether candidates ever become actionable.
