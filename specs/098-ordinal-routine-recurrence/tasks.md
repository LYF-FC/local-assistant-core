# Spec 098 tasks

(Ticked means written and run; items marked *not run* exist but were not executed here. See convergence.md.)

- [x] T1 Contract: `ordinal`, `nth`, `weekday`, cross-validation, expansion, stored shape
- [x] T2 Backend tests: expansion, last/fourth, interval, months, exceptions, DST, window, validation, API, worker, holiday skip
- [ ] T3 (written, *not run*) PostgreSQL test: ordinal routine and holiday skip under the restricted role
- [x] T4 Browser parser and its unit tests
- [x] T5 Browser form control (type check and build; no browser run)
- [ ] T6 (written, *not run*) Browser journey in `routines.spec.ts`
- [ ] T7 Convergence written; `make check` run but not green (see convergence.md)

## Analyze (spec, plan and tasks against each other)

Selector, nth/weekday bounds, months, interval, "last", exceptions and DST map to T1/T2; stored shape to T1/T2/T4; holiday parity to T2/T3; form mirroring to T5/T6. No clarification needs a migration, route or worker change, and the plan claims none. The one gap outside this slice is the feature document, noted in the plan.
