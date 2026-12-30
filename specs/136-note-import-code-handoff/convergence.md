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

## Correction pass (t_dd652d94): pinned base `8f0cc43` merged

Written after the spec, plan and tasks were amended, then checked against the code.

### Implemented

- `8f0cc43eab2e371ae98a5d9de4efccc623eaece9` (PR #192) merged `--no-ff` into `3828fd8` in the same worktree. The first pass had merged `ffed623`, which is an ancestor of the pinned base but not the base. Parents of the new merge commit: `3828fd8` and `8f0cc43`.
- Four textual conflicts resolved: `care_journal.py` (main's medicine window kept; the importer's `any_actor` kept for the first window; the importer's `mine` list and `seen` set removed because main's rule replaces them), `CarePanel.tsx`, `care-api.test.ts`, `styles.css` (both sides' lines kept).
- `.docx` flow files not edited. No migration, grant, table, dependency, JSON adapter or private data.

### Tested, at which level

- `make check` as a whole did not finish: the background run was stopped by the time limit with no output. Its parts were run separately instead.
- `ruff check` and `ruff format --check` (backend, pdf-worker): passed.
- Backend SQLite unit and route level, 12 files (`test_care_import`, `_import_limits`, `_note`, `_docx`, `_journal`, `_export`, `test_binary_upload`, `test_mvp_leakage`, `test_care_foods`, `_food_history`, `_medicine_reader`, `_proposals`): 512 passed.
- Frontend: `npm test` 1550 passed (59 files); `npm run build` passed.
- `scripts/check_repository.py`: passed.

### Not run

- The rest of the non-integration backend suite (files outside the 12 above). All PostgreSQL tests. All browser tests (`care-import.spec.ts`, `care-journal.spec.ts` stay switched on in `scripts/test-containers.sh`; not run here). Hosted CI. No test imports a note and then reads it back through main's new medicine rule or exports it.

### What remains

A1: review of the merge, in particular the medicine window (no importer test for a repeated medicine across both parents was added). The owner decisions in spec.md are unchanged. The status records are updated in the A6 step.

## Reconciliation pass (t_a99a61b5): pinned base `3c00c98` (PR #193) merged

Written after the spec, plan and tasks were amended, then checked against the code.

### Implemented

- `3c00c98e17408a6c65a85a2841f3f061595a1795` (PR #193, vaccine record, Spec 138) merged `--no-ff` into `6abe135`. Its first parent is `8f0cc43`, the earlier pinned base. Parents of the new merge commit: `6abe135` and `3c00c98`.
- Two textual conflicts resolved by keeping both sides. `CarePanel.tsx` history line: `describeValues(r.values, true)` from main plus the importer's "imported from note, line N". `scripts/care-browser-fixtures.py` audit markers: the union of both lists.
- `CareImport.tsx`: the blank line at the end of the file removed (`git diff --cached --check` clean).
- No migration, grant, table, dependency, JSON adapter or private data. `scripts/test-containers.sh` is unchanged and still runs `care-journal.spec.ts` and `care-import.spec.ts`.

### Tested, at which level

- `make check` as a whole did not finish: it was stopped at its time limit at about 58% of the backend run (in `test_operations_recovery_status.py`), with no failure shown before that. Its parts were run separately.
- `ruff check` and `ruff format --check`: passed (inside the `make check` run).
- Backend SQLite unit and route level, 13 files (`test_care_vaccines`, `_import`, `_import_limits`, `_note`, `_docx`, `_journal`, `_export`, `test_binary_upload`, `test_mvp_leakage`, `test_care_foods`, `_food_history`, `_medicine_reader`, `_proposals`): 524 passed.
- Frontend `npm test`: 1555 passed (60 files). `npm run build`: passed (chunk-size warning only).
- `scripts/check_repository.py`: passed. `scripts/care-browser-fixtures.py` byte-compiles; it only runs in the browser container.
- `bandit -r app ../pdf-worker -q`: exit 1 on two findings in `app/care_docx.py` (B405 low, B314 medium: the stdlib XML parser in the importer's `.docx` reader). The file is unchanged by this pass, so the finding comes from the importer, not the merge. Not fixed here (R2); for A1 to decide.

### Not run

- The rest of the non-integration backend suite (outside the 13 files and the first 58%). All PostgreSQL tests. All browser tests, including the merged fixtures. Hosted CI. No test imports a note and then records or reads a vaccine, or exports an imported entry.

### What remains

A1: review of the merge; the bandit finding in `care_docx.py`; the owner decisions in spec.md (unchanged). The status records are updated in the A6 step.

## Hardening pass (t_73e25c22): DOCX XML parser

Written after the spec, plan and tasks were amended, then checked against the code.

### Implemented

- `app/care_docx.py`: `xml.etree.ElementTree` replaced by `defusedxml.ElementTree.fromstring` (DTD, entities and external references forbidden). A `DefusedXmlException` becomes `unsafe_document`; `ParseError`/`ValueError` stay `not_docx`. The `<!DOCTYPE`/`<!ENTITY` byte check, all byte/entry/paragraph bounds and the other codes are unchanged.
- `backend/pyproject.toml` and `backend/uv.lock`: `defusedxml` declared as a runtime dependency (already locked, 0.7.1, with hashes). The lock was edited by hand; `uv run --locked --offline` accepted it. `uv lock --check` was not run (it needed an approval).
- `tests/test_care_docx.py`: two new tests (a UTF-16 DOCTYPE/ENTITY that the byte check does not see is refused as `unsafe_document`; two malformed XML inputs give `not_docx`).
- No change to the JSON adapter, migrations, grants, routes, frontend or data.

### Tested, at which level

- `uv run --locked bandit -r app ../pdf-worker -q`: no output, no findings (B405 and B314 gone).
- `ruff check .` and `ruff format --check .` (backend): the check passed, the format check flagged one line in `care_docx.py`, which was then formatted.
- SQLite unit and route level: `test_care_docx`, `_note`, `_import`, `_import_limits`, `_export`, `test_mvp_leakage`: 139 passed. In this sandbox the route tests error with a socket blocked by `pytest-socket` (it also hit `test_care_export.py`, which this change does not touch), so they were run with `--force-enable-socket`; no network is used.

### Not run

- The rest of the backend suite, all PostgreSQL tests, all browser tests, a container image build, hosted CI. Fixtures are synthetic; no real Word-produced document was tried. Other hostile shapes (very deep nesting, many attributes) were not tried; the size and paragraph bounds still apply.

### What remains

A1: review of the dependency declaration and the hand-edited lock lines. The status records are updated in the A6 step.
