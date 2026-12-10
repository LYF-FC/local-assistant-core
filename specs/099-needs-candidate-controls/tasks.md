# Tasks 099

- [ ] T1 Migration 0047, model, runtime grants
- [ ] T2 `needs.py`: eligibility per rule, hidden filter, actions; routes
- [ ] T3 Briefing: two rules, state applied before caps, `confirmed`, notice
- [ ] T4 Backend tests: both rules, transitions, snooze expiry and bounds, isolation, caps, refusals, audit atomicity
- [ ] T5 PostgreSQL test: grants, constraints, concurrent actions; migration round trip; restore script
- [ ] T6 Frontend parser, controls, panels, unit tests
- [ ] T7 Browser case in `e2e/calendars.spec.ts` (phase already enabled in `scripts/test-containers.sh`)
- [ ] T8 Route inventory and migration-head pins
- [ ] T9 `make check`; cross-check spec, plan, tasks; `convergence.md`

## Checklist

- Every rule's eligibility is the same in the briefing and in the action check.
- No viewer can read or change another viewer's state.
- A refused action writes no state.
- No title, text or other content enters the state table or the audit metadata.
