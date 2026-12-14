# Spec 109 — tasks and analysis

## Tasks

- [x] T1 Migration 0050 (tables, constraints, clock triggers, audit mapping), models, runtime-role grant.
- [x] T2 Writer modules `certificate_observations.py` and `model_observations.py`.
- [x] T3 Observers, routes and the two audit events.
- [x] T4 Client parsers, section component, panel row.
- [x] T5 Tests written: SQLite, PostgreSQL, migration, restore script, leakage inventory, head pins, client parser (see convergence for which ran).
- [x] T6 `docs/OPERATIONS_OVERVIEW.md` and convergence.

## Analysis (spec, plan and tasks compared before code)

- Every contract line in spec.md maps to T1 to T4, and each is covered by a test in T5.
- Constraint names in the spec match those the tests assert.
- The migration and grant appear in spec.md against the owner decision on record (open wording and technical acceptance kept separate), and in plan.md as work items. No document claims an owner answer to the concrete names, keys, bounds or endpoints.
- Differences from the earlier validation plan draft (`validation_plan.md` in this folder, now marked superseded): that draft used guessed table and column names (`label`, `issuer`, `checked_at`, `model_availability`, `ck_model_availability_category`), event names and a `READ_EVENTS` list in `operations.py` that does not exist. This slice follows the capacity pattern instead, so those names are not used and the draft's commands do not match the built schema.
- The runtime INSERT/UPDATE grant has no application caller in this slice, so it is a standing privilege until a writer is authorized. A test keeps it that way.
- The revision id is `0050_cert_model_observations`, not a longer name, because the version column holds 32 characters.
