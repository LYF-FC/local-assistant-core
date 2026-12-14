# Spec 110 — tasks and analysis

## Tasks

- [x] T1 Migration 0051 (tables, FK, constraints, triggers, audit mapping), models, runtime-role grants.
- [x] T2 Writer module `asset_version_observations.py`.
- [x] T3 Observer, route and the audit event.
- [x] T4 Client parser, section component, panel row.
- [x] T5 Tests: SQLite, PostgreSQL, migration, restore script, leakage inventory, head pins, client parser.
- [ ] T6 `docs/OPERATIONS_OVERVIEW.md` and convergence.

## Analysis (spec, plan and tasks compared before code)

- Every contract line in spec.md maps to T1 to T4 and to a test in T5: identity (T1; PostgreSQL identity and association tests), bounds (T3; SQLite catalogue-size tests), closed vocabulary (T1/T2; constraint tests), read-only presentation (T3/T4; grant and parser tests), audit mapping (T1/T3; migration and summary tests).
- Constraint names in spec.md are the names the tests assert.
- The migration and grants appear in spec.md against the owner decision, and in plan.md as work items. No document claims an owner answer to the concrete wording.
- The runtime INSERT/UPDATE grant on observations has no application caller in this slice, so it is a standing privilege until a writer is authorized. A test keeps it that way.
- Runtime SELECT on targets is needed by the view only; no runtime path writes targets.
- Revision id `0051_asset_version_catalogue` is 28 characters, inside the 32-character version column.
