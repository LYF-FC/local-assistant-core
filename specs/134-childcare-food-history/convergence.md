# Convergence: spec 134, slice A

| Requirement | Evidence |
|---|---|
| R1, R6 | `backend/tests/test_care_food_history.py` |
| R2, R3, R5 | `backend/tests/test_care_foods.py` |
| R4 | The wording in `CarePanel.tsx`; to be read by the reviewer |
| R7 | `test_care_food_history.py`, `test_care_foods.py` (bounded lists in `care-api.test.ts`) |
| R8 | `frontend/src/care-api.test.ts`, `frontend/e2e/care-journal.spec.ts` |

The author ran `test_care_foods.py` locally. Everything else runs only in hosted CI. No real family data; no gate is accepted.
