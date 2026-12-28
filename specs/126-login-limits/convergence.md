# Convergence: spec 126

| Requirement | Evidence |
|---|---|
| R1, R2, R3, R4, R5 | `backend/tests/test_login_limits.py`, `backend/tests/test_identity.py` |
| R3 (page) | `frontend/src/api.test.ts` |
| R6 | `test_strangers_cannot_slow_an_approved_browser…`, `test_an_unapproved_or_invented_browser_cookie…` |
| R7 | `test_parallel_wrong_passwords_share_the_free_failures`, `test_parallel_failures_stop_exactly_at_the_address_limit` (real PostgreSQL) |
| R8 | `test_the_operator_can_unlock_one_account` |

The author could run only lint and policy checks locally. All test evidence comes from hosted CI on the pull request.
Remaining: independent review, and a check on the family installation. No gate is accepted.
