# Spec 119: file the unchanged original of a copy-restricted PDF in the family alpha

Follow-up to specs 112 (binary PDF upload), 114 (family-alpha consent) and 117 (family install). Synthetic data only. No provider, model, connector, deployment or production access. This document claims no gate acceptance and no status change; the master, register and generated views are updated in the A6 step.

**State of this spec: implemented on the branch `codex/muse-spec119-opaque-original-filing` (source engineering, not merged). The migration decision was given (see "Database change"). The behaviour below is what the code does; where the first design text differed from the code it was corrected here and listed under "Implementation notes". Nothing here is merged, accepted or deployed. In-process tests and frontend tests ran; browser and PostgreSQL tests were written and did not run in the authoring environment (see `convergence.md`).**

## Source of this contract

The implementation brief is task `t_7e142568`. It resumes this design at its pinned head `4ba59dd499e9139fa46500239aef122eedddf39c` (base `13d61ad6e8c16aa70f6878c9812a1470613628a0`) and states that the owner approved migration `0055_filing_opaque_original` in the A1 thread after reviewing that design commit, and that the owner then directed A1 to make the feature work. That approval is quoted here from the brief; this spec holds no separate record of it. It covers this migration only: no further schema change, grant, role, activation, deployment or acceptance.

The earlier design brief is task `t_a0ea72f8` (base and expected head `13d61ad6e8c16aa70f6878c9812a1470613628a0`, branch `codex/muse-spec119-opaque-original-filing`). It comes from the A1 scope decision for the family alpha and was released by standing delegation. It is called "the slice brief" here and is not an owner approval of anything beyond the owner direction it quotes: make the owner's real, copy-restricted invoice usable. The A2 discovery attachment of task `t_33c4b5b5` (design decisions D1-D5 with recommended answers) was read; the slice brief adopts those recommendations as bounded engineering decisions. Everything cited below was re-derived from this tree.

## Problem

A PDF that opens without a password but forbids copying is reported by the PDF worker (`pdf-worker/worker.py`) as `encrypted`: no text is extracted, which is honest and stays. The original bytes are stored exactly (Spec 112). But every filing route needs an approved invoice plan, and an invoice plan needs a reviewed source:

1. `invoice_review.eligible()` (`backend/app/invoice_review.py:60`) requires extraction status `ready` (or no extraction);
2. `filing.current_plan()` (`backend/app/filing.py:402`) requires a `reviewed` invoice review, an approved plan and `eligible(source)`;
3. the database refuses a filing row without such a plan (see "Database change").

So such a PDF can never be filed, although filing exact bytes needs none of its text.

## Behaviour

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

The filing worker's claim and publication re-check, under the same locks, that the row's digest equals the recomputed opaque record; the source is still the exact revision, active, `encrypted`, same owner and scope; its bytes have the recorded size and SHA-256 (read from the exact revision); the mode is `family_alpha`; the root and the activation epoch are current (`authority_expired` otherwise); and the destination key equals the derived path. Then the existing intent-before-effect, no-overwrite `FolderDestination.publish`, evidence file, receipt, audit, replay and reconcile-before-retry code runs unchanged. The shared review lock is still taken in the usual order (owner, source, review, filing row) but no plan is consulted for an original; an original row is never treated as an invoice row or the reverse.

### Frontend

A small panel "File original" in the document view for an `encrypted` document the caller owns. It shows destination root and path, file name, source revision, size and SHA-256, has its own two checkboxes (exact unchanged original and path; used once, real file, not recalled by forgetting) and a button "File original", then shows the filing record (state, receipt, history) with the existing receipt wording. It states that the file is copied unchanged and that no text is read. The Spec 114 panel and the invoice journey are not edited.

### Unchanged

Upload (Spec 112) and the PDF worker's honest `encrypted` refusal; invoice review and its refusal (`invoices.source_review_required`) of such a document; unrestricted invoice filing; cited answers (Spec 115/116: an opaque document has no text and contributes no citation; unrestricted documents keep theirs); the 8 MiB / 64 MiB / 12-page bounds and quotas; no listing of the intake folder; no moving or removing of the original from where it came from; no folder watching and no automatic filing.

## Database change (owner-approved migration `0055_filing_opaque_original`; implemented; not applied anywhere)

**This slice cannot work without a PostgreSQL migration.** Evidence: `butler_seal_filing()` (migration `0034`, replaced by `0039`, still current at the base) raises `Filing requires a current approved plan` on every INSERT into `filing_executions` unless an `invoice_reviews` row exists for the document in state `reviewed`, with `revision = NEW.plan_revision`, an approved `filing_plan`, and a path whose digest equals `NEW.destination_key`. A copy-restricted PDF can never have such a row (`invoice_review.eligible`), and the invoice seal (`butler_seal_invoice`, migration `0028`) itself refuses a review of a source that is not reviewed. Fabricating a review row would be false data and would unlock invoice review for a document that must stay unreviewed. The SQLite test database has no such trigger, so in-process tests alone would pass while the real stack refused; that is why PostgreSQL evidence is part of the slice.

