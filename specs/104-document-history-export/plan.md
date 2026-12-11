# Plan

Frontend for product code, backend unchanged. The existing history read already supplies authority, scope, ordering,
forgetting and audit-before-release (R2, R6), so it is reused and only pinned by tests.

1. `frontend/src/original-package.ts`: extract the stored-ZIP writer into `storedZip(entries)`; `originalPackage`
   uses it with identical output (Spec 103 tests stay green).
2. `frontend/src/history-export.ts`:
   - `collectHistory(row, csrf, signal)`: loops `api.history` (which already validates page shape, ordering, owner,
     scope and snapshot presence), applies the R4 checks and returns either a complete result or
     `{complete: false, reason}`. Server refusals propagate as `DocumentError` and discard everything.
   - `historyPackage(collected)`: builds the JSON and Markdown entries (R3, R5) and the ZIP.
3. `frontend/src/DocumentsPanel.tsx`: **Export document history** in the existing checksum-export section, creator
   only, same acknowledgement; shared readers get a one-line reason. A forgotten result reloads the library as the
   history view does. The page's hint text is corrected.
4. Tests:
   - vitest: JSON/Markdown content and order, no original bytes or identifiers, code-span/fence escaping,
     completeness cases (gap, changed revision, forgotten, missing snapshot, never-ending cursor), ZIP shape;
   - backend SQLite (`tests/test_documents.py`): the history route for wrong user, wrong scope, shared reader,
     revoked session, forgotten record, audit failure and a record across the page boundary;
   - extend `frontend/browser/documents-original.spec.ts` (already run by hosted CI): refusal on the second page
     and a changed revision produce no download;
   - extend `frontend/e2e/documents.spec.ts` (real stack; run by `scripts/test-containers.sh` in its default
     browser phase): revisions beyond one page made through the API, export from the UI, order and original
     references verified in Node, shared viewer has no action. Existing tests are extended, so the shared login
     budget and the container script are unchanged.
5. `docs/HISTORY_PORTABILITY.md`: describe the contract.

Migrations and grants: none. Status records are updated in the A6 step.
