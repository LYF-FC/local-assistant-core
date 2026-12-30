# Convergence: spec 130

| Requirement | Evidence |
|---|---|
| R1, R2, R4, R5 | The both-parents tests in `backend/tests/test_care_journal.py` |
| R3, R6 | The same, and "a repeated medicine asks both parents" in `frontend/e2e/care-journal.spec.ts` |

One earlier test changed on purpose: it pinned the 30 minutes for the other parent's medicine, which the owner has now changed.
The author could run only lint, policy checks and the reader tests locally. The rest is proven by hosted CI on the pull request.
