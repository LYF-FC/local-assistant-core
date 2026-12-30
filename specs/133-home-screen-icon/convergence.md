# Convergence: spec 133

| Requirement | Evidence |
|---|---|
| R1, R2 | `frontend/e2e/home-screen.spec.ts` (real web container and proxy) |
| R3 | `backend/tests/test_oidc_pages.py`; `frontend/e2e/oidc-sign-in.spec.ts` (approval request, back, check again) |
| R4 | The existing sign-in, session and revocation suites, otherwise unchanged |
| R5 | `home-screen.spec.ts`: no service worker is registered |

The browser and container tests run only in hosted CI.

Not proven: anything on a real phone, above all the sign-in from the icon. No gate is accepted.
