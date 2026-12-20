# Plan: spec 119

**Status: written before any code, and no code has been written. Steps 2 onward wait for the owner's decision on migration `0055_filing_opaque_original` (spec.md, "Database change").**

## Approach

Reuse the Spec 114 request row, consent column, folder authority, folder destination and filing worker. Add one route and one purpose; do not edit the invoice request, review or plan code paths.

## Changes (in order)

1. **Owner decision** on the migration (spec.md). Stop condition; nothing below starts before it.
2. `backend/alembic/versions/0055_filing_opaque_original.py`: replace `butler_seal_filing()` as in spec.md; downgrade refuses while an opaque-only row exists. Update `models.py` only if the decision changes the model (the recommended option does not).
3. `backend/app/filing.py`: constants (`OPAQUE_VERSION`, `OPAQUE_PURPOSE`, `ORIGINAL_ROOT`), `original_path(document_id)`, `opaque_digest` / `row_opaque_digest`, `opaque_source_ok(source)`, `is_opaque(row, source)`; `consent_authorizes` accepts an opaque digest only together with `opaque_source_ok`; models `OpaqueConsent` and `OriginalRequest`; `request_original(db, token, csrf, body)` with the checks of spec.md; `current_plan` and the invoice `request` are not changed.
4. `backend/app/filing_routes.py`: `POST /request-original`.
5. `backend/app/filing_worker.py`: `inspect` branches on `filing.is_opaque(row, source)` (no review required; derive path and key from the document id; same fences, same return shape); `lock_plan` already tolerates a missing review.
6. `frontend/src/filing-api.ts` (`requestOriginal`, parsing with the existing `parseFiling`, which does not require a review), `frontend/src/OriginalFilingPanel.tsx`, one mount line in `DocumentsPanel.tsx` under the PDF extraction section for status `encrypted`; wording in `filing-reasons.ts` for the new refusals.
7. Tests: in-process (SQLite) `backend/tests/test_filing_original.py`; vitest for the API client and panel; a mocked-API browser case following Spec 114's pattern (`frontend/browser/`), switched on in the workflow that runs the existing mocked browser specs; PostgreSQL module `backend/tests/integration/test_filing_original_postgres.py` (fresh-database `ws` fixture only). The recorded Mini case with a synthetic restricted PDF is for A5.
8. Spec folder: `spec.md`, `plan.md`, `tasks.md`, `convergence.md`.

## Decisions and why

- **No review row is ever created** for an opaque original: that would unlock invoice review and invent data. The database rule therefore has to change (the owner's decision), instead of the application pretending a plan exists.
- **Purpose in the digest, not in a column.** The digest is already the sealed binding; a version string and purpose make cross-purpose use impossible without a schema change beyond the trigger.
- **Derived path.** No owner-provided name, no metadata.
- **Fresh request = next request revision**, bound in the digest; a terminal request is never revived.
- **Encrypted only** (D4).

## Browser test placement

Spec 114's browser case is a mocked-API Playwright spec run by the CI step that lists the mocked specs (`.github/workflows/ci.yml`, "Synthetic document and invoice browser regressions"); `scripts/test-containers.sh` runs the real-stack `frontend/e2e` specs, whose stack has no marked bind mount or folder worker. A new mocked spec would go in the former; it cannot honestly run in `test-containers.sh`. The real-stack proof is the recorded Mini case (A5) on the Spec 117 disposable harness (`scripts/family-alpha-browser/`), which needs a synthetic restricted PDF supplied by the caller.

## Risks

- A trigger replacement runs on a table the audit and recovery tooling read; the owner's migration review must cover it.
- The in-process tests use SQLite, which has no trigger: PostgreSQL evidence is mandatory before merge.
- The synthetic restricted PDF fixture (`pdf_fixtures.pdf(encrypted=True)`) is not a real owner-password PDF; the recorded Mini case needs a real generated one (the poppler `pdfinfo` check in `pdf-worker/worker.py` reads `Encrypted: yes`).