What the migration does (file `backend/alembic/versions/0055_filing_opaque_original.py`, `down_revision = 0054_filing_alpha_consent`):

1. It replaces the one function `butler_seal_filing()` with the `0039` body, taken from the `0039` module itself so the downgrade restores exactly that text, in which the INSERT rule is `IF NOT (<unchanged invoice rule> OR <original rule>)`. The original rule: `NEW.destination='local_folder'`, `NEW.folder_consent IS NOT NULL`, and a `document_records` row that is `active`, of the same owner and scope, at `revision = NEW.source_revision`, with `reviewed IS NOT TRUE`, `extraction_json->>'status' = 'encrypted'`, no `invoice_reviews` row in state `reviewed`, and `NEW.destination_key = sha256(scope || ':' || 'invoices/originals/' || document id || '.pdf')`. The UPDATE branch and every other rule are unchanged; the trigger itself is not touched.
2. No new table, column, role, grant or privilege. The runtime role keeps its table-level `SELECT, INSERT, UPDATE`; `runtime_role.py` is untouched; the function stays non-`SECURITY DEFINER` with `search_path=pg_catalog`.
3. The downgrade refuses, changing nothing, while any `filing_executions` row exists with `destination='local_folder'`, a consent value and the derived original key (a row the older function would not have admitted). Rows scrubbed by forgetting have no key and do not block. Otherwise it restores the `0039` function.
4. Head references in tests and in `scripts/test-db-restore.sh` moved from `0054` to `0055`.

The migration was **not run** against PostgreSQL where this was written. The PostgreSQL module `backend/tests/integration/test_filing_original_postgres.py` (fresh-database `ws` fixture only, because the rows it creates can never be deleted) is the evidence to run on a disposable database: upgrade; the runtime role inserts an original request; the seal refuses an unrestricted, wrong-owner, wrong-scope, wrong-revision, wrong-path, no-consent or simulated-destination row; the database cannot hold a reviewed invoice review for a restricted original; the runtime role cannot change the destination key, consent or request revision or delete; downgrade refused while a request exists, allowed after forgetting; `alembic check`; no new grant. Applying the migration to any non-disposable database is a separate rollout step, not done here. This slice activates nothing, changes no default and makes no grant.

## Security

- Default off: the route needs the Spec 114/117 family profile (environment, mode, root id, empty hash list) and the PostgreSQL activation; a request is bound to the activation epoch current when made.
- Authority is exactly the consent: one document revision, one byte string, one path, one owner and scope, one root, one activation epoch, one purpose. Nothing extends to another document, a later revision, a second path, another root or the invoice purpose.
- Document bytes are source data and are never parsed on this route; the header, size and SHA-256 are compared by the existing folder destination.
- Denials carry fixed event names; no title, name, path, hash or byte is echoed in a response or audit event.
- Data leaving the private environment: none.

## Not in this slice

Manual metadata editing, folder watching, automatic filing, listing or moving or removing files in an intake folder, a dedicated drop folder, other extraction statuses, text extraction or OCR of a restricted PDF, decryption, conversion, any real document, deployment, production activation, new destinations, wider limits.

## Implementation notes (where the code settled something the first design text left open)

