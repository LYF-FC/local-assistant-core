# Spec 089 plan and tasks

Recorded at review.

## Plan

Backend only: `history_export.py`, `approvals.py`, `approval_routes.py`, `notifications.py`, `notification_routes.py`, tests, the leakage inventory and support, and documentation. No migration, grant, permission or frontend change. Butler sends no data anywhere; a download is an unmanaged copy the caller takes. Rollback: revert; no data changes.

## Tasks

- [x] Approval history export (`backend/tests/test_history_portability_matrix.py`)
- [x] Notification history export (`backend/tests/test_history_portability_matrix.py`)
- [x] Portability matrix over the fixed domain registry (`backend/tests/test_history_portability_matrix.py`)
- [x] Leakage classification of the new routes (`backend/tests/mvp_leakage_inventory.py`, `mvp_leakage_support.py`)
- [x] Restricted-role PostgreSQL test (`backend/tests/integration/test_history_portability_postgres.py`)
- [x] Documentation and status records
- [x] Review fixes: no identifiers of other members, notification paging and audit, audit failure releases nothing, current-record-only gaps recorded
