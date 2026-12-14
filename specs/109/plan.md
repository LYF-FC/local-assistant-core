# Spec 109 — plan and checklist

## Plan

Spec 095/096 observer shape, additive, no new dependency.

- Migration `0050_certificate_model_observations`: two tables, revoke from PUBLIC, one database-clock trigger and trigger function per table, and `operations.certificate_status` and `operations.model_status` added to the audit read events. Downgrade restores the 0045 mapping (`READ_EVENTS_0038` plus recovery, worker and capacity status), then drops both tables and both trigger functions.
- `app/certificate_observations.py` and `app/model_observations.py`: catalogue and `record` (writer boundary only; nothing calls it).
- `models.py`, `operations.py`, `operations_routes.py`, `runtime_role.py`: two models, two observers, two routes, the grant.
- Frontend: `operations-api.ts` parsers and readers, `CertificateModelSection.tsx`, one line in `OperationsPanel.tsx`.
- Tests: SQLite behavior, offline migration SQL, PostgreSQL (restricted role, constraints, clock, audit), migration round trip, audit classification, head pins, restore script, leakage inventory, client parser.
- `docs/OPERATIONS_OVERVIEW.md` section.
- Files that pin the migration head move from 0049 to 0050: `test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh`.
- The status records are updated in the A6 step.
- Documentation correction after integration review: this plan, spec.md, convergence.md, validation_plan.md, the Gate 10 entry in the master and the operations overview now separate the owner decision (DECISIONS.md, commit `188a927`) from the open wording of this slice's concrete design and from technical acceptance. No product, schema or test change.

## Checklist

- [x] Synthetic data only; no connector, probe, outbound call or credential.
- [x] Bounded storage and response; closed catalogues in code and database.
- [x] Same authority path and commit-before-release audit as the other operations views.
- [x] Negative paths: denial, strict request, audit failure, write failure, invalid key or value, skew, least privilege, backdating.
- [x] Tests that create undeletable rows run in the fresh-database `ws` fixture, never in the shared migrated database.
- [x] Migration and grants are described in spec.md against the owner decision on record; the concrete names, keys, bounds and endpoints stay listed there as open wording, and technical acceptance (integration evidence, independent review) is stated separately.
