# Convergence: spec 122 (provisional number)

Written after the implementation. Nothing here is an acceptance or a gate decision. PostgreSQL, browser, container and Compose tests were **not run** where this was authored (no PostgreSQL, Docker or browser here). Base `423f0ec5e4a498d6c11c9b73911c63f605a3326a`, expected head `c2032567890c43665b9e502f1f268092f7972dc7`, branch `work/remote-access/a3-oidc-local-pairing`. Spec, plan and tasks were written before the code and re-read against it: every behaviour in `spec.md` has a task (T1-T8) and a test (T9-T10), and plan steps 1-10 equal tasks T1-T15. Corrections made during that re-read: the downgrade guard wording, the missing journal on this base, and the access-log note were put back into `spec.md`.

## Implemented

- Settings, off by default, validated (`config.py`); redirect URI derived from `BUTLER_AUTH_ORIGIN`.
- Provider protocol (`oidc.py`): discovery, S256 PKCE, code exchange over the project's `httpx` (HTTPS, no redirects, bounded), ID token verification with `joserfc` (RS256/ES256 only). Authlib supplies PKCE and token generation. Neither deprecated Authlib module (`authlib.jose`, the httpx integration) is imported; a test reloads `app.oidc` with warnings as errors.
- Provisional migration `r122_oidc_pairing` on `0056_background_ocr_jobs`: five tables, partial unique indexes, checks, seal triggers, downgrade guard. Runtime-role grants in `runtime_role.py` (no INSERT/UPDATE on links, no UPDATE on browsers, no INSERT on enrolments, no DELETE/TRUNCATE). **Awaiting owner approval; applied nowhere.**
- Routes `/api/v1/auth/oidc/{login,callback,browser,enroll}`; sessions through the shared `identity.start_session` (refactored out of `login`, behaviour unchanged).
- Operator command `python -m app.oidc_admin` (enroll, pairings, confirm-link, revoke-link, browsers, approve-browser, revoke-browser).
- `docs/OIDC_ACCOUNT_LINKING.md`; existing migration-head pins moved to the new revision (six PostgreSQL modules, `test_calendar_schema.py`, two scripts); the authentication-route list in `test_mvp_leakage_inventory.py` gained the four new paths.

## Tested

| Level | What | Result |
|---|---|---|
| In-process (SQLite, fake provider, no socket) | `test_oidc_flow.py` 17, `test_oidc_protocol.py` 35 (18 token and 7 metadata failures, outage, key set, oversize, redirect, PKCE, post auth, no secret in audit/log, no deprecated module), `test_oidc_boundaries.py` 10 (default off on every route, password recovery, exact redirect, two parents on desktop and phone with shared update, private scopes, technical admin and `parents_child` denied, approval still required, CSRF, Origin, Host, plain HTTP, rate limit), `test_oidc_config.py` 22, `test_oidc_admin.py` 12 | passed |
| Offline SQL render | `test_oidc_migration.py` 5: migration renders up and down, matches model constraints and indexes, no grants in the migration | passed (syntax and shape only, no database) |
| Lint and policy | `ruff check`, `ruff format --check`, `check_repository.py`, `test_ci_scope.py`, the other policy scripts | passed |
| Frontend | `npm ci`, `npm test`, `npm run build` (no frontend change) | passed |
| Backend suite | `make check`, backend step | 3798 passed, 52 failed, 652 errors. The 51 failures and 652 errors are in `test_recovery_set_*` and one `test_calendar_fetch.py` test; this is the same set and count spec 118 recorded as macOS environmental, and none of them touches OIDC. I did not run them on the base commit, so "pre-existing" is an inference. The 52nd failure was mine (`test_mvp_leakage_inventory` pinned the authentication routes); fixed, and that file plus the leakage controls and calendar schema tests then passed (26). I did **not** re-run the whole suite afterwards, so `make check` as a whole did not finish green here. |
| Disposable PostgreSQL | `integration/test_oidc_postgres.py`, 15 tests (head and `alembic check`, exact grants, runtime role refused link/approval/enrolment/delete/truncate, every seal, single-use transaction, sign-in and denials on the restricted role, revocation after a restart, provider loss, feature off keeps data, audit without secrets, three races, downgrade refused with data, empty round trip) | **not run** (collected and skipped, 15 skipped, without `BUTLER_RUN_DB_TESTS=1`). Uses `ws` or `fresh_database` only. The six existing modules with moved head pins are likewise unrun. |
| Browser, Compose, host | none | **not implemented and not run.** No Compose override, fake provider container or Playwright spec exists, so `scripts/test-containers.sh` is unchanged and there is no recorded desktop or phone browser evidence. The sequence is exercised in-process with two cookie jars and different user agents. |

## Remains

- Owner decisions: migration, constraints, runtime grants, the unauthenticated write surface (pending browsers); open questions 1-10 in `spec.md`.
- A4 independent review; A5 execution of the PostgreSQL module and a browser phase with a fake provider behind TLS and recordings.
- Re-thread the revision against reconciled main (spec 121 uses 0057).
- Real provider facts (MFA, S256, claims, client auth method) are unverified.
- Declaring `joserfc` as a direct dependency needs `uv lock` (A1 maintenance command, not run); `joserfc` is imported through Authlib's own lock entry.
- Known limit: the `Strict` session cookie is not sent on the provider's cross-site redirect, so an older session in the same browser is not rotated at OIDC sign-in; it ends by expiry or idle.
- No sign-in button, no web operator page.
- Status records, the master, register, roadmap and generated views are updated in the A6 step.
