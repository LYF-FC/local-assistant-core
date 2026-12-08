# Spec 096 — plan and checklist

## Plan

Spec 084/095 observer shape, additive, no new dependency.

- Migration `0042_capacity_observations`: table, revoke from PUBLIC, add `operations.capacity_status` to the audit read events; downgrade restores the 0041 mapping and drops the table.
- `app/capacity_observations.py`: catalogue, `record`, `sample`.
- `models.py`, `operations.py`, `operations_routes.py`, `runtime_role.py`: model, observer, route, grant.
- `operations-api.ts`, `CapacityStatusSection.tsx`, one line in `OperationsPanel.tsx`.
- Tests: SQLite, PostgreSQL, migration round trip, audit classification, restore script, leakage inventory, client parser, browser case in `calendars.spec.ts` (already enabled in `scripts/test-containers.sh`).
- `docs/OPERATIONS_OVERVIEW.md` section.

## Checklist

- [x] Synthetic data only; no connector, probe, outbound call or credential.
- [x] Bounded storage and response; closed catalogue in code and database.
- [x] Same authority path and commit-before-release audit as the other operations views.
- [x] Negative paths listed: denial, strict request, audit failure, probe/write failure, range, skew, least privilege.
- [x] Hotspot files and migration-number collision noted.

`PROJECT_MASTER.md` and the feature records are not edited: the approved scope reserves them, although `AGENTS.md` normally asks for a gate-entry update with delivered behaviour.
