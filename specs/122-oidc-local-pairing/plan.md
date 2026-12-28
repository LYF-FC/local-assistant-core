# Plan: spec 122 (provisional number)

Written before the code. Each step names what it touches.

1. **Settings.** `backend/app/config.py`: `oidc_enabled` (default false), `oidc_issuer`, `oidc_client_id`, `oidc_client_secret`, `oidc_require_pkce`; a validator that allows the flag only in `development`, `test`, `family_alpha` and then requires the three values and an exact HTTPS issuer. The redirect URI is a property derived from `auth_origin`.
2. **Provider protocol (no database).** `backend/app/oidc.py`: discovery, authorization URL, code exchange and ID token verification with `joserfc` (algorithms `RS256`/`ES256`), PKCE and token generation with `authlib`. One `ProviderError` with a fixed reason code. The `httpx` client comes from a module-level factory so tests substitute a mock transport. No other module talks to the provider.
3. **Schema.** `models.py`: `OidcLink`, `OidcEnrollment`, `OidcTransaction`, `OidcBrowser`, `OidcSession` (partial unique indexes with PostgreSQL and SQLite predicates so the in-process suite sees the same uniqueness). `backend/alembic/versions/r122_oidc_pairing.py` (provisional revision on 0056): tables, constraints, seal triggers, downgrade guard. `runtime_role.py`: the bounded grants. The proposal and its open approval are in spec.md.
4. **State logic.** `backend/app/oidc_pairing.py`: browser request, enrolment create/start/record/confirm, transaction begin/consume, link revoke, browser approve/revoke, session binding, session revocation. Used by both the routes (runtime role) and the operator command (owner connection). Only the operator functions insert links or approve browsers.
5. **Session reuse.** `identity.py`: the session-creation block of `login` moves into `start_session(db, user, now, old_token)`; `login` calls it, behaviour unchanged (covered by the existing identity tests).
6. **Routes.** `backend/app/oidc_routes.py` included in `main.py`. A small dependency reads and parses a form body so no new multipart dependency is needed. The callback is two transactions: consume, then (after the network) apply.
7. **Operator command.** `backend/app/oidc_admin.py` (`enroll`, `pairings`, `confirm-link`, `revoke-link`, `browsers`, `approve-browser`, `revoke-browser`), same environment and `family_alpha` owner-connection guards as `app.manage`, audit rows like `app.manage.record`.
8. **Tests.** In-process: `backend/tests/oidc_support.py` (fake provider, key pairs, signed tokens, desktop and phone clients), `test_oidc_config.py`, `test_oidc_protocol.py`, `test_oidc_flow.py`, `test_oidc_admin.py`, `test_oidc_boundaries.py`. PostgreSQL: `backend/tests/integration/test_oidc_postgres.py` (written, not run here). Head references in existing migration tests move to the new revision.
9. **Docs.** `docs/OIDC_ACCOUNT_LINKING.md` (operator procedure with generic values). Master, decision log, register, roadmap and generated views are updated in the A6 step.
10. **Check.** `make check`; read spec, plan, tasks and code against each other; `convergence.md`.

## Decisions and why

- The runtime role can write only pending facts. Links and browser approvals need the owner connection, so the database, not only the code, enforces "no self-approval". A callback bug cannot create access.
- Consume first, contact the provider second. Replay, expiry and a foreign cookie fail before any network call, and a half-finished exchange cannot be repeated.
- Two cookies with different purposes. The device cookie says "this browser was approved"; the transaction cookie says "this browser started this exchange". Neither is a session. Both are `Lax` because the provider redirects back across sites; the session cookie stays `Strict`.
- No new session type. `oidc_sessions` only labels an ordinary `auth_sessions` row, so revocation, expiry, idle limit, CSRF and scope checks are the existing ones.
- Plain HTML forms posted to the API instead of a frontend change, so the enrolment code never sits in a URL and the single-page application is untouched.
- `httpx` and not the deprecated Authlib integration; `joserfc` and not the deprecated `authlib.jose`.

## Second slice (task `t_cea3092d`): sign-in screen, browser phase, logs, older sessions

Written before the code of this slice. Each step names what it touches.

