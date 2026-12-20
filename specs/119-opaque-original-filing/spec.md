# Spec 119: file the unchanged original of a copy-restricted PDF in the family alpha

Follow-up to specs 112 (binary PDF upload), 114 (family-alpha consent) and 117 (family install). Synthetic data only. No provider, model, connector, deployment or production access. This document claims no gate acceptance and no status change; the master, register and generated views are updated in the A6 step.

**State of this spec: blocked on an owner decision about a database migration (see "Database change"). Nothing is implemented. The route, UI and tests described below are the design the migration decision would release.**

## Source of this contract

The slice brief is task `t_a0ea72f8` (base and expected head `13d61ad6e8c16aa70f6878c9812a1470613628a0`, branch `codex/muse-spec119-opaque-original-filing`). It comes from the A1 scope decision for the family alpha and was released by standing delegation. It is called "the slice brief" here and is not an owner approval of anything beyond the owner direction it quotes: make the owner's real, copy-restricted invoice usable. The A2 discovery attachment of task `t_33c4b5b5` (design decisions D1-D5 with recommended answers) was read; the slice brief adopts those recommendations as bounded engineering decisions. Everything cited below was re-derived from this tree.

## Problem

A PDF that opens without a password but forbids copying is reported by the PDF worker (`pdf-worker/worker.py`) as `encrypted`: no text is extracted, which is honest and stays. The original bytes are stored exactly (Spec 112). But every filing route needs an approved invoice plan, and an invoice plan needs a reviewed source:

1. `invoice_review.eligible()` (`backend/app/invoice_review.py:60`) requires extraction status `ready` (or no extraction);
2. `filing.current_plan()` (`backend/app/filing.py:402`) requires a `reviewed` invoice review, an approved plan and `eligible(source)`;
3. the database refuses a filing row without such a plan (see "Database change").

So such a PDF can never be filed, although filing exact bytes needs none of its text.

## Behaviour (design)

### One explicit action, separate from invoice review

A new owner-only action **"File original"** appears in the document view only for a document whose extraction status is `encrypted` and only when the server advertises the family-alpha folder (`local_folder_alpha`, Spec 114). It never appears for a `ready` document (that keeps the invoice journey), nor for `no_text`, `invalid`, `resource_limit` or `unavailable` (decision D4: encrypted only; the other statuses have their own journeys). It never runs automatically. No text extraction, OCR, drafting, excerpt, citation, conversion, permission change or decryption happens on this route; the original bytes are copied exactly as uploaded, so every restriction inside the PDF is preserved.

### New route and body

`POST /api/v1/filing/request-original` (the existing `/request` is unchanged and still refuses unknown fields, so a body for one purpose never validates as the other). Body, `extra="forbid"`: `scope`, `document_id`, `expected_document_revision`, `acknowledge_local_folder: true`, `acknowledge_unchanged_original: true`, and `consent` with `acknowledge_exact_original: true`, `source_sha256`, `source_byte_size` (1 to 8 MiB), `relative_path`, `folder_root_id`. No metadata fields exist (manual metadata editing is out of scope).

### Destination and path

The same marked family root as Spec 114/117 (decision D3). The path is derived by the server, never typed: `invoices/originals/<document id>.pdf` (three components, accepted by `folder_destination.parts_of`; the document id is the existing canonical lower-case UUID). The owner chooses nothing, so no folder or file name carries document content.

### The distinct sealed purpose (decision D2)

The existing one-time consent envelope is reused: the request row stores `folder_consent`, a SHA-256 over one canonical record. The opaque record starts with a different version string (`family-alpha-opaque-v1`) and the purpose `opaque-original`, followed by the same bound values as Spec 114: owner, scope, document, exact source revision, request revision, SHA-256 and size of the original, destination key (scope plus canonical path) and root id. An invoice digest and an opaque digest can never be equal, so a row made for one purpose is never authorised as the other, at the request (replay), at the claim and at the publication. The activation epoch is bound as for every folder request (`folder_epoch`, sealed).

