# Tasks 100

- [x] T1 Rule, source type and eligibility in `needs.py`
- [x] T2 Migration 0048, model constraint, pinned heads
- [x] T3 Calendar candidates with freshness in `calendars.py`
- [x] T4 `next_actions` section, audit key, notice
- [x] T5 Parser, wording, next-actions view
- [x] T6 SQLite API tests (bound, six states, choices, caps, visibility)
- [x] T7 Frontend unit tests
- [x] T8 PostgreSQL and browser cases written (not run here; run in CI)
- [x] T9 `docs/CALENDARS.md`, checks, convergence
- [x] T10 Withhold dismiss for the calendar rule (server, view, wording, tests written); record the owner decision of 11 December 2026
- [ ] T11 Run the checks for T10, then A4 and A5 post-fix checks (derived views are regenerated)

## Checklist (before code)

- Synthetic data only; no provider, network or model call.
- Identifiers only in candidates, next actions, state and audit.
- One requested scope; owner-only private records; commit-before-release audit unchanged.
- Migration described; approved by the owner for the smaller scope on 11 December 2026.

## Analyze (spec against plan against tasks)

Every spec section maps to a task: calendar rule T1 and T3, next actions T4, choices T1 and T2, migration T2, audit T4, interface T5. One conflict with the slice brief: it expected no migration, but the spec 099 constraint refuses a new rule name. Recorded in `spec.md`.
