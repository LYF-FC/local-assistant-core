# Spec 084 — recovery observation (backup age and last restore)

Synthetic-only Gate 10 subset. Approval: [DECISIONS.md](../../DECISIONS.md), "Recovery observation — spec 084". Branch engineering until merged.

## Contract

- Migration 0041 adds append-only `public.recovery_observations`: `id`, `kind` (`backup_recorded`, `restore_recorded`), `outcome` (`succeeded`, `failed`, `quarantined`), `recorded_at` (set by the database; a supplied value is refused). One row per kind and time. No payload, path, key material or free text. The runtime role has SELECT only; no application write path exists.
- Protected POST `/api/v1/operations/recovery-status`, strict `{scope:"technical_admin"}`, same session/CSRF/Origin/grant path as the overview, 2 s lock and 5 s statement timeouts.
- `backup_age`: `none_observed`, `fresh` (newest successful backup at most 48 h old) or `stale`. Only outcome `succeeded` counts.
- `last_restore`: `state` (`none_observed`, `recorded`), `outcome`, `age` (`within_48h`, `within_30d`, `older`); the latest restore row of any outcome. Outcome and age are null when nothing is recorded.
- Rows dated more than 5 s after the check time are ignored.
- Not observed: worker heartbeat, NAS headroom, certificate validity, remote hardware, independent alerting. (Amended by [spec 095](../095-worker-heartbeat/spec.md): worker heartbeat has its own view and left this list.)
- One metadata-free `operations.recovery_status` event is committed before release, classified `operations_read`; failure withholds the response.

## Limits

The 48 h and 30 day bounds are engineering bounds, not policy. A record does not prove a backup exists or can be restored. No scheduling, retention, deletion, reconciliation, restore, key custody, gate promotion or register status change.

## Evidence

`backend/tests/test_operations_recovery_status.py`, `backend/tests/integration/test_recovery_status_postgres.py`, `backend/tests/integration/test_migrations.py`, `frontend/src/operations-recovery-api.test.ts`.
