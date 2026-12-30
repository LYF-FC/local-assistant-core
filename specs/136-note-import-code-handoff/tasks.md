# Tasks: spec 136 code-only handoff

- [x] T1 Pin the importer commit, its parents and `origin/main` (R1).
- [x] T2 List the overlap between the importer-only diff and main (spec.md, findings).
- [x] T3 Merge `origin/main` and resolve the six conflicts keeping both sides (R1, R2).
- [x] T4 Check the merged files for meaning clashes; confirm no migration, grant or dependency was added (R3).
- [~] T5 Run `make check`: partly done (full backend run stopped at about 57%; targeted care tests, ruff, frontend and policy ran). See convergence.md.
- [x] T6 Write spec.md, plan.md, tasks.md, convergence.md.
- [x] T8 Correction (t_dd652d94): merge `8f0cc43` into `3828fd8`, resolve four conflicts, update this folder. Validation in convergence.md.
- [x] T9 Reconciliation (t_a99a61b5): merge `3c00c98` into `6abe135`, resolve two conflicts, fix the `CareImport.tsx` end-of-file blank line. Validation in convergence.md.
- [x] T10 Hardening (t_73e25c22): defusedxml in `care_docx.py`, dependency declared, two tests added. Validation in convergence.md.
- [ ] T7 Not done here, by the brief: JSON adapter (R5), push, hosted CI, PostgreSQL and browser runs, import.

# Slice B

- [x] B1 Server, with SQLite and PostgreSQL tests.
- [x] B2 Screen, with unit and browser tests.
- [ ] B3 Hosted checks on the exact head.
- [ ] B4 Independent review by a different model family.
- [ ] B5 Owner approval to merge.
- [ ] B6 Owner: real import, only after the sign-in check, one restored backup and a fresh backup.
