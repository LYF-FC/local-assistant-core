# Convergence: spec 112

Written after the implementation. It records what exists, what was tested at which level, and what remains. Nothing here is an acceptance, a gate decision or a claim that a browser, PostgreSQL or container test passed: those were **not run** where this was authored (no Docker, PostgreSQL, Poppler, Caddy or browser there). Base `2fcc53bc4d0b31f721ac5606a59f6a5203c3f763`, branch `codex/muse-spec112-durable`.

## Implemented

- `backend/app/upload_limits.py`: the shared numbers (128 KiB legacy, 8 MiB PDF, 60 s read, 2 concurrent reads, 6,144-character header, 64 MiB retained per owner). `pdf_ingestion.MAX_ORIGINAL` and `folder_destination.MAX_PDF` read it; `pdf-worker/worker.py MAX_INPUT` repeats 8 MiB and a test compares the source text.
- `POST /api/v1/documents/upload` (`document_routes.py`, `document_upload.py`): raw `application/pdf` body, required `Content-Length`, metadata in `X-Butler-Upload`, file digest in `X-Butler-Sha256`. Authority probe before the body is read, bounded incremental read under a deadline with a per-process concurrency gate, digest and `%PDF-` checks, then `documents.create(..., binary)` in one transaction. Fixed audited refusals: 411, 413, 415, 422 (header, empty, digest, not a PDF), 429, 408, 400 (incomplete or disconnected). Nothing is stored on any refusal.
- `documents.create` accepts `binary`; `UploadMeta` model; the idempotency hash covers the metadata and the bytes' SHA-256; the quota constant is 64 MiB.
- `POST /api/v1/documents/{id}/original/download` returns the stored bytes with digest and revision headers; the JSON original route answers 413 `documents.original_use_download` above 128 KiB.
- Parser: API and worker accept up to 8 MiB; guard, container limits, network mode and page and text caps are unchanged (12 pages, 2 OCR pages, 32,000 characters).
- Filing: `folder_destination.MAX_PDF` and `filing.folder_refusal` use 8 MiB; the claim, intent, evidence, marker, link, no-overwrite, epoch and recovery code is unchanged and unedited.
- Draft migration `backend/alembic/versions/0053_pdf_upload_limits.py` and the two matching `CheckConstraint`s in `models.py` (`ck_document_content` byte_size, `ck_filing_folder` folder_size: 131072 becomes 8388608). Refuses to downgrade while a document, stored original or filing above 128 KiB exists. **It awaits the owner's migration decision.** Head references moved to 0053 in `test_calendar_schema.py`, `test_recovery_staging_postgres.py`, `scripts/test-db-restore.sh` (edited, not run), and the 0052 test steps down to 0052 first.
- `infra/core/Caddyfile`: one dedicated first `handle` for the exact path with `max_size 8MiB`; the 64 KB and 192 KB blocks are untouched.
- Frontend: `uploadBinary`, `prepareFile`, binary `original()` with SHA-256 verification and a 413 fallback, 8 MiB document size ceiling, clearer refusal messages, panel wording.
- Synthetic data: `pdf_fixtures.large_pdf/large_texts/pdf(padding=)`; worker cases `large-digital` (12 pages, 1.5 MiB) and `large-page-limit` (13 pages); the worker check builds the exact 8 MiB and 8 MiB + 1 documents and prints the elapsed parse time.
- Browser: `frontend/e2e/binary-pdf-upload.spec.ts`, **switched on** in `scripts/test-containers.sh` in the PDF worker phase (`pdf-ingestion.spec.ts binary-pdf-upload.spec.ts`), and the worker check run now mounts `pdf_fixtures.py` read-only.
- Leakage route inventory: the download route is swept like the original route; the upload route is credited to two existing tests by name.
- Documents: `docs/PDF_INGESTION.md` (limits and a binary-upload section) and `docs/LOCAL_FOLDER_PILOT.md` (8 MiB).

## Limits selected, and the evidence for them

8 MiB per PDF and 12 digital pages. **No resource measurement at 8 MiB exists**: the slice brief proposed 40 pages and 8 MiB subject to resource evidence, and the first measurement is the hosted worker check (it prints the elapsed time for the exact 8 MiB document and fails if the real parser does not return `ready` for it). 12 pages were kept because the page cap is mirrored in a PostgreSQL function and the text cap would bind first. The useful synthetic example is the 12-page, 1.5 MiB report (about 13,000 characters, 240 lines), generated deterministically; it is 12 times the old limit.

## Tested

