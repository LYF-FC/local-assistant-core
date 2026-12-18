# Spec 112: bounded binary PDF upload and local-folder filing

Follow-up to specs 078 (paper invoice), 081 (local-folder pilot) and the PDF ingestion and PDF worker contracts. Synthetic data only. No provider, model, retrieval or connector call. This document claims no gate acceptance and no status change.

## Source of this contract

The slice brief (task `t_aa06eca7`, base `2fcc53bc4d0b31f721ac5606a59f6a5203c3f763`, branch `codex/muse-spec112-durable`) was released by standing delegation. It follows the owner decision "Option A" (binary PDF upload and local filing now; long scans and background OCR later; no production deployment, VPN change, connector, private-data replay, family-alpha acceptance or model adoption), which supersedes the earlier base64-size-only brief. The A5 validation plan (`t_e09f20d8`) was read. Where it names things this repository does not have (a `generate_synthetic_pdf.py` script, an `--ocr-pages` flag, a `filings/` folder, "no new routes", a `filings` table) this spec follows the code and says so under Clarifications.

## Problem

PDF ingestion and local-folder filing both cap raw bytes at 131,072 (128 KiB), in layers that must agree:

| Layer | Where | Cap |
|---|---|---|
| Proxy | `infra/core/Caddyfile` `@document_upload` | 192 KB request body (base64 JSON) |
| API, base64 | `documents.decode`, `documents.File` | 131,072 raw bytes |
| Parser | `pdf_ingestion.MAX_ORIGINAL`, `pdf-worker/worker.py MAX_INPUT` | 131,072 |
| Filing | `folder_destination.MAX_PDF`, `filing.folder_refusal` | 131,072 |
| PostgreSQL | `ck_document_content` (`byte_size`), `ck_filing_folder` (`folder_size`) | 131,072 |

A realistic digital PDF (embedded fonts, a logo) is larger. This slice does **not** raise the base64 path.

## Behaviour

### Upload (new, binary)

`POST /api/v1/documents/upload` accepts one PDF as the raw request body.

- `Content-Type: application/pdf` (anything else: 415). `Content-Length` is required (411) and must be 1 to 8 MiB (413 above, before any body is read).
- `X-Butler-Upload`: base64url of a UTF-8 JSON object `{scope, title, filename, source_reference?, ingest_key}`, validated by the same rules as the existing upload (unknown fields forbidden, printable text, `.pdf` basename, `ingest_key` required). At most 6,144 characters. **No path is ever taken from the browser**; `filename` is a display name with the existing basename rules.
- `X-Butler-Sha256`: lowercase hex SHA-256 of the file the browser selected. The server hashes the bytes it received and refuses a mismatch (422), so a corrupted body never becomes an original.
- Same session, CSRF, origin and scope authority as every document route. Authority is checked **before the body is read** and again in the committing transaction after it is read, so a revoked session cannot store a document.
- The body is read in chunks into one bounded in-memory buffer (no temporary file, so there is nothing on disk to clean up). It is refused as soon as it exceeds the limit (413). A client that disconnects or sends fewer bytes than declared stores nothing (400). A body that takes longer than 60 seconds is refused (408). At most two uploads are read at once per API process; a third gets 429 and is not read.
- Then the existing path: PDF header check, parser exchange (digital text; the explicit OCR step is unchanged), `ingest_key` replay and conflict rules, per-owner quota, and the original and its first revision written in one transaction with the `documents.uploaded` audit event.
- Result: 201 with the same document body as the existing upload. A replay with the same key and the same request returns the first result (`documents.upload_replayed`); the same key with different bytes or metadata is 409. The idempotency hash of this route covers the metadata and the SHA-256 of the bytes. It is not interchangeable with the hash of the base64 route, so replaying one request through the other route is 409 `documents.ingest_conflict` (stated, not hidden).
- Refusals are audited as denials with fixed event names (`documents.upload_too_large`, `upload_incomplete`, `upload_timeout`, `upload_busy`, `upload_type`, `upload_length_required`, `upload_header`, `upload_digest`, `upload_not_pdf`, `upload_empty`). No file name, title or byte appears in an event.

The existing `POST /api/v1/documents` (base64, 128 KiB) is unchanged and stays the path for text and Markdown originals. A PDF at or below 128 KiB can still use it.

