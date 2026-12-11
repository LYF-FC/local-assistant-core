# Spec 102 — Deny-by-default connector permission policy (gap-list A14, CORE-04)

Source: the slice brief (proposed by the slice planner, released by standing delegation; not an owner
decision), the owner's 9 December 2026 queue entry for gap-list item A14 in `DECISIONS.md`, and the
owner's decision of 11 December 2026 on PR #138 (recorded in `DECISIONS.md`; it governs contract items
3 and 6 below and the migration and grant section).
Synthetic data and synthetic connectors only. Backend only.

## Contract

1. A permission is keyed by person, connector name and action class (`read`, `propose`, `write`,
   `external_send`). No active row means deny. The table starts empty.
2. One function, `app.policy.evaluate`, answers every permission question and records one audit
   event per answer.
3. A person grants and revokes their own `read`, `propose` and `write` permissions, through
   `POST /api/v1/policy/grant`, `/revoke` and `/query` (session and CSRF required). Revoking keeps
   the row and marks it revoked. `external_send` is different: only an administrator grants it, for a
   designated person named in the request (`person_id`, active, existing). An administrator is the
   signed-in, active person who is a member of the `technical_admin` scope at the time of the
   request (the only administrator authority in the web identity model); nothing in the request
   can claim it. An ordinary user cannot grant `external_send`, including to themselves; an
   administrator may designate themselves. A person may revoke their own `external_send`
   permission, and an administrator may revoke it for a designated person. Naming another person for
   any other action class is refused. A refusal is a 403 audited as `approvals.policy_admin_denied`;
   an unknown or inactive designated person is a 404 audited as `approvals.policy_not_found`.
   A grant row carries the administrator in its audit event (`initiator_id`) and the designated
   person in its metadata.
4. A connector is "external" unless it is an instance of one of the built-in synthetic adapters:
   the in-memory notification channel, the synthetic filing destinations (memory and durable
   ledger) or the synthetic local pilot folder. An adapter without a valid connector name is denied.
   An external adapter cannot use the local-folder filing kind.
5. A send to an external connector needs the `external_send` permission **and** a single-use
   approval bound to that connector and to the exact effect (record id plus recipient, or record
   id plus path, hash and size). A lookup on an external connector needs the `read` permission,
   and the person must still be active and in the record's scope: a filing lookup is denied
   otherwise (the row stays `unknown`), a notification delivery is cancelled as before. A refusal
   for lost scope is not a permission question and records no policy event. A filing lookup for an
   inactive person who still has the scope membership is refused by `evaluate` and records
   `approvals.policy_deny`.
6. When permission is present but no approval exists, the worker records a pending approval
   (`connector.external_send`, one hour) in the existing approval store and does not send. Only the
   actual sender (the person who requested it) can approve or reject it through the existing
   approval API. Any other member of the scope, an administrator included, is refused (403,
   `approval.owner_denied`): they cannot authorize, veto, consume, cancel or hold it, and the
   request stays pending for the sender. The sender's rejection or cancellation blocks that effect:
   a rejected or cancelled request is not offered again for the same effect. The gate also refuses an
   `approved` record whose approver is not the sender. A consumed approval never authorizes a second
   call, so every retry needs a new one.
7. A denied delivery or filing is left unchanged and is not attempted; the pass counts it as
   `denied`.
8. Built-in synthetic adapters behave as before. No filing request or invoice approval path can
   name an external destination (the database allows only `synthetic` and `local_folder`), so no
   check is added there.
9. An audit insert that fails rolls back its whole transaction: a grant or revoke changes no row, a
   query releases nothing (both answer 503), and a worker claim sends and consumes nothing and
   counts an error.

## Owner decision of 11 December 2026 (PR #138) and what is still open

The owner approved, for synthetic use only, migration `0049_connector_policy` and the limited role
grant (`butler_runtime` gets SELECT, INSERT and UPDATE on `connector_policies`; no DELETE, no
TRUNCATE). The table starts empty; the downgrade drops it and so removes its policy rows. This
revision does not change the migration's revision ID (`0049_connector_policy`), parent
(`0048_needs_calendar_rule`), schema or grants; only the file name changed, from
`0048_connector_policy.py` to `0049_connector_policy.py`, to match the revision.

The owner also decided that only an administrator may grant external-send permission, that each send
needs one-time approval by its actual sender for the exact effect, and that other household members
may neither authorize nor veto it. No real connector, production deployment or release acceptance
is approved, and the revised exact head must be re-reviewed before merge.

Still open (no owner answer):

- **Audit event names**: `approvals.policy_grant`, `approvals.policy_revoke`,
  `approvals.policy_query`, `approvals.policy_allow`, `approvals.policy_deny`,
  `approvals.policy_not_found` (a revoke of a permission the person does not actively hold, or a
  change naming a person who does not exist or is inactive; answers 404 and records a `denied`
  result), and the new `approvals.policy_admin_denied` (a refused administrator-only change).
  Gate-created and gate-consumed approvals reuse `approval.created` and `approval.consumed` with a
  system initiator.
- Every clarification below.

## Clarifications (working choices; every one is open until the owner answers)

| Question | Choice built | Open |
|---|---|---|
| Seed rows by migration? | No; empty, grants by API only | yes |
| Who may grant for whom? | `read`/`propose`/`write`: the person for themself. `external_send`: only an administrator (member of `technical_admin`), for a designated active person; owner decision 11 Dec 2026 | partly: the decision fixes the rule; the administrator definition (a `technical_admin` member) and "an administrator may designate themselves" are working choices |
| May an administrator revoke someone's `external_send`? | Yes, and the person may revoke their own | yes |
| Is the permission also per scope? | No; person × connector × action class. Scope membership is still checked by the workers | yes |
| Are the built-in synthetic adapters external? | No | yes |
| May another household member satisfy a send approval? | No; owner decision 11 Dec 2026 | no |
| May another member's rejection block a person's send? | No; only the sender decides (owner decision 11 Dec 2026). This reverses the earlier working choice | no |
| May an administrator who is not the sender decide a send? | No | yes |
| Is the grant itself approved by the sender? | No; the sender's per-send approval is the gate, the administrator's grant is the standing permission | yes |
| Does an external lookup need an approval as well as `read`? | No | yes |
| How long is a pending send approval valid? | One hour (the existing maximum) | yes |
| One approval per attempt, or per record? | Per attempt | yes |
| What happens to an unknown external filing after the person loses the scope? | Left `unknown` with no lookup and no new audit event; it is looked up again if the scope returns | yes |
| Should a subclass of a built-in synthetic adapter be external? | No; contract 4 says "instance of" | yes |

## Out of scope

Real connectors, accounts or sends; new UI (the approvals screen offers decisions for
`validation.noop` only, and no administrator screen for grants exists: the API only); portability export (A9); calendar, model and Work adapters; `propose` and
`write` call sites (none exist for external connectors).
