# Plan

Frontend only for product code. The existing original read already supplies the authority, freshness, audit and
digest verification the slice needs (R3, R6), so the backend is unchanged and is only pinned by tests.

1. `frontend/src/original-package.ts`: build the two-entry stored ZIP (R4, R5). Fixed 1980-01-01 entry timestamp, no
   extra fields or comments. No new dependency.
2. `frontend/src/documents-api.ts`: no change; `original()` already rejects a digest mismatch and an aborted view.
3. `frontend/src/DocumentsPanel.tsx`: a "Checksum export" section in the selected document, reusing the panel's
   acknowledgement, abort and denial handling (R1, R2).
4. Tests:
   - vitest: ZIP structure, byte preservation, manifest line, no metadata;
   - backend SQLite: refusal cases of the original read for wrong user, wrong scope, stale revision, missing stored
     bytes, forgotten document and failed audit, with no bytes released;
   - `frontend/browser/documents-original.spec.ts` (mocked API, run by hosted CI): refusal and digest mismatch give no
     download;
   - `frontend/e2e/documents.spec.ts` (real stack, run by `scripts/test-containers.sh` in its default phase): upload,
     export from the UI, recompute the checksum in Node and compare bytes; shared viewer export. Existing tests are
     extended so the shared login budget is unchanged.
5. `docs/HISTORY_PORTABILITY.md`: describe the contract.

Status records are updated in the A6 step.
