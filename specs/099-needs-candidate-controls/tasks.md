# Tasks 099

"Written" and "run" are separate; see `convergence.md`.

- [x] T1 Migration 0047, model, runtime grants
- [x] T2 `needs.py`: eligibility per rule, hidden filter, actions; routes
- [x] T3 Briefing: two rules, state applied before caps, `confirmed`, notice
- [x] T4 Backend tests: both rules, transitions, snooze expiry and bounds, isolation, caps, refusals, audit atomicity
- [x] T5 PostgreSQL test, migration round trip, restore script (written, **not run**)
- [x] T6 Frontend parser, controls, panels, unit tests
- [x] T7 Browser case in `e2e/calendars.spec.ts` (written, **not run**; that spec is already enabled in `scripts/test-containers.sh`)
- [x] T8 Route inventory and migration-head pins
- [x] T9 Local checks; cross-check spec, plan, tasks; `convergence.md` (`make check` does not pass on macOS, see convergence)

## Checklist

- Every rule's eligibility comes from one function used by the briefing and the action check (date windows are applied by the briefing only).
- State is keyed by the viewer; tests cover that one viewer neither sees nor changes another's.
- Refused actions leave no state row (tested).
- The state table and audit metadata hold identifiers, a choice and a time only.
