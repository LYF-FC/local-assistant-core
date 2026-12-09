# Spec 096 — tasks and analysis

## Tasks

- [x] T1 Migration (with clock trigger), model, runtime-role grant, audit classification.
- [x] T2 `app/capacity_observations.py` recorder and probe interface.
- [x] T3 Observer and route.
- [x] T4 Client parser, `CapacityStatusSection`, panel row.
- [x] T5 SQLite, PostgreSQL, migration, restore, leakage, head, frontend and browser tests written (see convergence for which ran).
- [x] T6 `docs/OPERATIONS_OVERVIEW.md` and convergence.

## Analysis (spec, plan and tasks compared before code)

- Every contract line maps to T1–T4 and is tested by T5.
- Differences from the approved scope text: `POST` instead of `GET` (clarification 2) and revision 0045 on 0044 instead of the example number (clarification 5), and a database-clock trigger so the runtime role cannot set the time.
- The runtime INSERT/UPDATE grant has no application caller in this slice; it is required by the approved scope and was approved by the owner on 9 December 2026 (DECISIONS.md).