### Server checks (each a denial audited with a fixed event name; no value echoed)

In order: owner/scope authority and session; source visibility (404) and ownership (403); `expected_document_revision` (409 `filing.source_changed`); folder environment, mode `family_alpha` and root configured (422 `filing.folder_environment_closed`, `filing.folder_mode_invalid`, `filing.alpha_not_enabled`, `filing.folder_not_configured`); eligibility: active source, extraction status `encrypted`, not reviewed, SHA-256 present, size 1 to 8 MiB (409 `filing.original_not_eligible`); consent equals the current record (409 `filing.consent_mismatch`); an existing request of another purpose on the document (409 `filing.purpose_mismatch`); an existing request of this purpose for this source revision that is pending, unknown or filed is returned as a replay (200, `replayed: true`), so a retry after a timeout never starts a second one and an `unknown` outcome is reconciled by the worker before anything else can happen; activation present (422 `filing.folder_not_activated`); destination taken (409 `filing.destination_taken`); at most three requests per document revision (409 `filing.request_limit`).

### A stale or revoked request stays refused; a fresh one is possible

A request ended `cancelled` (authority expired, source changed, mode switched) or `failed` is never revived: rollback, restore, revocation or re-activation do not change it (the Spec 081 epoch rule, unchanged). While current authority permits, the owner may make a **fresh** request: it gets the next request revision (`max(existing)+1` for the document), a new consent digest and the current epoch. A request that is pending, unknown or filed blocks a fresh one (replay instead).

### Worker

The filing worker's claim and publication re-check, under the same locks, that the row's digest equals the recomputed opaque record; the source is still the exact revision, active, `encrypted`, same owner and scope; its bytes have the recorded size and SHA-256 (read from the exact revision); the mode is `family_alpha`; the root and the activation epoch are current (`authority_expired` otherwise); and the destination key equals the derived path. Then the existing intent-before-effect, no-overwrite `FolderDestination.publish`, evidence file, receipt, audit, replay and reconcile-before-retry code runs unchanged. The review and plan lock of the invoice path is skipped for an opaque row; an opaque row is never treated as an invoice row or the reverse.

### Frontend

A small panel "File original" in the document view for an `encrypted` document the caller owns. It shows destination root and path, file name, source revision, size and SHA-256, has its own two checkboxes (exact unchanged original and path; used once, real file, not recalled by forgetting) and a button "File original", then shows the filing record (state, receipt, history) with the existing receipt wording. It states that the file is copied unchanged and that no text is read. The Spec 114 panel and the invoice journey are not edited.

### Unchanged

Upload (Spec 112) and the PDF worker's honest `encrypted` refusal; invoice review and its refusal (`invoices.source_review_required`) of such a document; unrestricted invoice filing; cited answers (Spec 115/116: an opaque document has no text and contributes no citation; unrestricted documents keep theirs); the 8 MiB / 64 MiB / 12-page bounds and quotas; no listing of the intake folder; no moving or removing of the original from where it came from; no folder watching and no automatic filing.

## Database change (awaits owner approval; not written)

**This slice cannot be implemented without a PostgreSQL migration.** Evidence: `butler_seal_filing()` (migration `0034`, replaced by `0039`, still current) raises `Filing requires a current approved plan` on every INSERT into `filing_executions` unless an `invoice_reviews` row exists for the document in state `reviewed`, with `revision = NEW.plan_revision`, an approved `filing_plan`, and a path whose digest equals `NEW.destination_key`. A copy-restricted PDF can never have such a row (`invoice_review.eligible`), and fabricating a review row for it would be false data and would unlock invoice review for a document that must stay unreviewed. The SQLite test database has no such trigger, so in-process tests would pass while the real stack refused; that is why the owner decision comes first.

Proposed migration, for the owner to approve, change or refuse (`0055_filing_opaque_original`, after `0054_filing_alpha_consent`):

