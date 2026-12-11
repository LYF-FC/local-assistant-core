# Convergence

Cross-check of spec.md, plan.md and tasks.md against the code. Reconciled against main `cf352ac`.

## Implemented

- R1: **Export document history** in the selected document's export section, creator only, behind the shared
  copy-limits acknowledgement (cleared after use). Other readers see a one-line reason and no button.
- R2: `frontend/src/history-export.ts` `collectHistory` reads every page through the existing `api.history`
  (`POST /documents/{id}/history`). No backend product code, route, migration or grant changed.
- R3, R5: `historyPackage` writes `<id>-history.zip` with `<id>-history.json` and `<id>-history.md`; revisions
  oldest first; each with the original's SHA-256 and generated download name, `included: false`. No actor/owner
  identifier, original bytes or export time. Markdown uses code spans and a fence longer than any backtick run.
- R4, R6: no file unless all pages were read, every page reports the open record's revision, revisions are exactly
  1…current, no snapshot is missing and the last carries the record's checksum; a thrown refusal discards earlier
  pages. A forgotten result reloads the library like the history view does.
- R7: `docs/HISTORY_PORTABILITY.md` has the contract.
- Spec 103's package builder now shares `storedZip`; its output is unchanged (its tests pass).

## Tested, by level

- Unit (vitest, run): the whole frontend suite passed (46 files, 1242 tests; 1232 before this slice). New:
  `history-export.test.ts` covers 27 revisions over two pages, order, original references, no identifiers or
  original payload, PDF extraction fields, inert Markdown, a gap, a change between pages, a short page, a last
  revision not matching the record, a never-ending cursor, a forgotten record and a refusal on the second page.
  Follow-up to the independent review: `history-export-incomplete.test.ts` replaces the API reader and checks that
  an active page with a null snapshot, and a cursor that disagrees with the item count, each save nothing. After it
  the frontend suite passed with 47 files and 1244 tests. These two tests were not mutation-checked (the checks they
  guard were not removed to see them fail).
  The ZIP is read back by the Spec 103 test-support reader; no system unzip tool was run.
- Frontend build (`tsc -b && vite build`): passed. The `e2e/` and `browser/` specs are not covered by it and were
  **not type-checked** (the one attempt needed approval that was not available).
- Backend SQLite (run, `tests/test_documents.py`, 38 passed): 27 revisions over two history pages in exact order
  with one audit event per page; wrong user, wrong scope, shared reader, revoked scope and audit failure return
  no title, source, checksum or file name; a forgotten document's history has no readable snapshot.
- ruff check and format, `make policy`: passed.
- `make check` as a whole did **not** pass on this machine: its backend step reported 51 failed and 652 errors
  (2910 passed), as in Spec 103's convergence. The first failure seen is the recovery-set fixture in
  `tests/test_recovery_staging.py` failing to generate its set (`assert status == 0`). The visible tail of the
  failure list was all recovery tests and the documents tests pass on their own; the full list of 51 was not
  inspected. Not diagnosed further and not repeated on the base commit. Because `make` stops at the backend step,
  the frontend and policy steps were run separately and passed.

## Written but not run here

- Mocked browser cases (`frontend/browser/documents-original.spec.ts`, already in the hosted CI file list):
  no download when the second page is refused, the record changed between pages, the document was forgotten, the
  scope is refused, or the history stops short.
- Real-stack browser cases (`frontend/e2e/documents.spec.ts`, run by `scripts/test-containers.sh` in its default
  browser phase; no script or workflow change was needed): 27 revisions (25 corrections and a replacement made
  through the API), export from the UI, requests `after=0` and `after=25`, order, operations, per-revision original
  references recomputed in Node, no original bytes or owner id in the ZIP; a forgotten document saves nothing; a
  shared viewer has no action. No new login was added.
- Disposable PostgreSQL: not run and not added; no database behaviour changed and no migration or grant is involved.
  Hosted CI on the exact head is still due.

## Remaining

- The open questions in spec.md (separate export audit event, shared readers, including originals, form, creator id).
- Independent review of the boundary and the complete/fail-closed behavior; hosted CI on the exact head.
- Status records, the master and generated views are updated in the A6 step.
