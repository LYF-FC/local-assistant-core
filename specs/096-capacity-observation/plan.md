# Spec 096 — plan and checklist

## Plan

Spec 084/095 observer shape, additive, no new dependency.

- Migration `0045_capacity_observations`: table, revoke from PUBLIC, a database-clock trigger, and `operations.capacity_status` added to the audit read events; downgrade restores the 0044 mapping (`READ_EVENTS_0038` plus `recovery_status` and `worker_status`), drops the table and the trigger function. Tests pin the restored mapping.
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
- [x] Hotspot files noted; the migration number was settled after specs 093 to 095 merged.
- [x] Clarify and analyze note for the runtime grant: no application caller exists, so the grant is a standing privilege until a writer is authorized; the owner approved it (DECISIONS.md).

The gate entry, register rows and decision record are updated in this pull request, as `AGENTS.md` requires (branch engineering wording only).
