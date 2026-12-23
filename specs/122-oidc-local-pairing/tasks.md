# Tasks: spec 122 (provisional number)

`[x]` means the work was done; the test level is stated in `convergence.md`. Written before the code; ticked after.

- [x] T1 Settings and validator (`config.py`), redirect URI property.
- [x] T2 Provider protocol (`oidc.py`): discovery, authorization URL, exchange, ID token verification, fixed reason codes.
- [x] T3 Models and provisional migration `r122_oidc_pairing` (tables, partial uniques, checks, seal triggers, downgrade guard).
- [x] T4 Runtime-role grants (`runtime_role.py`), bounded as in spec.md.
- [x] T5 `identity.start_session` extracted; `login` unchanged in behaviour.
- [x] T6 State logic (`oidc_pairing.py`).
- [x] T7 Routes (`oidc_routes.py`) and registration in `main.py`; default-off 404.
- [x] T8 Operator command (`oidc_admin.py`).
- [x] T9 In-process tests: configuration, protocol failures, flow, admin, boundaries (scopes, childcare, CSRF, desktop and phone).
- [x] T10 PostgreSQL tests in `ws` only (written, not run).
- [x] T11 Existing migration-head references moved to `r122_oidc_pairing`.
- [x] T12 `docs/OIDC_ACCOUNT_LINKING.md`.
- [x] T13 Cross-check spec, plan, tasks, code, tests.
- [x] T14 `make check` and the exact results.
- [x] T15 `convergence.md`.
- [ ] T16 Hosted CI of the PostgreSQL module and any browser recording: not possible here; not done.
