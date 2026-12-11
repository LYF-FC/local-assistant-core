# Plan

- `backend/app/policy.py`: `evaluate`, `grant`, `revoke`, `listing`, `governed`, `authorize_send`.
- `backend/app/policy_routes.py`, registered in `main.py`.
- `ConnectorPolicy` model, migration `0049_connector_policy`, runtime grant in `runtime_role.py`.
- Wire `notification_worker.claim` and `filing_worker.claim`: the check and the approval
  consumption commit in the same transaction as the attempt claim, under the owner's row lock.
  Grant and revoke take the same lock, so a revoke committed before a claim is seen by it.
- Tests: `backend/tests/test_connector_policy.py` (SQLite, recording stub),
  `integration/test_connector_policy_postgres.py`, migration round-trip, restore drill, leakage
  route inventory.
- Correction after the integrator's review of `c7d3c04` (tests and the leakage inventory entry only;
  no application code): force each gate audit insert to fail, sweep all three routes for a missing
  session and a bad CSRF token, and cover another member's rejection.
- Correction after the integrator's review of `78f1992` (spec, test and test record only; no
  application code): list `approvals.policy_not_found` among the audit events, assert it on a failed
  revoke, and record the PostgreSQL run at that head.
- Correction after the independent A4 review of `be0eb0e`: `filing_worker.claim` requires current
  scope membership before an external lookup; filing tests for no `read` grant (then exactly one
  lookup), revoked scope and failed audit. Rename the connector migration file to
  `0049_connector_policy.py` (name only; not done, the file keeps its old name, see tasks T13). The adapter boundary stays `isinstance`: the contract says
  "instance of", and existing test doubles, including PostgreSQL ones, subclass the built-ins.
- Status records are updated in the A6 step.
