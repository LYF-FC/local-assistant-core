# Convergence 100

Branch engineering only, synthetic data. Not merged, not accepted. Base: `main` at `2c4f9ab`.

## Implemented

Everything in `spec.md`: the `calendar_overload_day` rule with `freshness`, `next_actions` and its audit key, confirm/dismiss/snooze for the new rule, migration `0048_needs_calendar_rule` (**awaiting owner approval**), parser, wording and the read-only list in both briefing views, and `docs/CALENDARS.md`.

## Tested here

- SQLite API tests (`backend/tests/test_calendar_derived_needs.py`, 17 passing): the bound at 6 and 7 events, per-day and per-source counting, all six source states (by substituting the manual state function) and one real stale snapshot, choices per viewer, private-calendar isolation, next-action content, audit, visibility and caps. The calendar cap test lowers `NEEDS_PER_RULE` to 2, because one owner may hold only 10 sources.
- Frontend unit tests and production build: `make frontend` passed (1194 tests), on Node 22 although `package.json` asks for Node 26.
- `make policy` passed. Ruff check and format check passed.
- `make check` as one command did **not** pass. Its backend test stage fails here in `test_recovery_set_*`, `test_recovery_staging.py` and `test_calendar_fetch.py` (one test, an extra macOS environment variable). Those files import none of the modules this slice changes. They were not run against the base commit, so that they fail there too is not verified.

## Not run

- PostgreSQL tests: the constraint and runtime-role case, the `0048` downgrade/upgrade round trip, the moved head pins and the restore drill.
- Browser tests, including the new case in `frontend/e2e/calendars.spec.ts`. That file is already switched on in `scripts/test-containers.sh`.

## Remaining

- Owner: approve or reject migration `0048` and the `next_actions` audit key; answer the open questions in `spec.md`.
- Hosted CI for the PostgreSQL and browser cases.
- Status records are updated in the A6 step.
