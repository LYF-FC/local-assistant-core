# Convergence: spec 129

| Requirement | Evidence |
|---|---|
| R1, R3 to R6, R8 | `backend/tests/test_care_medicine_reader.py`; the earlier reader tests, of which only the one that pinned the dropped name changed |
| R2 | `frontend/src/care-review.test.ts`, `frontend/e2e/care-journal.spec.ts` |
| R7 | `test_names_of_the_same_medicine_compare_equal`, `test_the_same_medicine_under_another_name_still_asks_the_same_parent` |

The author ran the 424 reader tests and the policy checks locally. Journal, PostgreSQL, frontend and browser tests are proven only
by hosted CI on the pull request. The phrases and the word lists have the same author, so a reviewer should try their own.
