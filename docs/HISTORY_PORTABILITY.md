# History portability — development/test

Spec 089 adds exports for approval history and notification history and a checked matrix of the record domains. It does **not** complete CORE-03: audit history has no export, most older exports have no server-rendered Markdown, and original-document portability is not part of this slice. Synthetic data only.

## Contract

An export is one explicit, bounded, audited page of what the caller may already see. It needs an active HTTPS session, exact Origin, `X-CSRF-Token`, a granted scope and `acknowledge_copy_limits: true`. There is no implicit full-database export. The download is an unmanaged copy that Butler cannot revoke or erase.

`format` is `json` (default; versioned with `schema_version`) or `markdown` (a readable rendering of the same page). Stored values are rendered as inert code spans. Follow `next_cursor` until it is null to collect the remaining pages of this request; paging is not a snapshot.

## Routes

- `POST /api/v1/approvals/export`: `scope`, optional `after`. Every approval state in the scope, 25 per page, with the same scope authority as `/approvals/query`. Rows carry id, scope, action type, policy version, payload hash, stored and effective status, UTC timestamps, whether you requested or approved it, and a source route. It changes no row and applies no lazy expiry: a lapsed record keeps its stored status and shows `effective_status: expired`. The payload and other people's identifiers are not released. Files: `butler-approvals-v1.json` / `.md`.
- `POST /api/v1/notifications/export`: `scope`, `delivery_id`, optional `after` (revision). The caller's own delivery history, 25 revisions per page, each with notification id, scope, UTC time, snapshot and source link (delivery and reminder ids). Find ids with `/notifications/query`. Another owner's id and a missing id return the same 404. Files: `butler-notifications-v1.json` / `.md`.

The approval scope list is that of `/approvals/query` (`household_shared`, `member_a_private`, `member_b_private`). Approvals recorded in another scope are readable by id only and are not exported.

The approval export releases `payload_hash` and `policy_version`, which a decision must echo, without the payload; the list route withholds them. This adds no authority, because the same member can already read a request by id.

## Document original with checksum (Spec 103)

The selected document record offers **Export original with checksum**, after a copy-limits acknowledgement shared with the panel’s other copy-limits checkboxes. It reads the current revision through `POST /api/v1/documents/{id}/original` (same session, CSRF, scope, ownership, `expected_revision` and `documents.original_exported` audit as a download) and, in the browser, saves `<id>-v<revision>-original-with-checksum.zip` holding the unchanged stored bytes (`<id>-v<revision>.txt` or `.pdf`) and `SHA256SUMS`. After unzipping, run `shasum -a 256 -c SHA256SUMS` (Linux: `sha256sum -c SHA256SUMS`). The package holds no title, uploaded filename, source reference or text. A refused read or a checksum mismatch saves nothing. The ZIP is an unmanaged copy; the checksum detects change but does not prove who produced the file. Older versions have no package.

## Document history export (Spec 104)

The selected document record, for its creator, offers **Export document history**, after the same copy-limits acknowledgement. The browser reads every page of `POST /api/v1/documents/{id}/history` (25 revisions per page, at most 50 revisions; same session, CSRF, scope, creator-only ownership, and a `documents.history_read` audit committed before each page is released) and saves `<id>-history.zip` with two entries:

- `<id>-history.json`: `schema_version` 1, `kind: butler-document-history`, `current_revision`, `revision_count`, `complete: true`, `managed_copy: false` and every revision oldest first with its operation, UTC time, the snapshot (title, uploaded filename, source reference, reviewed flag, original SHA-256 and size, text origin, line count, PDF extraction summary and derived-text checksum, text) and an `original` reference (`sha256`, `download_filename`, `included: false`).
- `<id>-history.md`: the same revisions as Markdown, stored values as inert code spans and text in a fence its own lines cannot close.

No file is saved unless every page was read, every page reports the revision of the open record, the revisions are exactly 1 to current, no snapshot is missing and the last one carries the record's checksum. A refused read (wrong user or scope, revoked session, missing or forgotten record, failed audit, service error) discards what earlier pages returned; a forgotten document has no readable snapshot and exports nothing. Paging is not a snapshot: a change between pages refuses the export and it must be repeated. The package holds no original files (an earlier version's original is downloaded one at a time from the history view, only while it is still retained; the 11 December A1 scope decision leaves originals out), no actor or owner identifier and no export time. Shared-scope readers cannot read history, so they cannot export it. The ZIP is an unmanaged copy that Butler cannot revoke or erase. There is no separate export audit event; this and the other choices are listed as open questions in [Spec 104](../specs/104-document-history-export/spec.md).

## Audit history: blocked

The restricted runtime role may only insert into `audit_events` ([approval foundation](APPROVALS.md); migration 0037 exposes aggregate counts only). An audit export needs an owner decision that audit history should be owner-visible, then a reviewed migration (a narrow, scope-bound read function with redaction) or a new grant. Neither is in this slice.

## Matrix

[The contract test](../backend/tests/test_history_portability_matrix.py) fails when a registry domain has neither an export nor a written exclusion, when a new export route or route family appears unaccounted for, or when an exercised export stops returning versioned JSON with the record identifier.

| Domain | Export | What is exported | Server Markdown |
|---|---|---|---|
| approvals | page, three scopes | every state, without payload or other people's identifiers | yes |
| notifications | per delivery | delivery events | yes |
| finance | page and per record | records, per record with revisions | yes |
| memory, tasks, documents, reminders | page | current records only | no |
| calendar, email, invoices, routines | per record | the record's own export | no |
| work notes | per workspace, default disabled; covered by its own tests | notes | no |
| audit | none (blocked) | nothing | no |

Open gaps: the history of memory, tasks and reminders is readable through their `/history` routes but has no export; the documents page export has no text or original (a single document's history has the export above, without originals). Filing executions, synthetic durable jobs and stored recovery observations have no export.

## Required evidence

- `make check`: matrix, schema, Markdown, source links, payload withholding, paging, denial parity and the leakage sweep on SQLite.
- Disposable PostgreSQL: [restricted-role history exports](../backend/tests/integration/test_history_portability_postgres.py) and the leakage sweep. Branch engineering only; no host or owner acceptance is claimed.
