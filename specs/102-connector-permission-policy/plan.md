# Plan

- `backend/app/policy.py`: `evaluate`, `grant`, `revoke`, `listing`, `governed`, `authorize_send`.
- `backend/app/policy_routes.py`, registered in `main.py`.
- `ConnectorPolicy` model, migration `0048_connector_policy`, runtime grant in `runtime_role.py`.
- Wire `notification_worker.claim` and `filing_worker.claim`: the check and the approval
  consumption commit in the same transaction as the attempt claim, under the owner's row lock.
  Grant and revoke take the same lock, so a revoke committed before a claim is seen by it.
- Tests: `backend/tests/test_connector_policy.py` (SQLite, recording stub),
  `integration/test_connector_policy_postgres.py`, migration round-trip, restore drill, leakage
  route inventory.
- The CORE-04 register row and the `PROJECT_MASTER.md` entry are updated in the A6 step.
