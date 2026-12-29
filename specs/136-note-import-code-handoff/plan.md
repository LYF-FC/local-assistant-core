# Plan: spec 136 code-only handoff

1. Pin identities: importer commit `28a35b7`, its parents, the pinned base `8f0cc43` (R1). A first pass merged `ffed623`; the correction pass merges `8f0cc43` into `3828fd8` in the same worktree.
2. Compare the importer-only diff `ba3f598..28a35b7` with `ba3f598..origin/main`; the file lists and `git merge-tree` give the overlap.
3. Merge the pinned base (`8f0cc43`; first pass `ffed623`) into `work/gamma-private-import/a3-code-only-handoff` with `--no-ff`. Resolve each conflict by keeping both sides' lines; touch no importer logic (R2).
4. Read the merged files where both sides edited without a textual conflict (`care_journal.py`, `care_routes.py` helpers, `test-containers.sh`) for meaning clashes; check that the export does not read snapshot provenance.
5. Run `make check` (backend ruff and non-integration pytest, frontend `npm test` and build, policy scripts).
6. Write the findings for A1 (migration/grants, recovery, erase) in spec.md; write convergence.md with what ran at which level and what did not.

7. Reconciliation pass (t_a99a61b5): merge `3c00c98` (PR #193) into `6abe135` with `--no-ff`; resolve the `CarePanel.tsx` history line and the `care-browser-fixtures.py` marker list by keeping both sides; remove the blank line at the end of `CareImport.tsx`; rerun `make check`. Checks of unchanged behaviour from the earlier passes are not repeated beyond what `make check` covers.

8. Hardening pass (t_73e25c22): replace `xml.etree` in `care_docx.py` with `defusedxml.ElementTree` (forbid DTD, entities, external); keep the byte pre-check and all bounds; map defusedxml refusals to `unsafe_document`; declare `defusedxml` in `pyproject.toml` and `uv.lock` (already locked); add two tests (UTF-16 DOCTYPE, malformed XML); run bandit, ruff and the docx/import tests.

Rollback: discard the branch; the importer branch and main are unchanged.
Data: synthetic only. No migration, grant or network use. The hardening pass declares one already-locked dependency (`defusedxml`).

# Slice B

- `backend/app/care_reviewed.py`: check and save one batch; `care_types.py`: its request; `care_routes.py`: two routes.
- `backend/app/care_journal.py`: the duplicate question can skip entries of a reviewed file.
- `frontend/src/care-reviewed.ts`, `CareReviewedImport.tsx`: reading, batches, questions, progress; opened from `CareImport.tsx`.
- `infra/core/Caddyfile`: the two routes join the import request bound.

Rollback: revert the code. Entries already imported are ordinary journal entries and stay readable.
