# Spec 098 tasks

(Ticked means written and run at the level named; see convergence.md for the run records and what was not run.)

- [x] T1 Contract: `ordinal`, `nth`, `weekday`, cross-validation, expansion, stored shape
- [x] T2 Backend tests: expansion, last/fourth, interval, months, exceptions, DST, window, validation, API, worker, holiday skip
- [x] T3 (PostgreSQL; written for the disposable suite and run on a fresh database of its own; the run on the exact head is recorded in the pull request) PostgreSQL test: ordinal routine and holiday skip under the restricted role
- [x] T4 Browser parser and its unit tests
- [x] T5 Browser form control (type check and build; no browser run)
- [ ] T6 (browser; run by hosted CI, not locally) Browser journey in `routines.spec.ts`
- [x] T7 Convergence written; scope of the checks stated in convergence.md

## Analyze (spec, plan and tasks against each other)

Selector, nth/weekday bounds, months, interval, "last", exceptions and DST map to T1/T2; stored shape to T1/T2/T4; holiday parity to T2/T3; form mirroring to T5/T6. No clarification needs a migration, route or worker change, and the plan claims none. The feature document, gate entry, register row and generated views are updated in the same pull request.
