# Convergence

Spec, plan and tasks were checked against the code and against each other. Contract items 1-9 are
implemented. This revision follows the owner decision of 11 December 2026 on PR #138 (recorded in
`DECISIONS.md`): migration `0049_connector_policy` and the limited runtime grant are approved for
synthetic use and unchanged; only an administrator grants `external_send`; only the actual sender
approves or rejects a send. The audit event names (including the new
`approvals.policy_admin_denied`) and the clarifications in `spec.md` are still open.

## What this revision implemented

- Migration file renamed `0048_connector_policy.py` -> `0049_connector_policy.py` with `git mv`;
  revision ID, parent, schema and grants untouched.
- `external_send` can be granted only by an active, signed-in member of `technical_admin` (checked
  per request, not remembered in the session), for a designated existing active person
  (`person_id`). An ordinary user is refused, for themselves too (403,
  `approvals.policy_admin_denied`). An administrator may designate themselves. The person may
  revoke their own permission; an administrator may revoke a designated person's. Other action
  classes stay own-person only; naming someone else for them is refused.
- No administrator path other than `technical_admin` membership exists in the web identity model,
  and none was invented; there is no administrator screen, only the API.
- `connector.external_send` approvals: approve, reject, cancel and consume are sender-only in
  `approvals.operate`. Another member in the scope, an administrator and an unrelated person (who
  cannot see the record at all) cannot authorize, veto, consume, cancel or hold it. This reverses
  the earlier working choice that another member's rejection blocks the send.
- Behaviour kept: one-time exact-effect approval, `read` for lookups, deny-by-default, audit insert
  failure rolls back the claim.

## Tested

SQLite, in process (`backend/tests/test_connector_policy.py`, 52 tests, recording stubs):

- administrator versus ordinary user (self, other, unknown, inactive person); revoke by a non-admin
  for someone else; other action classes for another person; administrator authority removed while
  a session is open; audit failure on the grant and on the refusal event;
- non-sender in the scope: approve and reject refused, request stays `pending` with no approver,
  the sender then approves the same request and the stub is called once; consume and cancel
  refused; an unrelated person outside the scope gets 404; an administrator sharing the scope is
  refused; an `approved` row whose approver is not the sender authorizes nothing;
- the earlier cases moved to the administrator grant: exact effect and connector, replay (each
  retry needs a new approval), expiry, rejection, revocation after approval, forged and
  API-consumed approvals, audit-failure rollback of the notification and filing claims and of a
  lookup.

Two mutations were run and caught: removing the sender-only rule (3 failures) and removing the
administrator check (4 failures). `test_connector_policy.py`, `test_mvp_leakage_inventory.py`,
`test_approvals.py`, `test_notifications.py`, `test_filing.py` and `test_calendar_schema.py`:
160 passed (`--allow-unix-socket`). The leakage inventory credits the two new route tests.

## Not run

- PostgreSQL: `tests/integration/test_connector_policy_postgres.py` was changed (the gate test now
  grants through an administrator) and `test_migrations.py` is unaffected by the rename, but
  **neither was run here**. The audit-failure cases have never run on PostgreSQL. The PostgreSQL
  gate test creates a user and audit rows in the shared migrated database through the `scenario`
  fixture, as before.
- Restore drill, browser tests (none added) and hosted CI: not run.

## `make check`

At the implementation commit `1f7b3e8`, the focused test set passed 160 tests. The full Mac `make check` stopped in the backend with 51 failures and 652 errors. Those counts match earlier runs; there was no clean full backend run on that host. At earlier heads the `backend`
target failed on this Mac in the recovery-set, recovery-staging and calendar-fetch tests
(`os.O_PATH` is Linux-only); this revision does not touch those modules.

## Remains and limits

- No real connector exists; the gate is exercised only by test stubs.
- Subclasses of the built-in synthetic adapters count as built-in.
- The administrator's grant is a standing permission without a time limit; the database stores no
  granting administrator (the schema is unchanged), only the audit event does.
- A denied row stays due. Each pass re-audits it, and enough denied rows (100) would crowd others
  out of a bounded pass. Needs a parked state before a real connector.
- A revoke that commits after a claim does not stop that claim's call.
- A request rejected or cancelled by the sender leaves its delivery or filing pending until its
  source closes; deliveries have no owner cancel.
- The approvals screen lists a send approval but offers decisions for `validation.noop` only; the
  sender decides through the API until a UI slice exists. No administrator screen.
- Policy rows have no export.
- An unknown external filing whose owner lost the scope stays due and records no event.
- An expired send request neither authorizes nor blocks, so a due row with permission gets a new
  pending approval each time one expires; approval and audit rows grow without limit.
- The inactive-person denial, the approval policy-version and payload-hash checks and `cancelled`
  blocking a new request have no test (found by an earlier review's mutations).
- The revised exact head must be re-reviewed before merge (owner decision).
- The master Gate 1 entry, CORE-04 register row and generated dashboard now record branch engineering.
