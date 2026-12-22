# Plan: spec 120 (provisional number)

Written before the code. Each step names what it touches.

1. **Limits.** `backend/app/upload_limits.py` gets the background OCR constants. `pdf-worker/worker.py` repeats the page and deadline numbers; a test compares them.
2. **Parser (native, separately reviewed).** `pdf-worker/guard.c`: `render1`..`render12`. `pdf-worker/worker.py`: `OCR2` prefix and `extract(..., max_pages, seconds)` with defaults equal to today's values, so `OCR1` behaves identically. `backend/app/pdf_ingestion.py`: `extract(..., background=True)` sends `OCR2`, accepts up to 12 pages for that mode only and waits 130 seconds; the synchronous cap stays 2.
3. **Gate.** `backend/app/config.py`: `ocr_background_enabled`, a validator allowing it only in development and test.
4. **Schema.** `backend/alembic/versions/0056_background_ocr_jobs.py`, an `OcrJob` model in `models.py` (matching, for `alembic check`), grants in `runtime_role.py`. The description and the open approval are in spec.md.
5. **Logic.** `backend/app/ocr_jobs.py`: `submit`, `status`, `retry` (API side) and `claim`, `reap`, `process`, `apply` (worker side). It reuses `lock_owner` of the notification worker and `documents.snapshot/audit/quota` so the recorded result is the one the synchronous extraction records. The worker CLI (`--once|--loop`) is `python -m app.ocr_jobs`, in the same module so the claim, fence and apply code and its tests sit together. Three routes in `document_routes.py`. `documents.operate` is not edited.
6. **Frontend.** Client and parsers in `documents-api.ts`, a small `OcrJobsPanel.tsx` mounted in `DocumentsPanel.tsx` for owned PDFs, vitest.
7. **Stack and evidence.** `infra/core/ocr-background.override.yml` (worker service under a profile, flag on the api), `scripts/ocr-background-cases.py` (synthetic scans), browser spec, a phase in `scripts/test-containers.sh`, `scripts/ocr-candidate-evidence.py`.
8. **Tests.** In-process `backend/tests/test_ocr_jobs.py` (fake parser); head references; PostgreSQL `backend/tests/integration/test_ocr_jobs_postgres.py` (written, not run here).
9. **Docs.** `docs/PDF_OCR.md` candidate section. Master, decision log, register and generated views are updated in the A6 step.
10. **Check.** `make check`; read spec, plan, tasks and code against each other; `convergence.md`.

## Decisions and why

- A separate table with its own seal, as approved, modelled on the filing worker: claim committed first, a row-revision fence applied inside the locking read, rechecks under the lock order owner, document, job.
- The job holds no content-derived value (no hash, no text). A revision number identifies the exact source, so forgetting leaves nothing in a job to scrub.
- The result is written through the same steps as the synchronous extraction, so history, review reset, audit and quota behave identically.
- Concurrency 1: an advisory transaction lock serializes claims on PostgreSQL; on SQLite (tests) there is one writer. The queue depth is counted under the same lock at submit.
- Backoff after `unavailable`: 30 seconds times the attempt number.
