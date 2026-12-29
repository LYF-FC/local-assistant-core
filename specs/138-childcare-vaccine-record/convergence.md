# Convergence: spec 138

| Requirement | Evidence |
|---|---|
| R1, R4, R5, R7 | `backend/tests/test_care_vaccines.py` |
| R2 | `frontend/src/care-vaccines.test.ts`, `frontend/e2e/care-journal.spec.ts` |
| R3 | Wording in `CareVaccines.tsx`, to be read by the reviewer |
| R6 | `test_care_vaccines.py` (access, void, audit), `care-vaccines.test.ts` (one-line form), `scripts/care-browser-fixtures.py` |

PostgreSQL is reached only through the browser phase; no PostgreSQL test covers the new filter on its own. No gate is accepted.
