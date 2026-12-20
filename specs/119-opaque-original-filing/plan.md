# Plan: spec 119

The design (this folder's spec, plan and tasks) was committed as `4ba59dd` before any code. After the owner's migration decision, relayed in the implementation brief (task `t_7e142568`), the code and tests below were written against it and this plan was updated to what was done. The gate, register and derived views are updated in the A6 step.

## Approach

Reuse the Spec 114 request row, consent column, folder authority, folder destination and filing worker. Add one route and one purpose; do not edit the invoice request, review or plan code paths.

## Changes (in order, as done)

1. **Owner decision** on the migration: given (spec.md, "Source of this contract").
2. `backend/alembic/versions/0055_filing_opaque_original.py`: replaces `butler_seal_filing()` (the `0039` body, loaded from its module, with one added OR branch in the INSERT rule); downgrade refuses while an original request with its derived key exists, otherwise restores `0039`. `models.py` is unchanged (no column, no constraint).
3. `backend/app/filing.py`: constants (`OPAQUE_VERSION`, `OPAQUE_PURPOSE`, `OPAQUE_STATUS`, `ORIGINAL_ROOT`, `MAX_ORIGINAL_REQUESTS`), `original_path`, `opaque_source_ok`, `opaque_digest` / `row_opaque_digest`, `is_opaque`; `consent_authorizes` judges an opaque row by the original record only and any other row by the invoice record only; models `OpaqueConsent` and `OriginalRequest`; `original_consent_matches`; `request_original`. `current_plan`, the invoice `Request` and `request` are unchanged.
4. `backend/app/filing_routes.py`: `POST /request-original`.
5. `backend/app/filing_worker.py`: `inspect` branches to `inspect_original` for an opaque row (path and key derived from the document id; same return shape; same fences). Claim, publication, reconcile and the folder destination are unchanged.
6. `backend/app/documents.py`: forgetting a document also scrubs its filings (an original has no invoice review through which the invoice path scrubbed them).
7. `frontend/src/filing-api.ts` (`requestOriginal`, `originalPath`), `filing-reasons.ts` (original wording), `OriginalFilingPanel.tsx`, one mount in `DocumentsPanel.tsx` for status `encrypted` owned by the caller. The Spec 114 panel and the invoice journey are not edited.
8. Tests: in-process `backend/tests/test_filing_original.py` (+ `original_support.py`); vitest `frontend/src/original-filing-api.test.ts`; mocked browser spec `frontend/browser/original-filing.spec.ts`; real-stack browser spec `frontend/e2e/original-filing.spec.ts`; PostgreSQL module `backend/tests/integration/test_filing_original_postgres.py` (fresh-database `ws` fixture only). Head references `0054` to `0055` in the tests and `scripts/test-db-restore.sh` that name the current head.
9. Workflow wiring: the mocked spec is added to the hosted-CI step that runs the mocked specs (`.github/workflows/ci.yml`); the real-stack spec is added to the PDF-worker phase of `scripts/test-containers.sh`.
10. Operator documentation: a section in `docs/LOCAL_FOLDER_PILOT.md`.
11. Spec folder: `spec.md`, `plan.md`, `tasks.md`, `convergence.md`.

## Decisions and why

- **No review row is ever created** for an original: that would unlock invoice review and invent data. The database rule therefore had to change (the owner's decision), instead of the application pretending a plan exists.
- **Purpose in the digest, not in a column.** The digest is already the sealed binding; a version string and purpose make cross-purpose use impossible without a schema change beyond the trigger function.
- **Purpose follows the source in the worker.** A consent value on an `encrypted`, unreviewed source is judged as an original, anything else as an invoice; a row can therefore not be authorized by the other purpose's digest, and a source that stops being restricted withdraws the request (`plan_changed`).
- **Derived path.** No owner-provided name, no metadata.
- **Fresh request = next request revision**, bound in the digest; a terminal request is never revived; the cap is three per document revision.
- **Encrypted only** (D4).
- **Real-stack browser spec is a negative case.** The disposable stack in `scripts/test-containers.sh` has no marked bind mount or folder worker, so the positive journey cannot honestly run there; it is the recorded Mini case (A5).

## Risks

- A trigger replacement runs on a table the audit and recovery tooling read; the migration review covers it. PostgreSQL evidence has not been produced yet.
- The in-process tests use SQLite, which has no trigger; the PostgreSQL module is mandatory before merge and was not run here.
- The synthetic restricted PDF fixture (`pdf_fixtures.pdf(encrypted=True)`) is not a real owner-password PDF; in-process tests stub the parser answer `encrypted`. The recorded Mini case needs a PDF the real poppler `pdfinfo` reports as `Encrypted: yes` (the real-stack spec uses the PDF worker's own case file).
- `documents.py` now scrubs filings on every forget; the invoice path's scrub is idempotent, so a second call is a no-op, but the full suite is the proof.
