# Convergence: spec 122 (provisional number)

Written after the implementation. Nothing here is an acceptance or a gate decision. The migration and its runtime-role grants are the author's proposal and **await owner approval**; the migration is applied nowhere outside disposable test databases, and any real rollout is pending.

Two slices are recorded: the first (head `88d1c22a13516d17648d456f95effcf58c6e57fb`, base `423f0ec5e4a498d6c11c9b73911c63f605a3326a`) and the second (task `t_cea3092d`, from head `2ec81df34187736d30ce83b6407b3933e697d61f` on `work/remote-access/a3-oidc-local-pairing`). **No PostgreSQL, Docker or browser was available where the second slice was written**, so the browser phase and the PostgreSQL module were written and read against the code but **not run**.

Spec, plan and tasks were written before the code of each slice and re-read against it: every behaviour in `spec.md` has a task and a test, plan steps 1-10 equal tasks T1-T15, plan steps 11-18 equal tasks T17-T29. Corrections made during the second re-read: the spec's statements about the access log, `joserfc`, the sign-in button and the browser phase were out of date and were rewritten; the PostgreSQL module's header claimed it was never run, which the earlier harness receipt contradicts, and was reworded.

## Implemented

First slice (unchanged unless noted):

- Settings, off by default, validated (`config.py`); redirect URI derived from `BUTLER_AUTH_ORIGIN`.
- Provider protocol (`oidc.py`): discovery, S256 PKCE, code exchange over the project's `httpx`, ID token verification with `joserfc` (RS256/ES256), no deprecated Authlib module.
- Provisional migration `r122_oidc_pairing` on `0056_background_ocr_jobs`: five tables, partial unique indexes, checks, seal triggers, downgrade guard; runtime-role grants in `runtime_role.py`. Awaiting owner approval.
- Routes `/api/v1/auth/oidc/{login,callback,browser,enroll}`; sessions through the shared `identity.start_session`; operator command `python -m app.oidc_admin`; `docs/OIDC_ACCOUNT_LINKING.md`.

Second slice:

- **Sign-in screen** (`OidcSignIn.tsx`, `oidc-api.ts`, `App.tsx`, styles): a "Household provider" section under the unchanged password form, shown only when `GET /api/v1/auth/oidc/status` answers `enabled`. Plain links for sign-in, approval request and account linking; stacked, full width, 44 px tall on a narrow screen. Nothing is stored in the page.
- **`GET /status`**: feature on and this browser's own device state; 404 while off; its own rate-limit key; no cookie.
- **Older sessions across the callback**: `oidc_transactions.prior_session_hash` (provisional migration edited in place, seal trigger updated, no new privilege). A successful callback revokes the session held at the start, the session of a cookie that did reach the callback, and every earlier session of the same approved browser, in the same transaction as the new session. A refused callback revokes nothing.
- **Access logs**: `log_redaction.py` filter on `uvicorn.access`; `/api/v1/auth/` targets are logged as path plus `?[redacted]`.
- **`BUTLER_OIDC_CA_FILE`** (development and test only) so the disposable API trusts exactly the fake provider's throwaway authority.
- **Fake provider and stack**: `scripts/oidc-fake-provider.py`, `infra/core/oidc-fake-provider.override.yml`, `scripts/oidc-browser-fixtures.py`.
- **Browser phase**: `frontend/e2e/oidc-sign-in.spec.ts` (desktop, Pixel 7 phone, serial). **Switched on** in `scripts/test-containers.sh` (inside the `BUTLER_BROWSER_TESTS=1` block, so hosted CI runs it), after a default-off check of all five routes on the main stack. `scripts/test-ci-browser.sh` imports and afterwards removes the fake provider's public certificate.
- PostgreSQL module: rotation on the restricted role added; two failures reported by the earlier harness run are corrected (see below).

## Tested

