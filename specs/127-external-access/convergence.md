# Convergence: spec 127

| Requirement | Evidence |
|---|---|
| R1, R2 | Existing container phases run without the override; `check_repository.py` |
| R3, R4 | `scripts/external-access-stack.py` (container phase) |
| R5, R6 | `backend/tests/test_external_access.py`, `frontend/src/oidc-api.test.ts`, `frontend/browser/sign-in-options.spec.ts` (real browser, mocked API), container phase |
| R7 | `backend/tests/test_provider_relay.py`, container phase (full link and sign-in through the relay; no direct route) |
| R8 | `scripts/test_external_access_config.py`, `test_external_access.py`, `test_provider_relay.py` |
| R9 | `scripts/check_repository.py` |

The author ran the relay tests, the settings check, the policy checks and the merged Compose configuration locally. Everything
else is proven only by hosted CI on the pull request.

Not proven: a real Synology (its header values, TLS and `Host` behaviour), Docker Desktop publishing on a home network address,
and a real phone. No gate is accepted.