1. replace `butler_seal_filing()` with the 0039 body whose INSERT branch accepts, besides the existing invoice rule (unchanged), a second rule that is checkable in SQL without a new column: `NEW.destination='local_folder'`, `NEW.folder_consent IS NOT NULL`, a document that is `active`, same owner and scope, `revision = NEW.source_revision`, `extraction_json ->> 'status' = 'encrypted'`, `reviewed = false`, no `invoice_reviews` row in state `reviewed` for it, and `NEW.destination_key = sha256(scope || ':invoices/originals/' || document id || '.pdf')`. The UPDATE branch has no review rule and is not changed;
2. no new table, column, role or grant (the runtime role already has `SELECT, INSERT, UPDATE` on `filing_executions`); `runtime_role.py` is untouched;
3. the downgrade restores the 0039 function and **refuses, changing nothing,** while any row exists that only the new rule admits (a filing with no matching reviewed `invoice_reviews` row), as 0054 refuses on `folder_consent`;
4. PostgreSQL evidence to be written and run with the migration: upgrade; the runtime role inserts an opaque request; the database refuses a request for a `ready`, reviewed, wrong-owner, wrong-scope, wrong-revision or wrong-path document, or a row without a consent digest; downgrade refused while a row exists; `alembic check` shows no drift. Tests that create these undeletable rows run only in the fresh-database `ws` fixture, never in the shared migrated database.

Alternatives for the owner: (a) the migration above (recommended: the guard stays in the database, no model change); (b) a new nullable column marking the purpose (larger, no extra safety, since the digest already binds it); (c) no filing of copy-restricted originals in this alpha (the owner files them by hand). This slice activates nothing, changes no default and makes no grant.

## Security

- Default off: the route needs the Spec 114/117 family profile (environment, mode, root id, empty hash list) and the PostgreSQL activation; a request is bound to the activation epoch current when made.
- Authority is exactly the consent: one document revision, one byte string, one path, one owner and scope, one root, one activation epoch, one purpose. Nothing extends to another document, a later revision, a second path, another root or the invoice purpose.
- Document bytes are source data and are never parsed on this route; the header, size and SHA-256 are compared by the existing folder destination.
- Denials carry fixed event names; no title, name, path, hash or byte is echoed in a response or audit event.
- Data leaving the private environment: none.

## Not in this slice

Manual metadata editing, folder watching, automatic filing, listing or moving or removing files in an intake folder, a dedicated drop folder, other extraction statuses, text extraction or OCR of a restricted PDF, decryption, conversion, any real document, deployment, production activation, new destinations, wider limits.

## Clarifications

1. **Separate route, not an extension of `/filing/request`.** The existing body requires an approved review revision and refuses unknown fields; reusing it would blur two purposes. Two bodies make cross-purpose use a validation error and leave Spec 114 untouched.
2. **`plan_revision` carries a request revision.** `filing_executions` is unique per `(document_id, plan_revision)` and the column is sealed. An opaque request has no plan; the value is a per-document counter that also makes a fresh request possible after a terminal one. It is bound into the digest.
3. **Derived path.** The brief excludes manual metadata editing; a derived path needs no document content and is checkable in SQL.
4. **Decisions D1-D5 of the A2 discovery** were adopted by the slice brief: bypass invoice review (D1), reuse the envelope with a distinct purpose (D2), same marked root (D3), `encrypted` only (D4), prefer no schema change (D5). D5 failed: a migration is necessary, which is why this slice stops here.

## Open questions (not answered by the owner)

1. **Migration `0055_filing_opaque_original`**: approve, change or refuse (alternatives above). Blocks all implementation.
2. Whether `encrypted` is the right and only status to open (D4 is a recommendation adopted in the brief, not an owner answer about the real PDF; this slice read no real document and does not know the real file's status).
3. The derived name `invoices/originals/<document id>.pdf` is an engineering choice; a readable name needs owner-provided metadata, which is excluded here.
4. The wording of the browser consent will be written by the engineer, not chosen by the owner.
5. Whether three requests per document revision is the right cap.
6. Acceptance of the family alpha gate: only the owner, after A1 verifies.
