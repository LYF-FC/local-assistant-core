# History portability — development/test

Spec 089 adds exports for approval history and notification history and a checked matrix of the record domains. It does **not** complete CORE-03: audit history has no export, most older exports have no server-rendered Markdown, and original-document portability is not part of this slice. Synthetic data only.

## Contract

An export is one explicit, bounded, audited page of what the caller may already see. It needs an active HTTPS session, exact Origin, `X-CSRF-Token`, a granted scope and `acknowledge_copy_limits: true`. There is no implicit full-database export. The download is an unmanaged copy that Butler cannot revoke or erase.

`format` is `json` (default; versioned with `schema_version`) or `markdown` (a readable rendering of the same page). Stored values are rendered as inert code spans. Follow `next_cursor` until it is null to collect the whole history.

## Routes

- `POST /api/v1/approvals/export`: `scope`, optional `after`. Every approval state in the scope, 25 per page, with the same scope authority as `/approvals/query`. Rows carry id, scope, action type, policy version, payload hash, stored and effective status, UTC timestamps, whether you requested or approved it, and a source route. It changes no row and applies no lazy expiry: a lapsed record keeps its stored status and shows `effective_status: expired`. The payload and other people's identifiers are not released. Files: `butler-approvals-v1.json` / `.md`.
- `POST /api/v1/notifications/export`: `scope`, `delivery_id`, optional `after` (revision). The caller's own delivery history, 25 revisions per page, each with notification id, scope, UTC time, snapshot and source link (delivery and reminder ids). Find ids with `/notifications/query`. Another owner's id and a missing id return the same 404. Files: `butler-notifications-v1.json` / `.md`.

The approval scope list is that of `/approvals/query` (`household_shared`, `member_a_private`, `member_b_private`). Approvals recorded in another scope are readable by id only and are not exported.

## Audit history: blocked

The restricted runtime role may only insert into `audit_events` ([approval foundation](APPROVALS.md); migration 0037 exposes aggregate counts only). An audit export needs an owner decision that audit history should be owner-visible, then a reviewed migration (a narrow, scope-bound read function with redaction) or a new grant. Neither is in this slice.

## Matrix

[The contract test](../backend/tests/test_history_portability_matrix.py) fails when a registry domain has neither an export nor a written exclusion, when a new export route or route family appears unaccounted for, or when an exercised export stops returning versioned JSON with the record identifier.

| Domain | Export | Server Markdown |
|---|---|---|
| approvals, notifications | page / per delivery | yes |
| finance | page and per record | yes |
| memory, tasks, documents, reminders | page | no |
| calendar, email, invoices, routines | per record | no |
| work notes | per workspace, default disabled; behavior covered by its own tests | no |
| audit | none (blocked) | no |

Also without an export and outside the spec 089 registry: filing executions and synthetic durable jobs.

## Required evidence

- `make check`: matrix, schema, Markdown, source links, payload withholding, paging, denial parity and the leakage sweep on SQLite.
- Disposable PostgreSQL: [restricted-role history exports](../backend/tests/integration/test_history_portability_postgres.py) and the leakage sweep. Branch engineering only; no host or owner acceptance is claimed.
