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
  `0049_connector_policy.py` (name only; done in the revision below). The adapter boundary stays `isinstance`: the contract says
  "instance of", and existing test doubles, including PostgreSQL ones, subclass the built-ins.
- Revision after the owner decision of 11 December 2026 (administrator grants, sender-only approval):
  - `git mv` the migration file to `0049_connector_policy.py`; revision ID, parent, schema and grants
    unchanged.
  - `policy.owner_actor` reports whether the session holds current `technical_admin` membership and
    locks the signed-in and designated person rows in id order. `Change` gains optional `person_id`.
    `designated` applies the rules of contract 3; `grant` and `revoke` act on the designated person.
  - `approvals.operate`: for `connector.external_send` (`approvals.SEND_ACTION`) `approve` and
    `reject` join `cancel` and `consume` as sender-only. `authorize_send` already required
    `approved_by == sender`; unchanged.
  - Tests (SQLite): administrator vs ordinary user, self and other designation, other action
    classes, unknown/inactive person, current (not remembered) authority, audit failure on grant and
    on the refusal; a non-sender in scope, an unrelated person outside the scope and an administrator
    each cannot approve, reject, consume or cancel; the sender still approves afterwards, the
    effect is sent once; exact effect, replay and audit rollback tests kept. The PostgreSQL gate
    test grants through an administrator (written, not run here).
  - Spec, plan, tasks and convergence are rewritten; `DECISIONS.md` records the owner decision.
    A6 reconciles the master, register and generated dashboard without changing acceptance.
- The Gate 1 entry and CORE-04 row carry the scoped branch status.