### Limits selected

| Limit | Value | Basis |
|---|---|---|
| Original PDF | 8 MiB (8,388,608 bytes) | Slice-brief proposal; see Resource evidence |
| Digital pages | **12** (unchanged) | The brief proposed 40; see below |
| Scan pages for the explicit OCR step | 2 (unchanged) | Owner decision |
| Extracted text | 32,000 characters (unchanged) | Existing cap in worker, API and PostgreSQL |
| Per-owner retained bytes (originals of every revision plus text) | 64 MiB (was 8 MiB) | An 8 MiB original could never fit the old quota. Every revision keeps a full copy, so a maximum original and its review revision are 16 MiB; 64 MiB holds three such documents |
| Parser limits | 8 s per tool call, 3 s CPU, 256 MiB address space, 18 s total for OCR (unchanged) | Existing worker guard |
| Concurrent upload reads | 2 per API process | Memory bound: 2 x 8 MiB buffers |

**Pages stay at 12.** The page cap is mirrored in the worker, the API validator, the frontend parser and the PostgreSQL function `butler_pdf_extraction_valid`, which also bounds `page_spans` and `empty_pages`. Raising it needs a second, wider migration of that function. The 32,000-character text cap also limits a useful digital document to roughly 12 dense pages. Whether to go to 20 or 40 is an open question for the owner, not a decision taken here. The useful synthetic example is therefore a 12-page document (the top of the existing range, inside the brief's 10 to 20).

### Resource evidence

Docker, PostgreSQL, Poppler and Tesseract are not available where this was authored, so **no worker resource measurement was made at 8 MiB**. What is argued from the code: the worker holds the frame plus about three copies (about 32 MiB) against a 384 MiB container limit; the guard child keeps its 3 s CPU and 256 MiB address-space limits whatever the input size; the pipe write is chunked at 16 KiB under the existing 8 s deadline; an input that exceeds a guard limit already ends as the honest `resource_limit` extraction state. 8 MiB is a proposal that the hosted container run must confirm. If it does not hold, the limit is one constant per layer.

### Original view and download

`POST /api/v1/documents/{id}/original/download` (body: the existing `Original` model, including the copy-limits acknowledgement) returns the stored bytes with `Content-Type: application/pdf` (or `text/plain; charset=utf-8` for a text original), `Content-Disposition: attachment`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` and `X-Butler-Sha256`. Same authority, ownership rule for older versions and `documents.original_exported` audit as the JSON original route.

The JSON original route (base64) is unchanged for originals up to 128 KiB. For a larger stored original it answers 413 (`documents.original_use_download`) instead of building an 11 MB encoded response. The browser uses the download route for a current original larger than 128 KiB and falls back to it when the JSON route answers 413, and verifies the SHA-256 against the record before showing or saving anything.

### Filing

Filing is unchanged in kind: review, an approved filing plan, a **separate** explicit filing request with consent, the claim, and a write to the dedicated local folder that only the filing worker mounts. What changes is the byte ceiling of a folder filing, from 128 KiB to 8 MiB, in `folder_destination.MAX_PDF` and `filing.folder_refusal`, and the matching PostgreSQL CHECK on `filing_executions.folder_size`. Unchanged and still required: development or test environment only; the dedicated marked root; descriptor-relative access with symlinks refused; no overwrite (an existing name is a collision); the evidence file, publication marker and hard link; the current write epoch; the exact approved hash being on the configured fixture allow-list (`BUTLER_FILING_FOLDER_ALLOWED_SHA256`, so a generated synthetic PDF is filed only if its SHA-256 is listed); read-back verification; recovery and reconciliation. The receipt is a file whose bytes, SHA-256 and size equal the original's.

## Database change (awaits owner approval)

Migration `0053_pdf_upload_limits`, after `0052_needs_choice_undo`. **This migration is a draft. It awaits the owner's migration decision and must not be applied to a non-disposable database or merged before that decision.** It replaces exactly two CHECK constraints and nothing else:

1. `document_records.ck_document_content`: `byte_size BETWEEN 1 AND 131072` becomes `BETWEEN 1 AND 8388608`; the rest of the expression is the current one. The slice brief names the filing CHECK; this second constraint caps the same value one table earlier and must move with it, or no PDF above 128 KiB can be stored at all.
2. `filing_executions.ck_filing_folder`: `folder_size BETWEEN 1 AND 131072` becomes `BETWEEN 1 AND 8388608`; the rest is unchanged.

No table, column, trigger, function, role or grant changes (`runtime_role.py` is untouched; the runtime role still has no DELETE or TRUNCATE on either table). Existing rows (all at most 131,072 bytes) satisfy the wider constraints, so the upgrade changes no row and needs no backfill.

**Downgrade refuses, changing nothing,** while any `document_records.byte_size`, any `document_versions` original or any `filing_executions.folder_size` exceeds 131,072, because the earlier constraints cannot hold those rows and they must not be deleted or truncated silently. A large document can be forgotten through the product, which clears its sizes and originals. A filing above 128 KiB cannot be removed (filing deletion is sealed), so the downgrade stays refused by design while one exists.

PostgreSQL evidence required before the migration is relied on (written, **not run** here): upgrade accepts a row above 128 KiB and rejects 8 MiB + 1 on both tables; a pre-existing small row survives; downgrade with a large row refuses and changes nothing; downgrade with only small rows restores the earlier constraints; `alembic check` shows no drift; audit rows survive. These tests create sealed rows, so they run only in the fresh-database `ws` fixture, never in the shared migrated database.

## Security

- Authority before and after the body. Existing scope grants and the existing rule that only the creator reads an older version are unchanged.
- The browser supplies bytes and display metadata only. No path, directory, folder id or destination name comes from the upload request. The folder name is the approved plan's relative path, canonicalised and confined by the existing filing code.
- The proxy bounds the dedicated route at 8 MiB. **Every other route keeps its bound** (64 KB general, 192 KB for the two base64 routes). The API enforces the same ceiling itself.
- Worker isolation (network mode `none`, read-only root, guard limits, user) is unchanged.
- Extracted text and original content are source data, never instructions.

## Not in this slice

Long OCR and background extraction; scans above two pages; a generic file drop or other types; model, retrieval or answer changes; any new provider; replacing a document with a binary body (the base64 replace route stays 128 KiB); managed archive copies of originals above 128 KiB (`document_archive.MAX_OBJECT` is unchanged; a larger original fails closed there as `documents.archive_unavailable`); page-limit changes; production, VPN or real-data use.

## Clarifications

1. **Plan versus code.** The A5 plan says "no new routes". The brief requires bounds "at the dedicated proxy and app routes", and the proxy can only bound a body per route, so a dedicated route is the contract. The plan's other names also differ from the repository (files go to `invoices/<path>.pdf` in the marked root; the table is `filing_executions`). Its 41-page case is covered by a 13-page case because the limit is 12. Its generator script does not exist; a generator is written for this slice (`backend/tests/pdf_fixtures.py::large_pdf` and `scripts/pdf-worker-cases.py`).
2. **Streaming.** The body is consumed incrementally and refused at the limit without buffering further; once complete it is held in memory because the original is a database value and goes to the parser as one frame. There is no spool file.
3. **The digest** is computed by the browser from the selected file; it detects corruption in transit, it is not authentication.
4. **Idempotency across routes** is deliberately not unified (see Upload).
5. **Folder-pilot stack in hosted CI.** Hosted CI does not run the local-folder pilot stack (it needs a host directory owned by uid 10001). The CI browser test covers upload, original view and download, review, and the oversize, truncated and invalid refusals. The filing consent and the folder receipt for an original above 128 KiB are covered at the filing-worker level (a real directory, PostgreSQL integration tests written but not run here) and remain a gap for an owner-run local-folder rehearsal.

## Open questions (not answered by the owner)

1. Is 12 digital pages acceptable, or should the cap rise to 20 or 40 (a further migration of `butler_pdf_extraction_valid`, new worker evidence, and a decision about the 32,000-character text cap)?
2. Approval of migration `0053_pdf_upload_limits`, its refuse-on-downgrade rule and the exact CHECK text above.
3. Approval of 8 MiB as the file limit after hosted container evidence, and of the 64 MiB per-owner retained-bytes quota.
4. Should managed archive copies later cover originals above 128 KiB?
5. Should a replace-by-binary route follow?