| Level | What | Result |
|---|---|---|
| SQLite unit (backend) | `test_binary_upload.py` (25 tests): upload to review to cited page excerpt to byte-exact download and older revision; exact 8 MiB accepted and +1 byte refused with nothing stored; replay returns one document, changed bytes or metadata conflict, cross-route replay conflicts; 12 parametrized refusals (type, chunked, empty, header forms, path and extra fields, extension, digest, not a PDF, truncated) each audited once with no echo; authority before the body (no session, wrong CSRF, foreign origin, foreign scope) with the reader never reached; concurrency gate 429; reader unit tests for disconnect, timeout, overrun, shortfall and slot release; quota counting actual bytes and forgetting freeing them; default quota arithmetic; unavailable parser still stores the exact original; another member cannot read a private original or version; base64 route and JSON original unchanged for small files and still 422 above 128 KiB; limits agree across API, parser, filing, worker source, models and Caddyfile; Caddyfile policy (only the dedicated route has 8 MiB, ordering) | passed locally |
| SQLite unit (filing) | `test_folder_destination.py`: a 3 MiB original published byte for byte, second request for the same name is a collision, other bytes are not reported filed; `acceptable_original` and `folder_refusal` at the exact 8 MiB bound and one byte over, and an unlisted hash refused at any size | passed locally |
| Whole backend, non-integration | `pytest -m 'not integration'` twice: the second run's failing files are only `test_recovery_set_*`, `test_recovery_staging` and one `test_calendar_fetch` test (51 failures, 652 errors) | **fails locally for reasons that predate this change**: `recovery_set/fsset.py` uses `os.O_PATH` (Linux only) on this macOS host and one environment-variable assertion differs; neither touches code changed here. A clean-base comparison was not run. The first run passed 3,126 tests. The pass count of the second run was not captured |
| Whole-MVP leakage suite | `test_mvp_leakage*.py`: the new download route is swept as every actor, the new upload route is credited | 58 passed locally |
| Lint, format | `ruff check`, `ruff format --check` | passed locally |
| Frontend unit and build | `npm test` (52 files, 1,417 tests including the new binary upload, download, digest-mismatch, header-mismatch, 413-fallback and size-bound cases) and `npm run build` | passed locally |
| Repository policy | `check_repository.py`, `test_ci_scope.py`, the five script test files of `make policy` | passed locally |
| PostgreSQL | `integration/test_pdf_upload_limits_postgres.py`: upload on the runtime role to a 3 MiB original, exact download, review, approved plan, separate folder request, worker publication with identical bytes and recorded size; both CHECKs at the bound, one byte over and zero; runtime role still lacks DELETE and TRUNCATE; downgrade refused with nothing changed while the large rows exist, and still refused after the document is forgotten because the filing row is sealed; a small-row round trip down to 0052 (older bounds return, a 131073 update is refused) and back up with `alembic check`. Both use the fresh-database `ws` fixture only | **written, not run** |
| Worker, container | `pdf-worker-checks.py`: `large-digital` text, `large-page-limit` as `resource_limit`, the exact 8 MiB document parsed by the real parser with its time printed, 8 MiB + 1 refused before parsing | **written, not run** |
| Browser | `binary-pdf-upload.spec.ts`: 12-page upload as raw bytes (request body and digest compared), original view of page 1 of 12, review, cited excerpt, byte-exact download, narrow-viewport check; 13 pages kept as `resource_limit` with no review control; over 8 MiB and a non-PDF refused in the page, an oversized body that bypasses the page answered 413 by the proxy and the library count unchanged; an aborted upload followed by a retry with the same key creates one document | **written, not run**; enabled in `scripts/test-containers.sh` |
| Caddy | the new block with `max_size 8MiB` | **not validated by Caddy** (no Caddy available); only text-level policy tests ran |
| Videos and traces | the hosted browser phase records them under the existing recording folder; none exist for this head | **none** |

## Not covered, and open risks

- **Filing through the browser.** Hosted CI does not run the folder-pilot stack, so upload to a folder receipt is not exercised in one browser run. The pieces are tested separately (upload and review in the browser, claim and publication on PostgreSQL, publication on a real directory). An owner-run local-folder rehearsal with a generated PDF whose SHA-256 is listed in `BUTLER_FILING_FOLDER_ALLOWED_SHA256` remains.
- **Resource evidence** at 8 MiB (time, memory, CPU limit of the guard) is unmeasured; `RLIMIT_CPU` 3 s may turn a dense large PDF into `resource_limit`, which is an honest state but would make the 8 MiB bound moot for some files.
- **Memory.** Two 8 MiB request buffers plus copies per API process are held; the API container limit was not re-measured.
- **Migration 0053** is a draft. Downgrade is refused by design once a filing above 128 KiB exists.
- **Page limit** stays 12 (open question 1 in spec.md); managed archive copies and replacement above 128 KiB are unsupported; the encoded-route and binary-route idempotency hashes differ by design.
- **Retention.** Every revision keeps a full copy of the original, so a maximum PDF with its review revision uses 16 MiB of the 64 MiB owner quota.
- The A5 plan's evidence file names (`spec112/Movies/*.mp4`) were not produced; no claim is made for them.
