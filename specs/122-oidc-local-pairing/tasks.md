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

## Second slice (task `t_cea3092d`)

Written before the code of this slice; ticked after.

- [x] T17 `prior_session_hash` on the model, the provisional migration and the seal trigger; start-time capture; revocation in `open_session`.
- [x] T18 `log_redaction.py` and its installation.
- [x] T19 `GET /status`.
- [x] T20 Frontend: `oidc-api.ts`, `OidcSignIn.tsx`, `App.tsx`, styles, unit test.
- [x] T21 `oidc_ca_file` setting and client.
- [x] T22 `scripts/oidc-fake-provider.py`.
- [x] T23 Compose override and fixtures.
- [x] T24 `frontend/e2e/oidc-sign-in.spec.ts` (desktop and phone).
- [x] T25 `scripts/test-containers.sh` phase and default-off check; `scripts/test-ci-browser.sh` second certificate.
- [x] T26 Local tests: fake provider over loopback TLS, rotation, status, redaction, configuration.
- [x] T27 PostgreSQL tests: rotation on the restricted role; the two earlier failures corrected.
- [x] T28 Update `spec.md` and `docs/OIDC_ACCOUNT_LINKING.md`; cross-check spec, plan, tasks, code.
- [x] T29 `make check`, exact results; `convergence.md`.
- [ ] T30 Execute the browser phase and the PostgreSQL module: not possible where this was written (no Docker). Awaits hosted CI or A5.

## Hosted-CI fix slice (task `t_b9adac89`)

- [x] T31 Serve the two OIDC form pages with `Referrer-Policy: same-origin`; keep `no-referrer` elsewhere.
- [x] T32 Regression test `test_a_form_page_lets_the_browser_send_its_own_origin_on_the_post` (in-process; it checks the header, not a real browser).
- [x] T33 Raise the postgres job `timeout-minutes` to 45 in `.github/workflows/ci.yml`.
- [ ] T34 Run `oidc-sign-in.spec.ts` three times in a row and the PostgreSQL job: not possible here (no Docker or browser). Awaits hosted CI.

## Real-installation settings slice (task `t_3961fa49`)

- [x] T35 Failing tests at the starting commit: `test_oidc_redirect_origin.py`, `test_oidc_compose.py` (11 failed, 4 passed by design).
- [x] T36 `oidc_redirect_origin` setting, validation and `oidc_redirect_uri` fallback.
- [x] T37 `BUTLER_OIDC_*` in `infra/core/compose.yml` (`api` only), off by default, no values.
- [x] T38 `docs/OIDC_ACCOUNT_LINKING.md`, `.env.example`, `spec.md` (real network path not covered).
- [x] T39 `make check`; `convergence.md`.
- [ ] T40 Real network path, real provider, second origin, relay: not in this slice (WP-A, O2). Migration rename waits for PR #168.

## Sign-in limits, MFA record and pending approvals (task `t_6c20dcae`)

Written before the code; ticked after.

- [x] T41 Failing tests at the starting commit: `backend/tests/test_oidc_limits.py` (6 failed, 1 passed by design).
- [x] T42 O4: `limit_key()` and its use in `guarded()`.
- [x] T43 O5: `oidc._mfa`, `Identity` fields, `open_session` audit metadata.
- [x] T44 O6: `oidc_pairing.clear_pending()` and the `clear-pending` operator action.
- [x] T45 `docs/OIDC_ACCOUNT_LINKING.md`, `spec.md`, `plan.md`; cross-check.
- [x] T46 `make check`; `convergence.md`.
- [ ] T47 PostgreSQL run of `clear-pending` against the seal trigger (pending to revoked): not possible here (no Docker). Awaits hosted CI.
- [ ] T48 O7 browser expiry: owner decision, not implemented.

## Read-only provider check (task `t_e3b374cf`)

Written before the code; ticked after.

- [x] T49 Failing test at the starting commit: `backend/tests/test_oidc_provider_check.py` (11 failed or errored: the script does not exist).
- [x] T50 `scripts/oidc-provider-check.py` (seven points, no secrets, exit status).
- [x] T51 Mutation: nonce check forced to pass, one test fails; restored.
- [x] T52 Owner instruction in `docs/OIDC_ACCOUNT_LINKING.md`; `spec.md` section and open questions 17-19; `plan.md` steps 23-26.
- [x] T53 `make check`; `convergence.md`.
- [ ] T54 The owner's run against the real NAS: not done here, by design. Awaits the owner.

## Browser expiry after 180 days (task `t_94c9db94`; item O7)

Ticked after the work; plan and tasks were written after the code in this slice (see `plan.md`).

- [x] T55 Failing tests first: `backend/tests/test_oidc_expiry.py` (15 cases; the first run failed on the missing lifetime).
- [x] T56 `last_signin_at`, the shape check, the browser and session triggers in `r122_oidc_pairing.py`; model.
- [x] T57 Runtime grant `UPDATE (last_signin_at)` in `runtime_role.py`.
- [x] T58 `oidc_pairing`, `oidc_routes` and `oidc_admin` changes.
- [x] T59 `test_oidc_migration.py` (SQL shape, 180 days in both places, six grants); `integration/test_oidc_postgres.py` (grants, renewal, expiry, triggers).
- [x] T60 `spec.md` (question 5 answered, O7 section, questions 20-23), `plan.md` 27-32, `docs/OIDC_ACCOUNT_LINKING.md`.
- [ ] T61 PostgreSQL run of the new tests and of the migration: not possible here (no Docker). Awaits hosted CI.
- [ ] T62 Owner approval of the migration change, the new trigger and the new grant. Awaits the owner.
- T48 (O7 "not implemented") is superseded by T55-T60.

## Restart test diagnosis (task `t_1603d148`)

- [x] T63 `--no-deps` on both Compose calls in the restart test (not claimed as a fix).
- [x] T64 Snapshot helpers and the before/after comparison with `[restart-diagnosis]` output; failed-request URL without query.
- [x] T65 CSP of `/` read from `frontend/nginx.conf`; limiter test unchanged.
- [x] T66 Log test fails if `api`, `caddy` or `fake_idp` was recreated since the start of the run.
- [ ] T67 Hosted run of the browser phase to read the output: not possible here. Awaits hosted CI.
- [ ] T68 TypeScript check of the spec file: not run (the command needed an approval that was not given in this session).

## Sign-in status reply (task `t_c0daceb4`)

- [x] T69 `getOidcStatus` reads the reply on every path.
- [x] T70 Unit test in `oidc-api.test.ts` (body consumed on 404 and 500; fails on the old code by reading it, not run against the old code).
- [ ] T71 Hosted browser run showing `calendars.spec.ts:68` passes: not possible here. Awaits hosted CI.

## Placed after 0057, two database gaps closed (task `t_b8094221`)

- [x] T72 Merge main `ba3f598`, resolve nine head-pin conflicts, rename the revision to `0058_oidc_pairing` on `0057_care_journal`, update pins and tests.
- [x] T73 Gap (a) in the enrollment trigger.
- [x] T74 Gap (b) in the session trigger (ownership, revoked link, revoked session, share locks, immutable labels).
- [x] T75 Offline SQL assertions (`test_oidc_migration.py`), run.
- [x] T76 Negative PostgreSQL tests and two lock-race tests written (`test_oidc_postgres.py`).
- [ ] T77 Run T76 on a disposable PostgreSQL: not possible here (no PostgreSQL or Docker). Hosted CI runs the module; nothing is claimed until then.
- [ ] T78 Owner approval of the exact final head (owner condition 2): not obtainable here.