11. **Older sessions.** `models.py` and the provisional `r122_oidc_pairing.py`: nullable `prior_session_hash` on `oidc_transactions`, part of the seal trigger's immutable identity. `oidc_pairing.begin_transaction` stores the hash of the session cookie seen at `GET /login`; `consume_transaction` returns it; `open_session` revokes, in the sign-in's own transaction, the held session, the cookie that reached the callback and every earlier session of the same approved browser. A refused callback never calls `open_session`. No new privilege: `INSERT` on transactions already covers the column.
12. **Access logs.** New `backend/app/log_redaction.py`: a filter on `uvicorn.access` that rewrites `/api/v1/auth/` targets to path plus `?[redacted]`; installed from `create_app`. The browser phase searches the container logs for every code and state it saw.
13. **Status and sign-in screen.** `oidc_routes.py`: `GET /status` (own rate-limit key, 404 while off, reads only the caller's own device row). Frontend: `oidc-api.ts` (+ test), `OidcSignIn.tsx`, a hook in `App.tsx`, styles. Plain links so the Strict cookie travels with the click.
14. **Private authority option.** `config.py`: `oidc_ca_file`, development and test only, absolute `.pem`/`.crt` path; `oidc.new_client` builds an SSL context that trusts exactly that file. Needed only so the disposable API can trust the throwaway authority of the fake provider.
15. **Fake provider and stack.** `scripts/oidc-fake-provider.py` (HTTPS, throwaway authority, single-use codes, PKCE, client secret, selectable token defects), `infra/core/oidc-fake-provider.override.yml` (API with the feature on, provider container on the internal network and a loopback port, public certificate through a volume), `scripts/oidc-browser-fixtures.py` (two parents, an operator, a limit reset).
16. **Browser phase.** `frontend/e2e/oidc-sign-in.spec.ts`; `scripts/test-containers.sh` (default-off check on the main stack, then the isolated phase, cleanup); `scripts/test-ci-browser.sh` (optional second public certificate in the browser trust store, removed afterwards).
17. **Local stand-ins.** `test_oidc_fake_provider.py` (the fake script on loopback TLS against the real back channel), `test_oidc_rotation.py`, config tests, PostgreSQL tests for the same boundaries (written, not run here). The two PostgreSQL tests that failed in the earlier harness run are corrected (see convergence).
18. **Docs and check.** `spec.md` updated in place (sections, questions 7, 8, 10-13), `docs/OIDC_ACCOUNT_LINKING.md`, `make check`, `convergence.md`.

### Decisions and why (second slice)

- Revoke at the **start-time hash**, not at the start. Revoking when `GET /login` runs would sign a person out of a working session because a provider attempt failed or was abandoned. The hash waits on the single-use transaction and is used only on success.
- Also revoke every earlier session of the same approved browser. It covers the browser that started the sign-in without a cookie (typed address with the cookie already gone, or a new tab after expiry) and keeps one live OIDC session per approved browser.
- Redact in the application, assert in the container. A filter protects the one log Butler owns; the browser phase proves it on the real stack. A proxy in front of a real host is outside this slice and is said so.
- Plain links rather than scripted fetches for the sign-in actions: it keeps the credentials out of the page and lets the `Strict` cookie accompany the navigation.
- The fake provider is a real TLS server, not a request interceptor, so the browser and the API container exercise certificate verification, redirects and the back channel for real.

## Hosted-CI fix slice (task `t_b9adac89`)

- Cause of the browser failure: the API-wide `Referrer-Policy: no-referrer` makes Chromium post `Origin: null` from a same-origin form. Chosen fix: `oidc_routes.page(..., form=True)` sets `same-origin` on the two form pages; the security middleware in `main.py` uses `setdefault` so a route's own policy survives. Rejected: accepting `Origin: null` (weakens the guard); `same-origin` everywhere (changes unrelated routes); changing the test (the app was wrong).
- Postgres wall: three options were weighed: shorten the integration run (cannot be done safely or measured here), a separate backup/restore job (duplicates setup and the service container, and the restore script needs the same database), or raise the job's `timeout-minutes` from 30 to 45. Chosen: raise it. The restore step's own duration is not known to me (it never completed); 45 leaves about 17 minutes beyond the observed integration time for setup and restore.

## Real-installation settings slice (task `t_3961fa49`)

Written before the code. Two reproductions first (failing tests at `02a1ab98`), then the smallest change.

19. **O3 redirect origin.** `config.py`: field `oidc_redirect_origin: str = ""`, validated by the same function as `auth_origin` when not blank; `oidc_redirect_uri` uses it, falling back to `auth_origin`. `request_guard` and every caller of `oidc_redirect_uri` (`oidc.py`) are untouched. Rejected: removing the fallback (breaks every current installation and test, and the fake-provider stack, for no gain); changing `request_guard` (that is WP-A's second origin).
20. **O1 Compose.** `infra/core/compose.yml`, `api` service only: six `BUTLER_OIDC_*` entries as `${NAME:-default}` with off or empty defaults. Not passed to workers (they never sign anyone in) and not `BUTLER_OIDC_CA_FILE`. A test reads the file as data and fails if any entry has a literal value, if the secret has a default, or if another service receives one.
21. **Docs.** `docs/OIDC_ACCOUNT_LINKING.md`, `spec.md` (redirect sentence and a new section stating the real network path is not covered), `.env.example` (commented, empty names only).
22. **Check.** Targeted tests, then `make check`; compare the failure counts with the earlier slices and say what was and was not measured.

## Sign-in limits, MFA record and pending approvals (task `t_6c20dcae`)

Written before the code. Three reproductions first, then the smallest change each.

23. **O4.** `oidc_routes.limit_key()` looks up the device cookie (`browser_for_cookie`, already used by every route) and returns `browser:<id>` only for `approved`; `guarded()` uses it in the rate key. Rejected: keying on any cookie value (an attacker mints cookies to multiply the limit); trusting `X-Forwarded-For` (the proxy chain is WP-A's); raising the shared limit (does not remove the denial).
24. **O5.** `oidc._mfa(claims)` builds `mfa_reported`, bounded `acr` and `amr`; `Identity` carries them with defaults; `open_session` writes them into the existing `oidc.login` metadata. Rejected: enforcing (the slice brief says no claim of enforcement; the provider account is where 2FA is required); reading them in the enrolment step (a link is not a sign-in).
25. **O6.** `oidc_pairing.clear_pending()` plus the `clear-pending` action in `oidc_admin`. Rejected: deleting rows (sealed against delete); shortening the lifetime (it only helps later); an approval window (larger change to an unauthenticated surface, left as an open question).
26. **Docs and check.** `docs/OIDC_ACCOUNT_LINKING.md`, `spec.md`; targeted tests; `make check`; `convergence.md`.

## Read-only provider check (task `t_e3b374cf`)

Written before the code. Failing test first (the script does not exist at `d62cdcf`), then the smallest script.

23. **Script.** New `scripts/oidc-provider-check.py`, standalone (`httpx`, `joserfc`, already locked; no import from `app`). `main(argv, environ, ask, out)` so tests inject the browser step and the output. Discovery gives points 1, 2, 6; one hand-done sign-in gives 3, 4, 7; point 5 stays `not checked`.
24. **Tests.** New `backend/tests/test_oidc_provider_check.py` drives the script against the existing `scripts/oidc-fake-provider.py` on loopback TLS: a sound provider, a wrong nonce, a wrong audience, a one-character issuer difference, a wrong secret, an untrusted authority, a foreign return address, no secret in the output. A mutation (nonce always passes) must fail a test.
25. **Owner instruction.** A short section in `docs/OIDC_ACCOUNT_LINKING.md`.
26. **Check.** `make check`; read spec, plan, tasks, code and test against each other; `convergence.md`.

### Decisions and why (this slice)

- Standalone script, not a new `app.oidc_admin` action: the owner runs it before Butler is connected, and the operator command needs the database.
- The script verifies the token itself rather than calling `app.oidc.verify`: that function needs the application settings and a nonce hash and would have hidden which property failed. The application's check is untouched.
- A pasted address, not a local listener: the redirect address is registered for the real origin, so a listener on the Mac would never receive it.
- Rejected: a point 5 that stores subjects (writes an identifier to disk; an owner decision, question 18).

## Browser expiry after 180 days (task `t_94c9db94`; item O7)

Order of work, stated honestly: the failing tests were written first and run (all failed on the missing lifetime), then the code, and this plan and the task list were written after the code, not before it. They were then read against the code and tests.

27. **Column and constraint.** `oidc_browsers.last_signin_at`; approval sets it; the shape check ties it to the state. Migration `r122` edited in place, name unchanged.
28. **Database enforcement.** Browser trigger: renewal only forward, not ahead of the clock, not after expiry; revocation keeps it. New `BEFORE INSERT` trigger on `oidc_sessions`: no label for a browser that is unapproved or expired.
29. **Grant.** `UPDATE (last_signin_at)` on `oidc_browsers` for the runtime role, nothing wider.
30. **Application.** `oidc_pairing`: `BROWSER_LIFETIME`, `browser_expires_at`, `browser_is_approved`, `browser_status`, `renew_browser` (one conditional `UPDATE`), `decide_login` checks expiry. `oidc_routes`: login and callback refuse with reason `browser_expired`; callback renews the device cookie; status reports `unknown`; `POST /browser` issues a new request for an expired cookie; rate key only for a valid browser. `oidc_admin browsers` shows `expired` and the date.
31. **Docs.** `spec.md` (O7 section, question 5), `docs/OIDC_ACCOUNT_LINKING.md`.
32. **Check.** `make check`; `convergence.md`.

### Decisions and why (this slice)

- Expiry is computed from `last_signin_at`, not stored as a state: no job, no extra write privilege, and a clock-skewed role cannot flip a state.
- Re-approval is a new row and cookie: the seal forbids changing an old row back, and an expired cookie value stays dead.
- No change to session resolution: a session is at most 8 hours, so it cannot outlive its browser's expiry; the new session trigger covers the label.
- Rejected: touching `last_signin_at` on every request or session refresh (a write on every page load, and the owner said sign-in); a table-level `UPDATE` grant.

## Restart test diagnosis (task `t_1603d148`)

33. Add `--no-deps` to the two Compose calls in the restart test.
34. Add read-only helpers to `oidc-sign-in.spec.ts`: container id and start time, served certificate fingerprint (verifying TLS client), CA hashes, query-free failed-request URL.
35. Print a snapshot before and after the restart and, on a navigation failure, a third; print what changed.
36. Check the CSP of `/` for the limiter test; change only if it blocks (it does not: `connect-src 'self'`).
37. Record container ids in `beforeAll`; the log test compares them first.
38. Check and `convergence.md`.

Decision: the test only reports differences and does not fail on them (the cause is unknown, so no assertion would be justified); the log test is the only new hard check.

## Sign-in status reply (task `t_c0daceb4`)

39. `getOidcStatus`: read the reply text first, then check `ok`, then parse. 40. Unit test: the body of a 404 and a 500 reply is consumed (`bodyUsed`), result `null`. 41. Check and `convergence.md`.

## Placed after 0057, two database gaps closed (task `t_b8094221`)

Order of work (honest): the merge, rename and migration edits were made first; `spec.md` section "Tenth slice", this plan and the tasks were written after the code and then read against it and against the tests.

42. Merge main `ba3f598`; resolve the nine head-pin conflicts to the new head name; rename `r122_oidc_pairing.py` to `0058_oidc_pairing.py`, `down_revision = "0057_care_journal"`; update every pin, the OIDC migration tests, and the care journal test that asserted its own revision is the head.
43. Gap (a): extend the enrollment trigger (confirmed needs `confirmed_at` and the same account's active link for the same pair; `confirmed_at` only on a confirmed row and never at insert). No grant change; the role still cannot write `confirmed_at` or insert a link.
44. Gap (b): rewrite `butler_seal_oidc_session` (browser approved and unexpired, link not revoked, one account across browser, link and session, session not revoked; share locks on the browser and link rows; labels immutable). `SECURITY DEFINER` with `search_path=pg_catalog` because the role cannot lock link rows.
45. Offline SQL assertions in `test_oidc_migration.py`; negative PostgreSQL tests and two real-lock race tests in `test_oidc_postgres.py` (fresh-database `ws` fixture only).
46. Check and `convergence.md`.

Decisions: keep the checks in the database (the owner condition and the A1 recommendation), not only in the application, which already checks both; do not add a trigger that refuses a revocation while labelled sessions are live (the share lock covers the race; open question 28); do not narrow the role's `state` write (open question 27). Rejected: a table-level `UPDATE` revoke or a new column for the confirmation (schema change not needed); locking in the application (the role cannot lock link rows).
