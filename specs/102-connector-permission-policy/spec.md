# Spec 102 — Deny-by-default connector permission policy (gap-list A14, CORE-04)

Source: the slice brief (proposed by the slice planner, released by standing delegation; not an owner
decision) and the owner's 9 December 2026 queue entry for gap-list item A14 in `DECISIONS.md`.
Synthetic data and synthetic connectors only. Backend only.

## Contract

1. A permission is keyed by person, connector name and action class (`read`, `propose`, `write`,
   `external_send`). No active row means deny. The table starts empty.
2. One function, `app.policy.evaluate`, answers every permission question and records one audit
   event per answer.
3. A person grants and revokes only their own permissions, through `POST /api/v1/policy/grant`,
   `/revoke` and `/query` (session and CSRF required). Revoking keeps the row and marks it revoked.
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
   person themself can satisfy it, but another member of the scope can still decide it through the
   existing approval API: their rejection blocks that effect, and their approval authorizes nothing
   and holds the request until it expires. A rejected or cancelled request is not offered again for the
   same effect. A consumed approval never authorizes a second call, so every retry needs a new one.
7. A denied delivery or filing is left unchanged and is not attempted; the pass counts it as
   `denied`.
8. Built-in synthetic adapters behave as before. No filing request or invoice approval path can
   name an external destination (the database allows only `synthetic` and `local_folder`), so no
   check is added there.
9. An audit insert that fails rolls back its whole transaction: a grant or revoke changes no row, a
   query releases nothing (both answer 503), and a worker claim sends and consumes nothing and
   counts an error.

## Owner decisions awaited (not approved)

- **Migration** `0049_connector_policy` (after `0048_needs_calendar_rule`, spec 100): table
  `connector_policies`. Renumbered from `0048` when verified `main` was merged into this branch.
- **Runtime grant**: `butler_runtime` gets SELECT, INSERT, UPDATE on `connector_policies`; no
  DELETE, no TRUNCATE.
- **Audit event names**: `approvals.policy_grant`, `approvals.policy_revoke`,
  `approvals.policy_query`, `approvals.policy_allow`, `approvals.policy_deny`,
  `approvals.policy_not_found` (a revoke of a permission the person does not actively hold; answers
  404 and records a `denied` result). Gate-created and gate-consumed approvals reuse
  `approval.created` and `approval.consumed` with a system initiator.

## Clarifications (working choices; every one is open until the owner answers)

| Question | Choice built | Open |
|---|---|---|
| Seed rows by migration? | No; empty, grants by API only | yes |
| Who may grant for whom? | Only the person for themself | yes |
| Is the permission also per scope? | No; person × connector × action class. Scope membership is still checked by the workers | yes |
| Are the built-in synthetic adapters external? | No | yes |
| May another household member satisfy a send approval? | No | yes |
| May another member's rejection block a person's send? | Yes (it fails closed) | yes |
| Does an external lookup need an approval as well as `read`? | No | yes |
| How long is a pending send approval valid? | One hour (the existing maximum) | yes |
| One approval per attempt, or per record? | Per attempt | yes |
| What happens to an unknown external filing after the person loses the scope? | Left `unknown` with no lookup and no new audit event; it is looked up again if the scope returns | yes |
| Should a subclass of a built-in synthetic adapter be external? | No; contract 4 says "instance of" | yes |

## Out of scope

Real connectors, accounts or sends; new UI (the approvals screen offers decisions for
`validation.noop` only); portability export (A9); calendar, model and Work adapters; `propose` and
`write` call sites (none exist for external connectors).
