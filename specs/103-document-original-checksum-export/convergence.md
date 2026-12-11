# Convergence

Cross-check of spec.md, plan.md and tasks.md against the code.

## Implemented

- R1, R2: "Export original with checksum" in the selected document, current revision, own checkbox whose state is
  shared with the panel's other copy-limits checkboxes.
- R3: reuses `POST /api/v1/documents/{id}/original`. No backend product code, migration or grant changed.
- R4, R5: `frontend/src/original-package.ts` writes the two-entry stored ZIP under generated names.
- R6: refusals come from the existing read; the browser's existing digest check rejects mismatched bytes.
- `docs/HISTORY_PORTABILITY.md` describes the contract.

## Tested, by level

- Unit (vitest, run, 1232 passed in the whole frontend suite): ZIP entries, bytes, manifest line, determinism, CRC-32.
  The ZIP is read back by a test-support reader written for this slice; no check with a system unzip tool was run.
- Frontend build (`tsc -b && vite build`): passed. The `e2e/` and `browser/` specs were not type-checked.
- Backend SQLite (run, `tests/test_documents.py` 31 passed): wrong user, wrong scope, stale revision, missing version,
  forgotten document and failed audit release no bytes, digest or filename. "Missing original" is a removed version
  row; a database constraint forbids an active version with null bytes.
- ruff check and format: passed. `make policy`: passed.
- `make check` as a whole did **not** pass on this machine: its backend step reported 51 failed and 652 errors, in
  `tests/test_recovery_set_*`, `tests/test_recovery_staging.py` and one test in `tests/test_calendar_fetch.py`, with
  2903 passed. This slice changes no backend application code. The cause was not diagnosed and the same run was not
  repeated on the base commit.

## Earlier evidence and checks still due

- Mocked browser cases (`frontend/browser/documents-original.spec.ts`; listed in `.github/workflows/ci.yml`): no
  download on digest mismatch, 503, 404, 410 or 403.
- Real-stack browser cases (`frontend/e2e/documents.spec.ts`; run by `scripts/test-containers.sh` in the default
  browser phase, no opt-in flag): owner and shared-viewer export with the checksum recomputed in Node, names absent
  from the package, private original refused to the viewer. No new login was added.
- A5 recorded a passing disposable PostgreSQL suite at `de7d82c`. Existing tests cover audit failure, expiry and revision recheck for the original read. The revised head needs its own validation.

## Remaining

- The open questions in spec.md.
- Independent review of permissions and failure behaviour; hosted CI on the exact head.
- Full history export (MVP follow-up).
- Status records are updated in the A6 step.