| Level | What | Result |
|---|---|---|
| In-process (SQLite, mock transport) | first-slice suites (`test_oidc_flow`, `_protocol`, `_boundaries`, `_config`, `_admin`) plus second-slice `test_oidc_rotation.py` (20: held session ended across the callback with the cookie absent, other account's session ended not inherited, shared-site case, failed and unlinked callbacks keep the old session, replay revokes nothing, earlier same-browser sessions end, another browser untouched, only a hash stored, oversize cookie ignored, status route off/on/own-state/host, redaction of four targets and pass-through of others, malformed record) and the two new config tests | passed (see the `make check` row for the whole suite) |
| Loopback TLS, real back channel | `test_oidc_fake_provider.py` (9): the fake provider script served over TLS with a throwaway authority; the application's own discovery, exchange and verification (no mock transport) sign in through it; stranger, wrong nonce, wrong audience, expired token and declined sign-in grant nothing with the right audit reason; the fake checks secret, single-use code and PKCE verifier and refuses a foreign redirect or missing challenge; an unknown authority is refused with 503 | passed |
| Frontend unit | `oidc-api.test.ts` (2); whole `npm test` 55 files, 1471 tests; `npm run build` including `tsc -b` (the spec file was type-checked once by temporarily adding it to `tsconfig.node.json`, then removed) | passed |
| Lint and policy | `ruff check`, `ruff format --check`, `check_repository.py`, `test_ci_scope.py`, the other policy scripts | see the `make check` row |
| `make check` | `make check` on the final tree (before the last documentation edits): `ruff` passed; backend step **exited 2** with 3830 passed, 51 failed, 652 errors, 1493 deselected. Every failing or erroring test is in `test_recovery_set_*`, `test_recovery_staging.py` or one `test_calendar_fetch.py` test: the same files and counts the earlier receipt and the harness's Mac baseline list; I did not run them on the base commit, so "pre-existing" is an inference. Because `make` stops at the backend step, I ran the remaining steps separately: `make frontend` passed (55 files, 1471 tests, build) and `make policy` passed (repository policy, CI scope tests, the other policy scripts). An earlier subset run caught one failure of mine (the authentication route list in `test_mvp_leakage_inventory.py` needed `/status`); fixed and re-run green. | not green as one command; see left |
| Disposable PostgreSQL | `integration/test_oidc_postgres.py`, now 16 tests, `ws`/`fresh_database` only | **not run** (collected and skipped without `BUTLER_RUN_DB_TESTS=1`). The earlier harness receipt (`claude-a3-t_bdc97bd7.blocked.json`, head `88d1c22`) recorded 2 failures in this module: `test_one_subject_pending_for_two_accounts_can_be_linked_only_once` sorted its outcomes alphabetically and indexed them the wrong way round (a test bug, corrected, reasoning only); `test_the_seals_hold_even_for_the_owner_connection` failed with output I could not see. My **unverified** diagnosis: `TRUNCATE` on a table referenced by a foreign key is refused by PostgreSQL before the `BEFORE TRUNCATE` trigger runs, with a message the test's pattern did not accept; I widened the pattern and added `TRUNCATE ... CASCADE` cases that do reach the seal. If that was not the cause the test still fails. |
| Browser phase (desktop and phone, fake provider, containers, recordings) | `oidc-sign-in.spec.ts` | **not run**; only parsed and compiled by `tsc -b`. It is switched on for hosted CI. A skipped or red hosted run is the only evidence there will be. |
| Compose override, fake provider container, `test-containers.sh` changes | | **not run**. `bash -n` was not allowed in this environment, so the shell edits were read, not syntax-checked. |
| Host rehearsal (proxy authentication, public certificate, upstream certificate, bad upstream certificate) | | not in this slice, not run |

## Remains

- Owner decisions: migration (now including `prior_session_hash`), constraints, runtime grants, the unauthenticated write surface (pending browsers) and read (`/status`); open questions 1-13 in `spec.md`.
- Execute the PostgreSQL module and the browser phase (hosted CI or A5), then A4 independent review of the code and the artifacts.
- Unverified assumptions inside the browser phase that only a run can settle: the API container resolving the network alias `idp.localhost`; Chromium resolving `idp.localhost` to loopback and trusting the imported certificate; the exact accessible names and page texts the spec relies on; `docker compose pause` making the back channel time out within the five-second limit; the volume ownership trick (`/var/lib/butler-synthetic-filing` is an image directory owned by the application user).
- Re-thread the revision against reconciled main (spec 121 uses 0057).
- Real provider facts (MFA, S256, claims, client auth method, private authority) are unverified.
- Reverse-proxy access logs on a real host must also exclude the callback query: not covered here.
- No web operator page.
- Status records, the master, register, roadmap and generated views are updated in the A6 step.

## Hosted-CI fix slice (task `t_b9adac89`, from head `0c07e9f3`)

Hosted run 51559151696 failed in two places; the log facts below come from the task card, not from logs I read.

**Implemented**

- Browser failure, real cause found by reading the code, not by running it: the API sends `Referrer-Policy: no-referrer` on every response, so Chromium posts `Origin: null` from the same-origin approval form; `request_guard` requires the exact origin and answered "Access denied", so "Approval requested" never appeared. Fix: `oidc_routes.page(..., form=True)` serves the two form pages (`/browser`, `/enroll`) with `same-origin`; `main.py` uses `setdefault` so that survives. The guard, the test and its assertions are unchanged. The `/enroll` form had the same defect and would have failed the next test.
- Postgres job: decision is to **raise `timeout-minutes` from 30 to 45** (`ci.yml`; the pin in `scripts/test_ci_scope.py` updated to match). Integration took 27m33s of the 30; splitting the job or shortening the suite was not measurable here. The restore step has never completed on hosted CI, so its duration is unknown; 45 is a margin, not a measurement.

**Tested**

| Level | What | Result |
|---|---|---|
| In-process | `test_oidc_boundaries.py` incl. new `test_a_form_page_lets_the_browser_send_its_own_origin_on_the_post` (header only, not a real browser) | 12 passed |
| `make check` | ruff passed; backend step **exit 2**: 3832 passed, 51 failed, 652 errors, 1493 deselected | the 51/652 counts equal the earlier slice's baseline (3830 passed, +2 are my new test cases); I did not list the failing files this time nor run the base commit, so "same failures as before" is an inference from the counts |
| `make frontend policy` | frontend tests and build, repository policy, CI scope tests (after the pin edit; it failed once on the old pin) | passed |
| Browser phase, 15 tests, three consecutive runs | `oidc-sign-in.spec.ts` | **not run** (no Docker or browser here); determinism is unproven until hosted CI |
| PostgreSQL job incl. backup and restore | | **not run** |

**Remains**: hosted CI on the new head must show all jobs green; if `oidc-sign-in.spec.ts` fails later, other unrun browser assumptions listed above still apply. Migration and grants still await owner approval. Status records are updated in the A6 step.

## Real-installation settings slice (task `t_3961fa49`, from head `02a1ab98`)

Items O1 and O3 of the owner handoff of 24 December 2026, Hermes parts only.

**Reproduced first.** Both items reproduced at the starting commit with failing tests (`test_oidc_redirect_origin.py`, `test_oidc_compose.py`: 11 failed, 4 passed by design: blank-setting fallback and "no CA option in Compose" already held). Nothing failed to reproduce.

**Implemented**

- O3: optional `BUTLER_OIDC_REDIRECT_ORIGIN` (exact HTTPS origin, validated like `auth_origin`); `oidc_redirect_uri` uses it, else `auth_origin`. `request_guard` unchanged, so a second accepted origin and password-sign-in separation remain for WP-A.
- O1: six `BUTLER_OIDC_*` entries on the `api` service of `infra/core/compose.yml`, off or empty by default, no values or secrets in the file; `BUTLER_OIDC_CA_FILE` not passed. `docs/OIDC_ACCOUNT_LINKING.md`, `.env.example` and `spec.md` updated; the spec states that the real network path is not covered.

**Tested**

| Level | What | Result |
|---|---|---|
| In-process | the two new modules, `test_oidc_config.py`, `test_oidc_boundaries.py`, `test_repository_compose_tags.py` | 165 passed |
| `make check` backend | ruff and format passed (after formatting my two new files); pytest: 3847 passed, 51 failed, 652 errors, 1493 deselected | failure counts equal the earlier slices' (3832 + my 15 new cases = 3847); I did not list the failing files or run the base commit, so "same failures" is an inference from counts |
| `make -k policy` | repository policy, CI scope, owner and readiness scripts, recording | passed |
| Frontend | not changed, `npm` tests and build not run | not run |
| Real Compose stack, real provider, browser phase, PostgreSQL | | **not run** (no Docker or browser here) |

The Compose file was checked only as data (YAML parsing and the repository policy); it was not started. No new browser test was added, so nothing needs switching on in `scripts/test-containers.sh`.

**Remains**: the relay and real network path, the second origin, login limits (WP-A, WP-B), the real-provider check (O2), the migration rename after PR #168 merges, migration and grants awaiting owner approval, open questions 1-14 in `spec.md`. Status records are updated in the A6 step.

## Sign-in limits, MFA record and pending approvals (task `t_6c20dcae`, from head `e0bdefed`)

Items O4, O5 and O6 of the owner handoff of 24 December 2026.

**Reproduced first.** All three reproduced at the starting commit with failing tests in `backend/tests/test_oidc_limits.py` (6 failed; 1 passed by design: a revoked browser falls back to the shared limit, which already held). Nothing failed to reproduce. After the change all 7 pass.

**Implemented**

- O4: approved browser counted on `browser:<id>`; unknown, pending, revoked and invented cookies keep the shared source key. Limits and window unchanged.
- O5: `mfa_reported`, bounded `acr` and `amr` recorded in the `oidc.login` audit metadata; never enforced, never blocking. Owner condition (2FA on the NAS accounts, at the provider) written in `spec.md` and `docs/OIDC_ACCOUNT_LINKING.md`.
- O6: operator command `clear-pending` (pending to revoked, one audit row with the count). The approval-window alternative is not built.
- Not implemented: O7 (owner decision). Schema change it would need, listed only: a column such as `last_used_at` on `oidc_browsers` plus a seal-trigger change, in a later migration. None needed for O4 to O6; no migration, grant or role touched, and the existing ones still await owner approval.

**Tested**

| Level | What | Result |
|---|---|---|
| In-process (SQLite) | `test_oidc_limits.py` (7 cases) | 7 passed |
| `make check` | ruff and format passed (after formatting my new test); pytest: 3854 passed, 51 failed, 652 errors, 1493 deselected | the 51 and 652 equal the earlier slices' counts and passed = 3847 + 7 new; I kept only the tail of the output, so I did not list failing files and did not run the base commit: "same failures" is an inference from counts. Of the lines I saw, none was an OIDC test |
| PostgreSQL | `clear-pending` against the real seal trigger; the extra browser lookup under the restricted role | **not run** (no Docker) |
| Browser phase | no browser test added or changed, nothing to switch on in `scripts/test-containers.sh` | not run |
| Real provider | whether it emits `acr`/`amr` | not checked |

**Remains**: O7 owner decision; open questions 1-16 in `spec.md` (new: 15 approval window versus clear command, 16 whether the `mfa_reported` rule matches the real provider); PostgreSQL evidence for `clear-pending`; the true visitor address (WP-A) would make the shared key per-visitor; migration rename after PR #168 merges. Status records are updated in the A6 step.

## Fourth slice: the browser test that fetched from the denied page (task `t_b015907d`, base `0c07e9f3`)

**Defect (test, not product).** Hosted run 51609978173 at `02a1ab9`: `oidc-sign-in.spec.ts:119` ran `fetch("/api/v1/auth/oidc/status")` inside the page, but the page was the API's own 403 page, served with `Content-Security-Policy: default-src 'none'` (`backend/app/main.py:95`), so Chromium blocked the fetch (`TypeError: Failed to fetch`). The second status call after approval had the same mistake. The policy and every assertion are unchanged.

**Change.** New helper `approvalState(page)` in the spec asks `page.request.get("/api/v1/auth/oidc/status")` (the page's request context: same cookies, same base address, no page script) and checks the status is 200 before reading `browser`. Both calls use it. Only `frontend/e2e/oidc-sign-in.spec.ts` changed.

**Read for the same mistake (all 15 tests, by reading; nothing run).**
- Every other in-page `fetch`/`evaluate` (`csrf`, `call`, `status`, the enrolment burst) runs after `page.goto("/")` or on a page showing the signed-in app, which nginx serves with `connect-src 'self'`; the probe context also does `goto("/")` first.
- Form pages `/browser` and `/enroll` are API pages with `default-src 'none'`, but `form-action` does not fall back to `default-src`, and the form pages send `Referrer-Policy: same-origin`, so the post carries the exact Origin.
- Navigations from or to the API or provider pages (`goto` of login, callback, replayed callback) are navigations, not CSP-governed fetches. The Lax device and transaction cookies travel on the provider's top-level redirect; the Strict session cookie is set by the callback response and used by the app's own fetches after `303 /`. The existing `page.request.post` with an Origin header is unaffected.
- Request limits: `freshBudget()` runs before each test; the largest per-test count (the broken-answers test, about 18 limited requests) is under the limit of 30.

**Not run.** No Docker or browser here, so the browser test was not run. The test is already switched on in `scripts/test-containers.sh`; nothing to add. Remaining risks are the unverified browser assumptions listed above. Status records are updated in the A6 step.

## Fifth slice: read-only provider check (task `t_e3b374cf`, base `d62cdcf`; item O2)

**Implemented.** `scripts/oidc-provider-check.py`: the owner runs it; it prints `pass`, `fail` or `not checked` for the seven points the code needs from the household provider, and never a secret, token, code, state, nonce, subject or claim value. It imports nothing from the application and leaves the application's nonce check untouched (the script compares the nonce itself, exactly). Point 5 (`sub` stability) is always `not checked` by design; point 6 is `not checked` whenever a test authority is trusted. Owner instruction: new section in `docs/OIDC_ACCOUNT_LINKING.md`. No route, setting, migration or grant change.

**Spec, plan and tasks** (spec section, plan steps 23-26, tasks T49-T54) were written before the code and re-read against it. One correction: the first assertion for a sound provider was clumsy and was replaced by a check for the line "no point failed".

**Tested**

| Level | What | Result |
|---|---|---|
| In-process, loopback TLS | `test_oidc_provider_check.py` (11 cases) against the fake provider script: sound provider, no sign-in, wrong nonce, wrong audience, issuer off by a slash, wrong secret, untrusted authority, foreign return address, no secret printed, missing settings | At the starting commit: 1 failed, 10 errors (script absent). Now 11 passed |
| Mutation | nonce comparison forced to pass | 1 test failed; restored |
| `make check` | ruff and format passed; pytest 51 failed, 3865 passed, 652 errors, 1493 deselected | the 51 and 652 equal the earlier slices' counts (environment, not caused here); passed rose by my 11 |
| Browser phase, PostgreSQL | no browser or database test added or changed; nothing to switch on in `scripts/test-containers.sh` | not run |
| Real NAS | the owner's run | **not done**; no real provider was contacted |

**Remains.** The owner's run against the real NAS (T54). Open questions 17-19 in `spec.md` (pasted address, point 5 by hand or with a stored digest, public store versus the Mac's keychain for point 6). Earlier open questions are unchanged. Status records are updated in the A6 step.

## Sixth slice: approved browsers expire after 180 days, renewed on use (task `t_94c9db94`, base `a2e5103`; item O7)

**Implemented.** `oidc_browsers.last_signin_at` (set at approval, moved forward by each successful sign-in); a browser is valid while `now < last_signin_at + 180 days`; an expired one gets the uniform 403 with audit reason `browser_expired`, no session, and a new approval request with a new device cookie; the device cookie is renewed on each sign-in; a revoked browser stays revoked; `browsers` shows `expired`. Database side, edited in place in the unmerged `r122_oidc_pairing.py`: the new column, a stricter shape check, renewal rules in the browser trigger, a new `BEFORE INSERT` trigger on `oidc_sessions`, and one grant `UPDATE (last_signin_at) ON oidc_browsers` for the runtime role. All of it is listed in `spec.md` and awaits owner approval. Spec question 5 is marked answered.

**Order of work (honest).** Failing tests were written and run first (they failed on the missing lifetime). `plan.md` and `tasks.md` were written after the code, not before it, and then read against code and tests.

**Tested**

| Level | What | Result |
|---|---|---|
| In-process (SQLite) | `test_oidc_expiry.py` (15 cases: boundary at -1s, 0 and +1s; renewal; cookie renewal; refused sign-in renews nothing; uniform denial including a callback started before expiry; no live session; status; re-approval with a new row; revoked stays revoked; per-device clock; operator list) | failed before the code, 15 passed after |
| Offline SQL | `test_oidc_migration.py` (column, constraint, triggers, 180 in SQL and Python, six grants, downgrade drops the new function) | passed |
| OIDC subset | `pytest -k oidc -m 'not integration'` | 184 passed |
| `make check` | ruff and format pass; pytest 3882 passed, 51 failed, 652 errors, 1495 deselected | the 51 and 652 equal the earlier slices' counts; passed rose by the 17 new tests. I did not list the failing files or run the base commit, so "same failures" is an inference from counts |
| PostgreSQL | `test_oidc_postgres.py`: exact grants (one column), renewal on the restricted role, expired refused and approved again, trigger refusals (backward, future, expired, revoked, session label), owner approval and revocation rules; fresh-database `ws` fixture only | **not run** (no Docker). The trigger SQL has never executed |
| Browser phase | no browser test added or changed; frontend unchanged (an expired browser reports `unknown`) | not run |

**Remains.** Owner approval of the migration change, the new trigger and the new grant (question 1). PostgreSQL proof in hosted CI. Open questions 20-23 in `spec.md`. Residual risk: a compromised runtime role can keep a valid browser alive and push its time up to 5 minutes ahead, but cannot revive an expired one. Status records are updated in the A6 step.

## Seventh slice: restart test made diagnosable (task `t_1603d148`, base `a7a6e4a`)

**The cause of the hosted failure (`ERR_CERT_AUTHORITY_INVALID` after the API restart, run 51636051220) is not known and nothing here claims to fix it.** The local measurement by A1Claude did not reproduce a recreated provider; hosted Compose may differ.

**Implemented (test file `frontend/e2e/oidc-sign-in.spec.ts` only).** `--no-deps` on both Compose calls; a before/after/at-failure snapshot (container ids and start times of `fake_idp`, `api`, `caddy`; SHA-256 of the certificates served on `127.0.0.1:19443` and the Butler port; SHA-256 of `ca.crt` in the container and of the two browser CA copies) printed as `[restart-diagnosis]` lines with the list of what changed; failed requests printed without query strings; the log test fails if `api`, `caddy` or `fake_idp` was recreated since the start of the run. Limiter test: left on the page fetch, because the CSP of `/` (nginx, `connect-src 'self'`) allows it. No product code, migration or grant.

**Tested**

| Level | What | Result |
|---|---|---|
| `make check` | ruff and format passed; pytest ended with failures and errors in recovery-set and calendar tests (no Python changed here) | not a clean run; I did not count them or compare against the base |
| TypeScript check of the spec file | | **not run** (approval for the command not given); the file was only read back by eye |
| Browser phase (already switched on in `scripts/test-containers.sh`, phase `oidc`) | the new output and the log-test guard | **not run** (no Docker or browser here) |

**Remains.** A hosted run to read the `[restart-diagnosis]` lines and decide the cause. Open questions 24-25 in `spec.md`. Risks: if hosted Compose does not support `restart --no-deps` the test fails at that call; a Playwright worker restart after a failure would reset the container baseline for the log test (the run is already red then); the served-certificate read after a failed verification may be unavailable. Status records are updated in the A6 step.

## Eighth slice: last sign-in expectation corrected (task `t_cb49d6dd`, base `98a5e67`)

**Hosted result (run 51679462699 at `98a5e67`).** With `--no-deps` the certificate error was not seen in that one hosted run; only the `api` container restarted and the certificates and CAs were unchanged. **The mechanism of the earlier failure remains unproven**; one run does not show that `--no-deps` removed it.

**Cause of the new failure.** The test expected no session cookie after the denied sign-in at `oidc-sign-in.spec.ts:465`. The cookie found had an expiry 8 hours before 22:48:07 UTC, earlier than the API restart: it is the old desktop cookie, revoked by `revoke-link`, not a new session. Read in the code: `finish_login` returns the denied page without setting the session cookie when `decide_login` refuses, `deny` and the other denied branches of the callback set none, and the only deletion of that cookie is on sign-out (`auth_routes.py`). So no product defect: a denied callback cannot issue a session.

**Implemented (test file only).** The test records the session cookie value before `revoke-link`. After the denied sign-in it asserts (1) the cookie is undefined or exactly the old value, (2) `POST /api/v1/auth/session` with the browser's cookies answers 401 `{"detail":"Access denied"}`, and (3) `expectSignedOut` passes. Diagnostics kept. No product code, migration or grant.

**Tested.** Browser phase `oidc` (already switched on in `scripts/test-containers.sh`): **not run** (no Docker or browser here). TypeScript check: **not run** (approval for the command was not given). `make check` did not finish within 10 minutes; before that point it showed errors and failures in recovery-set tests (no Python changed). Status records are updated in the A6 step.

## Ninth slice: sign-in status reply read (task `t_c0daceb4`, base `919d35b`)

**Implemented.** `getOidcStatus` now reads the reply text before checking `ok` (`frontend/src/oidc-api.ts`); failures still return `null`. This is a product defect in this PR, not a flake: the unread 404 reply kept the request open and the page never became network-idle. No earlier line in the spec 122 records called it a flake (searched `flak`, `reload`, `network idle`, `calendars.spec`: no hits), so none was corrected.

**Tested**

| Level | What | Result |
|---|---|---|
| Unit | new test: 404 and 500 replies have `bodyUsed` true and the result is `null` | `make frontend`: 55 files, 1472 tests passed, build passed. I did **not** run the new test against the old code; I only reasoned that it fails there (old code never touches the body) |
| Browser | `calendars.spec.ts:68` reload | **not run** (no Docker or browser here) |
| PostgreSQL | none touched | not run |

**Remains.** Hosted run for `calendars.spec.ts`. Cancelling instead of reading was not tested (question 26). Status records are updated in the A6 step.

## Tenth slice: placed after 0057, two database gaps closed (task `t_b8094221`, from head `fdcfc58`, main `ba3f598`)

Nothing here is an acceptance. The migration text, the trigger changes and the grants **await owner approval of the exact final head** (owner condition 2, relayed by the A1 handoff of 27 December 2026; I did not read the card). No PostgreSQL, Docker or browser was available.

**Implemented.** Main `ba3f598` merged (merge commit has main as second parent; resolved with the reconciled tree). Nine head-pin conflicts resolved to the new head name. `r122_oidc_pairing` renamed `0058_oidc_pairing` on `0057_care_journal`; `0057` untouched. `test_care_journal_postgres.py` now expects the new head. Gap (a): the enrollment trigger refuses `confirmed` without `confirmed_at` and the same account's active link for the same pair. Gap (b): the session trigger refuses crossed accounts, a revoked link, a revoked or unknown session, takes share locks on the link and browser rows (function now `SECURITY DEFINER`), and labels are immutable. Details, residual runtime-role cancel/propose ability and the deadlock risk are in `spec.md` (tenth slice, questions 27-29).

**Order of work (honest).** Code first, then `spec.md`, `plan.md` and `tasks.md`, then read against each other. The spec was not written before the code in this slice.

**Tested**

| Level | What | Result |
|---|---|---|
| In-process / offline SQL | `-k "oidc or calendar_schema or care_types"` incl. new `test_oidc_migration.py` assertions for both gaps | 233 passed |
| `make check` | ruff and format passed; pytest: 51 failed, 4480 passed, 652 errors, 1521 deselected | all failures and errors are in `test_recovery_set_*`, `test_recovery_staging.py` and one `test_calendar_fetch.py` test, the same files and counts as earlier slices; I did not run the base commit, so "pre-existing" is an inference |
| `make policy`, `make frontend` | repository policy and CI scope tests; frontend tests and build | finished without error output in the tail I read |
| Disposable PostgreSQL | `test_oidc_postgres.py`: runtime role and owner cannot confirm without the matching active link, crossed-account and revoked-link/session labels refused, correct label accepted on the restricted role, labels immutable, two lock-wait race tests | **written, not run** (collected only); the trigger SQL has never executed, including `FOR SHARE` inside `SECURITY DEFINER` under the restricted role |
| Browser phase | no browser test added or changed; nothing to switch on in `scripts/test-containers.sh` | not run |

**Remains.** Run the PostgreSQL module on a disposable database (hosted CI runs all integration tests); owner approval of the exact head; open questions 1-29 in `spec.md`. Status records are updated in the A6 step.

**Incident in this session.** Midway, something outside my session ran `git reset` in this worktree (dropping the merge state), reverted the contents of the migration file and added a line to `PROJECT_MASTER.md`. I re-applied my four migration edits, restored `PROJECT_MASTER.md` to main's version, and rebuilt the merge. Cause unknown.