- **Request revision and cap.** `plan_revision` of an original request is `max(plan_revision of the document's filings) + 1`; at most three requests exist per document revision (`filing.request_limit`, checked after the other refusals).
- **Replay.** Only a request of this purpose for this source revision that is `pending`, `unknown` or `filed` is replayed (200). A `cancelled` or `failed` one is not revived and does not block: the owner makes a fresh request. An existing live request of another purpose (a different destination key or no consent value) refuses with `filing.purpose_mismatch`.
- **Purpose follows the source.** `filing.is_opaque(row, source)` is true for a row with a consent value on a source that is `encrypted`, active and unreviewed; such a row is authorized only by the original record, any other source only by the invoice record. The worker's `inspect_original` derives path and key from the document id and never reads a plan.
- **Forgetting.** `documents.py` now also calls `filing.scrub_for_document` when a document is forgotten, because the invoice path only scrubbed filings through an invoice review, which an original never has. The call is idempotent; without it an original's consent value and destination key would have outlived the document.
- **Order of refusals.** Folder environment (`folder_refusal`) is checked before eligibility; a `reviewed` invoice review row or a non-`encrypted` source is `filing.original_not_eligible` (409).
- **Browser placement.** Two browser specs: a mocked-API spec (`frontend/browser/original-filing.spec.ts`) in the hosted-CI step that runs the mocked specs, and a real-stack spec (`frontend/e2e/original-filing.spec.ts`) switched on in `scripts/test-containers.sh` (the PDF-worker phase). The real stack has no marked folder, so the latter proves the honest negative only (restricted PDF stored as `encrypted`, nothing offered, route refused with 422, nothing recorded, unrestricted PDF unaffected). The positive journey on the real stack is A5's recorded Mini case.
- **Positive real-stack harness (task `t_f85c35c9`).** The earlier text left the positive case to a recorded Mini run whose source (a spec with a placeholder PDF, no filing route assertion and no recording) was not usable. This slice adds a runnable harness modelled on the Spec 117 one: `scripts/original-filing-browser/run.sh` (with `make_fixture.py`, `seed.py`, `verify_report.py`) and `frontend/family-alpha/original-filing.spec.ts` with `original-filing.config.ts`. On a disposable `BUTLER_ENV=family_alpha` Compose project with one marked local bind mount, the real PDF worker, the real filing worker and the restricted runtime role, it (1) uploads a synthetic copy-restricted PDF through the page and requires the real worker's answer `encrypted` from the upload response; (2) checks the refusals (wrong digest, wrong root, wrong revision, missing consent) record and write nothing; (3) ticks both acknowledgements, presses the actual "File original" button and requires `POST /api/v1/filing/request-original` to return 201 with exactly the body the page showed; (4) waits for the receipt "Filed: one unchanged copy…" written by the real folder worker; (5) checks on the host and in the browser container that exactly one file exists at `invoices/originals/<document id>.pdf`, byte for byte the fixture, and that the stored original (digest, size, revision, `encrypted`, unreviewed) is unchanged; (6) repeats the request and requires a replay with the same inode; (7) stops and starts the whole stack (database included) and a second recorded case signs in again and finds the same filing, receipt, file and original, with a repeated request still a replay. The script then checks the single durable `filed` row and the audit events, and requires video and trace for both cases and zero skips.
- **Fixture.** The restricted PDF is `backend/tests/pdf_fixtures.pdf(encrypted=True)`, the same synthetic file the PDF worker's own acceptance cases use (the worker reports `encrypted` for it, either through `Encrypted: yes` or a password error; both give the status). It is generated by the script outside the repository. Whether it is the "opens without a password but forbids copying" kind, as opposed to one that asks for a password, was not verified here (no poppler in the authoring environment); the harness asserts only the worker's real answer.
- **Not hosted CI.** The case needs a marked, activated host folder and a stack restart; `scripts/test-containers.sh` cannot offer that, so the case is not switched on there. It runs only where Docker is available and someone runs the command above; a hosted run would not exercise it.

## Clarifications

1. **Separate route, not an extension of `/filing/request`.** The existing body requires an approved review revision and refuses unknown fields; reusing it would blur two purposes. Two bodies make cross-purpose use a validation error and leave Spec 114 untouched.
2. **`plan_revision` carries a request revision.** `filing_executions` is unique per `(document_id, plan_revision)` and the column is sealed. An opaque request has no plan; the value is a per-document counter that also makes a fresh request possible after a terminal one. It is bound into the digest.
3. **Derived path.** The brief excludes manual metadata editing; a derived path needs no document content and is checkable in SQL.
4. **Decisions D1-D5 of the A2 discovery** were adopted by the slice brief: bypass invoice review (D1), reuse the envelope with a distinct purpose (D2), same marked root (D3), `encrypted` only (D4), prefer no schema change (D5). D5 failed: a migration is necessary; the owner approved it (see "Source of this contract").

## Open questions (not answered by the owner)

1. Whether `encrypted` is the right and only status to open (D4 is a recommendation adopted in the brief, not an owner answer about the real PDF; this slice read no real document and does not know the real file's status).
2. The derived name `invoices/originals/<document id>.pdf` is an engineering choice; a readable name needs owner-provided metadata, which is excluded here.
3. The wording of the browser consent was written by the engineer, not chosen by the owner.
4. Whether three requests per document revision is the right cap.
5. Applying migration `0055` to any non-disposable database, any release and the private walkthrough with the actual PDF are separate steps with their own evidence; this spec does not decide them.
6. Acceptance of the family alpha gate: only the owner, after A1 verifies.
7. Whether the positive browser case should also run in hosted CI (it would need a marked, activated folder and a restart step in `scripts/test-containers.sh`); this slice did not add that and did not run the harness.
