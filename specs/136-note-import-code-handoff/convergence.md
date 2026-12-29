# Convergence: spec 136 code-only handoff

Written after spec.md, plan.md and tasks.md, then checked against the code.

## Implemented

- `origin/main` `ffed623` merged into the importer head `28a35b7` on `work/gamma-private-import/a3-code-only-handoff` (merge commit, `--no-ff`). Six textual conflicts resolved by keeping both sides: `care_routes.py`, `mvp_leakage_inventory.py`, `CarePanel.tsx`, `care-api.test.ts`, `scripts/care-browser-fixtures.py`, Spec 121 `convergence.md`.
- One added line outside conflict resolution: `care_journal.export_journal` now includes `provenance` (public part only) in each exported revision. Main's test `test_the_export_is_one_download_that_equals_what_a_parent_can_read` failed on the merged tree without it.
- The `.docx` flow files (`care_docx.py`, `care_note.py`, `care_import.py`, `CareImport.tsx`) are not edited by this slice.
- No migration, grant, table, dependency or JSON adapter. Findings for A1 (migration/grants, recovery, erase) are in spec.md.

## Tested, at which level

- Backend, SQLite route and unit level, run here on the merged tree: `test_care_import.py`, `test_care_import_limits.py`, `test_care_note.py`, `test_care_docx.py`, `test_care_journal.py`, `test_care_export.py`, `test_binary_upload.py`, `test_mvp_leakage.py`: 247 tests, 1 failure (the export test above) before the fix. After the fix `test_care_export.py` alone was re-run: 14 passed. The other seven files were not re-run after the fix (the fix touches only the export).
- `ruff check` and `ruff format --check`: passed. `scripts/check_repository.py`, `scripts/test_ci_scope.py` and `make policy`: passed.
- Frontend: `npm test` 1537 passed (58 files); `npm run build` passed. The e2e folder is outside the type-check.
- `make check` as a whole did **not** complete: the full non-integration backend run was stopped by the background time limit at about 57% (no failure seen up to that point; the remaining 43% did not run). So the full backend suite on this head is unknown.

## Not run

- All PostgreSQL tests, including `test_care_import_postgres.py` and the 0057/0058 round trips.
- Browser tests: `care-import.spec.ts` and `care-journal.spec.ts` (both are switched on in `scripts/test-containers.sh`, lines 232 and 235); the export browser assertion in `care-browser-fixtures.py` after the merge.
- A test that imports a note and then exports it (provenance in the export).
- Restore rehearsal for imported entries; hosted CI.
- The receipts of A4 `t_1d9b8a2b` and A5 `t_089920ad`: not found, so not reused.

## What remains

A1: the audited synthetic base, the review of the merge and of the export line, and the owner decisions in spec.md (storage proposal now needing a revision after `0058`, Q5 erase, Q9 to Q20). Claude chat: the JSON adapter. PostgreSQL and browser runs. The status records are updated in the A6 step.
