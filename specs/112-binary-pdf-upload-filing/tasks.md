# Tasks: spec 112

- [x] T1 `upload_limits.py`; `pdf_ingestion`, `folder_destination` and `worker.py` constants; worker/API equality test.
- [x] T2 `documents.create(original=...)`, `UploadMeta`, request hash, quota 64 MiB; `original` 413 for large; `original_download` operation.
- [x] T3 `POST /upload` route: probe, header checks, bounded read, concurrency counter, digest, header check, create; fixed audited refusals.
- [x] T4 `POST /{id}/original/download` route and headers.
- [x] T5 Migration `0053_pdf_upload_limits` (draft, awaits owner approval) and model constraints; head references.
- [x] T6 Caddyfile dedicated route; Caddyfile policy test.
- [x] T7 Frontend API, panel and strings; unit tests.
- [x] T8 Synthetic generators (`large_pdf`, worker cases).
- [x] T9 Backend SQLite tests (upload, refusals, authority, replay, quota, download, compatibility, filing bound).
- [x] T10 PostgreSQL tests (written, NOT RUN): migration in `ws`, constraint positives and negatives, filing worker at 3 MiB.
- [x] T11 Browser test (written, NOT RUN); enabled in `scripts/test-containers.sh`.
- [x] T12 `make check`; fix what this change broke.
- [x] T13 `convergence.md` with real results, gaps and not-run list.

## Analysis (spec against plan against tasks)

Every behaviour in spec.md has a plan item and a task: limits (plan 1, T1), upload (plan 2 and 3, T2 and T3), download (plan 3, T4), parser (plan 4, T1), filing (plan 5, T1 and T9), the two CHECK constraints (plan 6, T5), the proxy (plan 7, T6), the browser (plan 8, T7 and T11), synthetic data (plan 9, T8) and tests (plan 10, T9 to T11). The two constraints named in spec.md are the two in T5. The open questions in spec.md are decided by no task: pages stay 12, the migration stays a draft, and the quota and the 8 MiB bound are constants that change without a schema change. One finding from this check: spec.md first said the quota held four maximum revisions; the arithmetic (a maximum original and its review revision are 16 MiB) gave 64 MiB and three documents, and the spec was corrected before the code relied on it. A second: the route inventory of the whole-MVP leakage suite must classify the two new routes, so T9 includes that.
