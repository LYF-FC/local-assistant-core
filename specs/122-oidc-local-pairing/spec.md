# Spec 122 (provisional number): OIDC sign-in with locally confirmed account links and separately approved browsers

Follows spec 001 (identity and scopes), spec 118 (local account provisioning) and the existing session and CSRF boundary in `backend/app/identity.py` and `auth_routes.py`. Synthetic data and a fake provider only. No deployment, production access, live provider, real family identity or merge. This document claims no gate acceptance and no status change.

**Second slice (task `t_cea3092d`, continued from head `2ec81df34187736d30ce83b6407b3933e697d61f`).** Adds the desktop and phone sign-in screen, the executable fake-provider browser phase, access-log redaction of callback credentials and the handling of an older session across the callback. Sections below are updated in place; the migration stays provisional and awaits owner approval, and any real rollout is pending.

## Source of this contract

The slice brief is task `t_bdc97bd7` (base `423f0ec5e4a498d6c11c9b73911c63f605a3326a`, expected head `c2032567890c43665b9e502f1f268092f7972dc7`, branch `work/remote-access/a3-oidc-local-pairing`). It comes from the slice planner and was released by standing delegation; it is called "the slice brief" here and is not an owner approval of anything beyond the owner direction it quotes. Inputs: the slice brief, the A1 validation plan for OIDC account linking and approved browsers, and the trusted local account linking procedure. Neither input is copied here; this spec keeps generic sample values only (`https://idp.example.test`, `https://butler.example.test`).

## Problem

Two parents need to sign in to Butler remotely through an existing OpenID Connect provider (the household NAS sign-in service) without Butler learning their provider password and without the provider deciding what they may do in Butler. Today the only sign-in is the local slug and password. The required properties:

- a valid provider account that is not explicitly linked by a local operator cannot sign in, cannot create a user, and cannot link itself;
- a linked account can sign in only from a browser that the local operator approved for that account;
- scopes, memberships, approvals and the CSRF boundary stay exactly the existing ones; the provider supplies an identity, never a permission;
- any provider failure closes the door; the local slug and password sign-in remains the recovery path.

## Behaviour

### Gate

`BUTLER_OIDC_ENABLED` defaults to `false`. While it is false every route below answers 404 with no session, no cookie, no database write and no provider contact. `BUTLER_OIDC_ENABLED=true` is accepted only in `development`, `test` and `family_alpha` (`staging` and `production` are already refused by the application) and requires `BUTLER_OIDC_ISSUER` (exact `https` URL, no query, fragment or credentials), `BUTLER_OIDC_CLIENT_ID` and `BUTLER_OIDC_CLIENT_SECRET` (a `SecretStr`, never shown or audited). The redirect URI is `BUTLER_OIDC_REDIRECT_ORIGIN` (when set; see the real-installation slice below) or else `BUTLER_AUTH_ORIGIN`, + `/api/v1/auth/oidc/callback`, exactly, with no trailing slash. A separate synthetic origin therefore always has its own redirect URI, client, secret, cookies and database. `BUTLER_OIDC_REQUIRE_PKCE` defaults to `true`.

### Library

The provider exchange is the maintained locked library stack, used through its supported, non-deprecated parts:

- `joserfc` verifies the ID token (signature, algorithm allow-list `RS256` and `ES256` only, `iss`, `aud`, `exp`, `iat`, `nonce`, `azp`), against the key set fetched from the provider's `jwks_uri`;
- `authlib` supplies the PKCE S256 challenge (`authlib.oauth2.rfc7636`) and the token generator (`authlib.common.security`);
- the back channel (discovery, key set, token endpoint) is the project's own `httpx`: HTTPS only, redirects refused, five second timeout, size limits, certificate verification on.

Authlib 1.10.0 deprecates its own `httpx` integration (it asks for `httpx2`, which is not locked) and its `authlib.jose` module (it asks for `joserfc`). Neither deprecated module is imported. Importing any module that emits an `AuthlibDeprecationWarning` fails a test. `joserfc` is declared directly in `backend/pyproject.toml` and locked (A1, head `2ec81df`; `uv lock --check` was verified by A1, not repeated here).

### Routes (`backend/app/oidc_routes.py`, prefix `/api/v1/auth/oidc`)

| Route | Purpose |
|---|---|
| `GET /login` | Starts a sign-in. Needs the device cookie of an **approved** browser, else 403 before any provider contact. Records a transaction (state, nonce, PKCE verifier) bound to a short-lived pre-login cookie and redirects (303) to the provider's authorization endpoint. |
| `GET /callback` | The only redirect URI. Consumes the transaction exactly once, exchanges the code, verifies the ID token and then either opens a session (login) or records a pending pairing (enrolment). |
| `GET /status` | Tells the sign-in screen that the feature is on and what state this browser's own device cookie is in (`unknown`, `pending`, `approved`, `revoked`). It reads nothing but that one row, sets no cookie, uses its own rate-limit key, and answers 404 while the feature is off. |
| `GET /browser`, `POST /browser` | A browser asks to be approved. It receives a device cookie and a short pairing code to read to the operator. It cannot approve itself. |
| `GET /enroll`, `POST /enroll` | A person holding an enrolment code (given by the operator) starts the one provider sign-in that records a pending pairing. The code is posted in the body, never placed in a URL. |

The provider-facing pages are minimal HTML with no script and no inline style (the existing response headers, `Content-Security-Policy: default-src 'none'`, stay). `POST` routes require the exact `Origin`, as the existing unsafe routes do. All routes apply the existing `request_guard` (TLS, exact host) and the existing rate limiter (`identity.attempt`).

### Cookies

- Session cookie: the existing `__Host-butler_session` (Secure, HttpOnly, SameSite=Strict, Path=/), created by the same function that password sign-in uses. CSRF stays exactly the existing flow: the single-page application calls `POST /api/v1/auth/session` and receives the CSRF value; the callback never returns one.
- Device cookie `__Host-butler_browser`: Secure, HttpOnly, SameSite=Lax (it must accompany the provider's cross-site redirect back), Path=/, 180 days. Only its SHA-256 is stored.
- Transaction cookie `__Host-butler_oidc`: Secure, HttpOnly, SameSite=Lax, Path=/, ten minutes, deleted by the callback. Only its SHA-256 is stored; a callback with another browser's state is refused.

### Older sessions across the callback

The `Strict` session cookie is not sent on the provider's cross-site redirect, so the callback usually cannot see the session the browser already holds. `GET /login` is a same-site navigation (the sign-in link on the page, or a typed address), so it does see it: it stores only the SHA-256 of that cookie on the transaction (`oidc_transactions.prior_session_hash`, set at insert, never changed, null when there is no cookie or one longer than 128 characters). On a **successful** callback, in the same database transaction that creates the new session, the application revokes: the session of a cookie that reached the callback (shared-site case), the session identified by `prior_session_hash` (whoever it belonged to: a different account's session is ended, never inherited) and every not yet revoked session earlier opened through the same approved browser (`oidc_sessions`). Sessions of other approved browsers are untouched. A refused or failed callback (unlinked, wrong browser, token failure, replay, outage) reaches none of this: it revokes nothing and leaves the older session alone, so a failed attempt cannot sign a person out. A callback cannot choose which session to revoke: the hash comes only from the cookie the same browser sent when it started, bound to its own single-use transaction. Existing `revoked_at` handling means a revoked session stays revoked on refresh and after a restart.

### Sign-in screen (desktop and phone)

The single-page application asks `GET /api/v1/auth/oidc/status` once on load (HTTPS only) and, only when it answers `enabled`, shows a "Household provider" section under the unchanged local password form while nobody is signed in. An approved browser sees a "Sign in with the household provider" link; any other browser sees "Request approval for this browser" (or "Show my approval code" once pending) and a "Link my account" link. They are plain links that navigate to the API pages, not scripted requests, so the browser sends the session cookie along (needed for the older-session handling above) and the application stores nothing: no token, code or state in the page, local storage or session storage. The callback redirects to `/`, and the page bootstraps its CSRF value with the existing `POST /api/v1/auth/session`. While the feature is off, on any failure of the status call or on an unexpected answer, the section is not shown and local sign-in is exactly as before. On a narrow screen the links stack at full width with a tap height of at least 44 px and the page must not scroll sideways. The provider's own page and the Butler approval, enrolment and refusal pages are server-rendered HTML (no script, no style) and use the viewport meta tag.

### Transaction rules (`GET /callback`)

The query carries `code` and `state` (or `error`). In one committed transaction the application looks up the state hash, compares the transaction cookie hash, requires an unexpired, unconsumed transaction and the configured environment, and marks it consumed (the PKCE verifier is cleared in the same statement). Only then does it contact the provider. A replayed, expired, unknown or foreign-cookie state therefore fails before any network call, and a provider failure after consumption cannot be retried with the same transaction.

Token verification fails closed on: provider contact failure or timeout, non-HTTPS endpoint, discovery `issuer` different from the configured issuer, missing or non-S256 PKCE support while required, non-JSON or oversize response, bad signature, unsupported algorithm (including `none` and `HS*`), wrong issuer, wrong audience, `azp` other than the client when several audiences are present, wrong nonce, missing or expired `exp`, missing or empty `sub`, a key set without the signing key. The access token and refresh token are never read, stored or logged. The authorization code and state arrive in the callback's query string, so the application removes them from its own access log: a filter (`backend/app/log_redaction.py`) on the `uvicorn.access` logger rewrites any `/api/v1/auth/` request target to its path plus `?[redacted]`; the request itself is untouched. The bundled Caddy writes no access log and the web server never sees `/api/`. A reverse proxy in front of Butler on a real host is outside this slice: it must not log query strings on that path, and that is verified in the separate host rehearsal, not here. The code is in any case single use and useless without the PKCE verifier and the client secret. Raw tokens, codes, secrets and subjects never appear in audit rows or logs; audit rows hold fixed reason codes and a 12-character digest prefix of the subject.

### Login outcome

After a verified token the application resolves `(issuer, subject)` against **active** rows of `oidc_links` only. Then, in this order: the link exists; the linked user is active; the transaction's browser is approved, not revoked, and belongs to that same user. Any miss is one uniform 403 "Access denied" page (the reason is only in the audit row), with no session, no cookie and no new row except the audit event. There is no code path that creates a user, a link or a browser approval from the callback. On success a normal `auth_sessions` row is created by the shared function (which also revokes the session of an old cookie, when the cookie does reach the callback), a row in `oidc_sessions` ties it to the link and the browser, and the response is a 303 to `/` carrying the session cookie. Scopes and memberships are read exactly as for a password session; nothing in the provider token is a permission.

### Enrolment and local confirmation

1. The local operator runs `python -m app.oidc_admin enroll --slug <existing account>`. A single-use enrolment code (high entropy, shown once, stored only as a hash) bound to that account and to the environment, valid for 15 minutes, is created.
2. The person opens `/api/v1/auth/oidc/enroll` on the Butler origin, enters the code and signs in with the provider. The `POST` consumes the code (open to started) and starts a transaction bound to it. The callback records the verified `(issuer, subject)` and a short display hint (provider display name or username, trimmed) on the enrolment (started to pending). It creates no link, no session and no user.
3. The operator runs `oidc_admin pairings` to see pending pairings (account, hint, issuer, subject digest) and `oidc_admin confirm-link --enrollment <id>` after checking that it is the right person. Only this command inserts into `oidc_links`. An account that already holds an active link is refused unless `--replace` is given; `--replace` revokes the old link and every session opened through it in the same transaction. A subject already linked to another account is always refused.
4. `oidc_admin revoke-link --slug <account>` revokes the active link and its sessions.

### Browser approval

`POST /browser` stores a pending browser (cookie hash, pairing code, 30 minute pending window; at most 50 unexpired pending rows, counted under the same rate limit). The operator runs `oidc_admin browsers`, then `oidc_admin approve-browser --code <code> --slug <account> --label <text>`. The approval binds that device cookie to that account; the same browser cannot be approved for two accounts. `oidc_admin revoke-browser --id <id>` revokes it and every session opened from it in the same transaction. An approved browser is valid for 180 days after its last successful sign-in (O7, below). A revoked, expired or unknown cookie never regains access by clearing state: it must be approved again, and a login with an unapproved browser is refused before the provider is contacted.

### What does not change

Local sign-in, password hashing, session lifetime (8 hours, 30 minutes idle), session resolution (`identity.resolve`, including the user's active flag), scope memberships and the checks every route makes, approvals, the `parents_child` and journal-membership checks, rate limiting, the response headers, the audit table shape. Revocation relies only on the existing `auth_sessions.revoked_at`, so a revoked session cannot return on refresh. No new scope, role or permission is created and no scope is derived from the provider. The operator interface is the local administration command (as `app.manage`), not a web route.

## Data that leaves the private environment

Only the authorization redirect, the code exchange and the discovery and key-set fetches go to the configured provider origin. They carry the client id, the client secret (token endpoint only), the one-time code, the PKCE verifier, the state and nonce. No Butler record, scope, family or document data is sent. The provider sees which person signs in; that is inherent.

## Database change (awaits owner approval; not applied anywhere)

Provisional migration `backend/alembic/versions/r122_oidc_pairing.py`, revision `r122_oidc_pairing`, on top of `0056_background_ocr_jobs`. Spec 121 already uses `0057`; the label and chain position must be re-threaded against reconciled main when published. **The migration, its table privileges and the runtime-role grants below are the author's proposal. They await the owner's approval and are not to be applied to any non-disposable database before then.**

New tables, all in `public`, none holding a token, password, secret or provider payload:

| Table | Holds | Written by |
|---|---|---|
| `oidc_links` | account, issuer, subject, `revoked_at` | owner connection only |
| `oidc_enrollments` | account, environment, code hash, state, pending issuer/subject/hint, expiry | owner inserts and confirms; runtime moves open to started to pending |
| `oidc_transactions` | state hash, nonce hash, PKCE verifier (cleared on use), cookie hash, purpose, expiry, consumed time | runtime |
| `oidc_browsers` | device cookie hash, pairing code, account, label, state | runtime inserts pending rows; owner approves and revokes; runtime renews `last_signin_at` on a sign-in (O7) |
| `oidc_sessions` | session, link, browser | runtime inserts |

`oidc_transactions` also holds `prior_session_hash` (nullable, 64 characters; part of the transaction's immutable identity under the seal trigger). It is written by the existing `INSERT` privilege, so the grants below do not change.

Constraints and seals (PostgreSQL): at most one active link per `(issuer, subject)` and per account (partial unique indexes); unique state, code and cookie hashes; closed state sets with `CHECK`s; a trigger forbids `DELETE` and `TRUNCATE` on links, enrolments and browsers, makes link identity immutable (only `revoked_at`, once), closes the enrolment and browser transition sets and allows browser inserts only as pending without an account.

**Runtime role privileges (new, for review before real use).** `butler_runtime` gets: `SELECT` on `oidc_links`; `SELECT` and column-limited `UPDATE (state, pending_issuer, pending_subject, pending_hint, recorded_at)` on `oidc_enrollments` (no `INSERT`, no `DELETE`); `SELECT, INSERT` and `UPDATE (consumed_at, code_verifier)` on `oidc_transactions`; `SELECT, INSERT` and column-limited `UPDATE (last_signin_at)` on `oidc_browsers` (no other `UPDATE`; added for O7, see the O7 section); `SELECT, INSERT` on `oidc_sessions`. It has no `INSERT` or `UPDATE` on `oidc_links`, so a compromised application role can record a pending pairing or a pending browser, which only the local operator can turn into access, but cannot grant itself any. This is a new write surface reachable before authentication (pending browser rows and rate-limit rows); it is bounded by the rate limit, the pending cap and expiry, and is flagged for the owner's review as a new runtime privilege.

Downgrade refuses, changing nothing, while any link, any pending or confirmed pairing, any approved or revoked browser, or any `oidc_sessions` row exists (live identity data is never discarded); open, started or cancelled enrolments, pending browsers and transactions hold no identity and are dropped with the tables, then the trigger functions are dropped. Rollback in operation is turning the flag off, which needs no migration change. Negative and actual disposable PostgreSQL proof is specified in the test requirements and is **not run** where this was authored.

## Clarifications

Answered from the slice brief, the A1 plan or the linking procedure, so not open:

- Feature off by default, exact `/api/v1/auth/oidc/callback`, a maintained locked library: required by the slice brief.
- Link only through a local operator, per account, with local confirmation; no self-approval and no unlinked login: linking procedure steps 2-4.
- Browsers approved separately and per account; revoking invalidates sessions: linking procedure step 6.
- Existing scopes, membership, CSRF and session boundary reused: slice brief.
- Failed callbacks grant nothing and log no credential or raw token: A1 plan, case 2.
- PKCE preserved where the provider supports it: A1 plan, case 2. Implemented as required unless explicitly switched off.

## Open questions (not answered by the owner)

1. Approval of the migration, its constraints and the runtime-role grants above, and of the new unauthenticated write surface (pending browser rows). Implemented as proposed; applied nowhere.
2. Whether the real provider can be made to require MFA and whether it advertises S256, a `jwks_uri` and the claims used. Nothing here was checked against a real provider; only a fake provider was used. No `acr` or `amr` check is made.
3. Whether the real provider uses `client_secret_basic` or `client_secret_post`. Implemented: basic unless discovery advertises only post.
4. Whether an account may hold more than one provider identity or a browser may be approved for more than one account. Implemented: one active link per account, one account per browser.
5. ~~Whether approved browsers should expire.~~ **Answered by the owner on 24 December 2026 (O7):** an approved browser expires 180 days after its last successful sign-in and is renewed on use; the database enforces it and the device cookie is renewed too. Implemented in the O7 slice (section below). Still open inside it: the migration and grant changes that carry it await owner approval (question 1), and whether 180 days is also wanted as the age of a pending request's cookie is not asked (a pending row lives 30 minutes; the cookie age follows the 180 days). Sessions keep their existing 8 hour and 30 minute idle limits.
6. Whether the local operator interface should be a protected web page. Implemented: the administration command on the privileged connection, like `app.manage`; no web operator route exists.
7. Whether the interface should show a "sign in with the provider" button. Implemented in this slice as plain links on the sign-in screen (see Sign-in screen); the owner has not reviewed the wording or the placement. There is still no web operator page.
8. Whether to adopt `httpx2` when it is locked. Not done. (`joserfc` is now declared directly.)
9. Whether `family_alpha` may enable the flag at all before the owner's cutover decision. Implemented: allowed by configuration, off by default; nothing enables it.
10. Whether the recorded browser phase (below) is sufficient before A5, or the host rehearsal must also run it. The phase exists and is switched on in `scripts/test-containers.sh`; it has not been run by the author.
11. Whether a real provider behind a private certificate authority is to be trusted, and how. `BUTLER_OIDC_CA_FILE` exists only for the disposable stack and is refused outside `development` and `test`; nothing for a real host was decided.
12. Whether signing in should end every earlier session of the same approved browser and the session held at the start, including a different account's, as implemented, or only the same account's. Implemented as the safer default; not owner-reviewed.
13. Whether `GET /status` (an unauthenticated read of the caller's own device row, rate limited at 30 requests per source per 15 minutes) is acceptable, or the sign-in screen should always show the links without it.

## Out of scope

Any frontend change other than the sign-in links, deployment on the NAS or the Mini, a real provider, real accounts, family cutover, stable edge, live Synology settings, family services, scope or permission mapping from provider groups, account auto-creation, self-service linking, provider-initiated logout, refresh tokens, userinfo calls, and any use of the access token.

## Test requirements

In-process (SQLite, no network; the provider is an `httpx.MockTransport` fake with real RSA and EC keys): default off for every route; configuration validation; exact redirect URI; authorization request content (state, nonce, S256 challenge, redirect); every token failure listed above; replayed, expired, unknown and foreign-cookie state; unlinked, disabled-user, unapproved, revoked and wrong-account-browser logins grant nothing and create no row beyond the audit event; enrolment and confirmation including single use, expiry, mismatched account and environment, conflicting subject and `--replace` with session invalidation; revocation of a link and of a browser invalidating active sessions and the next request; no token, code or secret in audit rows or log output; two parents each reaching their own scopes and the shared scope, denied the other's private scope and technical admin, with the `parents_child` scope still needing its own separate local grant (this base has no journal tables or childcare routes, so journal membership is not exercised here; sign-in adds no membership); a full desktop client and phone client sequence through the fake provider; separate origin settings and cookie names; no deprecated Authlib module imported.

Disposable PostgreSQL (fresh `ws` or `fresh_database` databases only, because links, enrolments and browsers can never be deleted): migration head and `alembic check`; the grants exactly as stated, including `INSERT` refused to the runtime role on links and `UPDATE` refused on browsers; the seal cases (delete, truncate, identity change, closed transitions, approved insert); partial unique indexes under concurrent confirmation of the same subject for two accounts and of two subjects for one account; replay of one state from two threads (one wins); sign-in through the restricted role after a restart of the application engine and refusal after link revocation; provider loss failing closed; audit rows without secrets; downgrade refused with data and succeeding when empty.

Browser and Compose (second slice): an isolated phase in `scripts/test-containers.sh` (run only with `BUTLER_BROWSER_TESTS=1` on hosted CI) starts `infra/core/oidc-fake-provider.override.yml`: the API with the feature on and a fake provider container (`scripts/oidc-fake-provider.py`) behind its own throwaway certificate authority, reachable by the API on the internal network and by the browser on a loopback port under the same name. `frontend/e2e/oidc-sign-in.spec.ts` drives a desktop and a phone (Pixel 7 profile) as separate approved browsers through: unapproved browser refused and unable to approve itself; operator approval and linking by enrolment code; sign-in, session cookie flags, no browser storage; shared update saved on one device and read on the other; each parent's private scope and technical administration denied to the other; a phone approved for one parent refused as the other; wrong nonce, wrong audience, expired token, declined sign-in, unlinked person, forged state and replayed callback granting nothing; an older session ended across a successful callback and kept across a failed one; provider unreachable failing closed with the local password path still working; revocation of a browser and of a link ending sessions, including after an API restart; the limiter still refusing a burst; and the container logs containing no callback code or state (and containing the redacted callback path). Video and trace recordings use the existing recording lane. **None of this has been run by the author** (no Docker or browser in the authoring environment); see `convergence.md`.

Locally runnable stand-ins: `backend/tests/test_oidc_fake_provider.py` starts the same fake provider script on loopback TLS and drives the application's real discovery, exchange and verification through it (no mock transport), so a fake-provider mistake is separated from a browser mistake; `backend/tests/test_oidc_rotation.py` covers session handling across the callback, the status route and log redaction in-process.

## Hosted-CI fix slice (task `t_b9adac89`)

Written from the failing hosted run 51559151696 on head `0c07e9f3`; the log data came from the task card, not from my own reading of the logs.

- **Form pages and the referrer policy.** Every API response carries `Referrer-Policy: no-referrer`. Chromium then sends `Origin: null` on a same-origin form post, and the exact-origin guard (`request_guard`) refuses it, so the two form pages (`GET /browser`, `GET /enroll`) could never be submitted by a real browser; the person saw "Access denied". Behaviour required: those two pages (only) are served with `Referrer-Policy: same-origin`, so the browser sends the real origin and the guard stays exact. Every other response, including the post answers, keeps `no-referrer`. The guard is not loosened and `Origin: null` is still refused (existing test).
- **Postgres job wall.** The integration step alone took 27m33s against a 30-minute job limit, so the restore step was cancelled. The job limit is raised to 45 minutes.
- **No database change.** No migration or grant is touched; the existing migration and grants still await owner approval.
- Open questions 1-13 above are unchanged and unanswered by the owner.

## Real-installation settings slice (task `t_3961fa49`, from head `02a1ab98`; items O1 and O3 of the owner handoff of 24 December 2026, Hermes parts only)

The handoff is an owner-forwarded review (author Claude, marked "read", not "run"); this slice's brief is called "the slice brief". Each item was reproduced by a failing test at the starting commit before any change (see `convergence.md`).

- **O1, Compose settings.** Only the fake-provider override set `BUTLER_OIDC_*`, so a real installation had no way to pass them to the API. `infra/core/compose.yml` now passes `BUTLER_OIDC_ENABLED` (default `false`), `_ISSUER`, `_CLIENT_ID`, `_CLIENT_SECRET` (default empty), `_REQUIRE_PKCE` (default `true`) and `_REDIRECT_ORIGIN` (default empty) to the `api` service only, each read from the installation's private environment. The file holds no value and no secret. `BUTLER_OIDC_CA_FILE` is deliberately not passed (it is refused outside development and test). The override files that start only workers or the disposable provider stack are unchanged.
- **The real network path is not covered.** The `api` service sits on the `app` and `data` networks, both `internal: true`, so it has no outbound route to a real provider: discovery, key fetch and the code exchange cannot succeed from a real installation. The browser phase does not show this, because its fake provider is attached to the internal network. The relay that fixes this belongs to WP-A (Claude) and is not built here. With the feature turned on in a real installation today, sign-in fails closed (the provider contact fails), as specified. Nothing was checked against a real provider or the real Synology (handoff item O2).
- **O3, redirect address.** New optional setting `BUTLER_OIDC_REDIRECT_ORIGIN`: an exact HTTPS origin (same rules as `BUTLER_AUTH_ORIGIN`: no path, query, credentials, bad port). `Settings.oidc_redirect_uri` is that origin plus the callback path, or, while blank, `BUTLER_AUTH_ORIGIN` plus the path, so every existing installation and test behaves as before. It does **not** change `request_guard`, which still accepts exactly `BUTLER_AUTH_ORIGIN`; the second accepted origin, and the rule that the external address refuses password sign-in, are WP-A and are not built here. Registering the redirect value with the provider remains the operator's step.
- **Not done, as the slice brief says:** the relay, a second origin, login limits (WP-A, WP-B), the migration rename (waits for PR #168 to merge), the real-provider checks (O2), O4 to O7.
- **Database:** no migration, grant or role is touched. The existing migration and grants still await owner approval.
- **Open questions:** 1-13 above are unchanged and unanswered by the owner. New: 14. Which external address the owner will choose, and whether the provider client will be registered for it (the redirect origin is only the mechanism).

## Sign-in limits, MFA record and pending approvals (task `t_6c20dcae`, from head `e0bdefed`; items O4, O5 and O6 of the owner handoff of 24 December 2026)

The brief is called "the slice brief". Each item was reproduced by a failing test at the starting commit (`backend/tests/test_oidc_limits.py`; see `convergence.md`).

- **O4, own limit for an approved browser.** `guarded()` counted every request on `name:<source address>`; behind the proxy that is one key for all visitors, so thirty requests from a stranger refused everybody, `/status` included. Now the key is `name:browser:<browser id>` when the device cookie matches a row whose state is `approved`, and the source address otherwise. Unknown, invented, pending and revoked cookies keep the shared key, so a cookie cannot be used to dodge or multiply the limit. The limits (30, or 10 for enrolment) and the 15 minute window are unchanged. The true visitor address arrives with WP-A and is not used here. One extra read of the browser row happens per guarded request.
- **O5, MFA recorded, not enforced.** The verified ID token's optional `acr` (first 64 printable characters) and `amr` (a list of strings, at most 8, each at most 64 characters) are carried on the identity. The `oidc.login` audit row's metadata gains `mfa_reported` (true when `amr` contains `mfa` or at least two different methods), `acr` and `amr`. This is a record of what the provider said; Butler does not check it is true, does not refuse a sign-in without it, and makes no claim that MFA was performed. A missing, mistyped or odd claim is recorded as not reported and never blocks. **Owner condition (not enforced by Butler):** two-factor sign-in is to be required on the NAS (provider) accounts, at the provider. Nothing was checked against a real provider; whether the real provider emits `acr` or `amr` at all is unknown (open question 2).
- **O6, clearing pending requests.** New operator command `clear-pending` (`python -m app.oidc_admin --environment <env> clear-pending`, same connection rules as the other actions). It moves every `pending` browser to `revoked` (an allowed transition of the existing seal; rows are never deleted) and writes one `oidc.pending_cleared` audit row with the count. Approved browsers and sessions are untouched. The cap counts pending rows only, so the next request is accepted at once. A person whose pending request was cleared sees "no longer approved" and must request again from a new cookie (clear cookies or use the page). The second option in the handoff, an operator-opened approval window, is not built: it is a larger change to the unauthenticated surface.
- **Database:** no migration, column, grant or trigger change is needed: the command uses only the existing `pending -> revoked` transition and the existing audit table, on the owner connection like the other commands. Nothing beyond `r122` is added. The migration and grants still await owner approval.
- **O7, approved-browser expiry:** not implemented; an owner decision (open question 5 stands: no expiry). The handoff proposes 180 days, matching the cookie, renewed on use. That would need a column (for example `last_used_at`) and a seal change in a migration: a schema change listed here, not made.
- **Open questions:** 1-14 unchanged and unanswered by the owner. New: 15. Whether the owner wants the approval-window variant of O6 instead of, or as well as, the clear command. 16. Whether `mfa_reported` as defined (an `mfa` entry or two different methods in `amr`) matches what the real provider emits.

## Read-only provider check (task `t_e3b374cf`, from head `d62cdcf`; item O2 of the owner handoff of 24 December 2026)

The slice brief asks for a small script the owner runs against the real Synology sign-in service. The code requires seven properties of the provider; until now nothing showed whether the NAS has them. No application behaviour, route, setting, migration or grant changes.

**Behaviour.** `scripts/oidc-provider-check.py` prints one line per point: `pass`, `fail` or `not checked`. It reads the same `BUTLER_OIDC_*` names as the application, asks for the client secret hidden when it is not set, and never prints a secret, token, code, state, nonce, subject or claim value. It imports nothing from the application and does not touch the application's nonce check; it makes its own, exact comparison. Without `--sign-in` it fetches discovery only (points 1, 2, 6). With `--sign-in` it prints an authorization address (own state, nonce and PKCE verifier), the owner signs in by hand with a test account and pastes the address the browser lands on; the script then does one code exchange with `client_secret_basic` and verifies the ID token against the key set.

| Point | Result rule |
|---|---|
| 1 issuer | `pass` only when discovery's `issuer` equals the configured one exactly (a trailing slash differs) |
| 2 S256 | `pass` when `code_challenge_methods_supported` lists `S256` |
| 3 nonce | `pass` only when the token's nonce equals the one sent; a missing or different nonce is `fail`; no relaxation |
| 4 claims | `pass` when `iat`, `exp`, `sub` are present, `aud` holds the client id, and the token is signed RS256 or ES256 by a key in the key set |
| 5 sub stability | always `not checked`: it needs two sign-ins and a rename or recreation, done by hand |
| 6 certificate | `pass` when discovery is reached with the library's public trust store; `fail` on an untrusted certificate; always `not checked` with `--test-ca-file` |
| 7 client_secret_basic | `pass` when the exchange with HTTP Basic succeeds; `fail` on `invalid_client` or 401 |

Anything the script could not reach is `not checked`, never `pass`. Exit status 0 (no failure), 1 (a failure), 2 (missing settings). `--test-ca-file` exists only so the tests can trust the fake provider's throwaway authority. The only network contact is the configured provider; redirects are refused and the environment's proxy settings are ignored.

**Tested against the fake provider only** (`backend/tests/test_oidc_provider_check.py`, loopback TLS, no real NAS). The owner's own run against the real provider has not happened and is the whole point of this item.

**Open questions (not answered by the owner).** 17: is a pasted browser address acceptable for the owner, or should the script receive the callback another way? 18: point 5 by hand only, or should the script keep a digest of the subject between runs in a file the owner names? 19: the script trusts the HTTP library's public store, not the Mac's keychain; if the NAS certificate is trusted only by the Mac, point 6 can read `fail` although a browser accepts it.

## Approved browsers expire after 180 days, renewed on use (task `t_94c9db94`, from head `a2e5103`; item O7 of the owner handoff of 24 December 2026)

**Owner decision (answers question 5).** An approved browser expires 180 days after its last successful sign-in. The database enforces it and the device cookie is renewed too. An expired browser must be approved again and holds no live session. The decision is a product decision; it does not approve the migration or grants below.

**Behaviour.**
- `oidc_browsers.last_signin_at` (new, nullable). The approval sets it to the approval time; each successful callback moves it forward to that sign-in. A browser is valid while `now < last_signin_at + 180 days`; the instant of expiry is already expired. Expiry is computed, not a stored state, so nothing has to run to expire a browser.
- Renewal happens only on a completed sign-in (link found, account active, browser approved for that account and not expired, session opened), in the same transaction as the session. A refused sign-in, a stranger's request or the status page renews nothing.
- The callback response sets the device cookie again (same value, `Max-Age` 180 days, same attributes), only when the cookie the browser sent matches the row.
- An expired browser: `GET /login` refuses before the provider is contacted; a callback started earlier and finishing after expiry is refused; both give the same uniform 403 page as any other denial and create no session, cookie or row except the audit event, whose reason is `browser_expired` (an unapproved one is `browser_unapproved`). `GET /status` reports `unknown` so the screen offers a new request. `POST /browser` with the expired cookie records a **new** pending row with a **new** device cookie; the old row is left as it is and can never be approved again (its pairing code is refused as unknown). It earns no own rate-limit key. The operator's `browsers` lists it as `expired` with its expiry date, and `revoke-browser` still works on it.
- A revoked browser stays revoked: no renewal, no path back to approved (the seal's transition set is unchanged for it).
- "Holds no live session": a session lasts at most 8 hours from a sign-in, which also renews the browser, so no session of a browser can outlive the browser's expiry. No extra check was added to session resolution.

**Database change (awaits owner approval; applied nowhere).** Edited in place in the unmerged `r122_oidc_pairing.py` (same revision name and position). For review, every change:
1. New column `oidc_browsers.last_signin_at timestamptz NULL`.
2. `ck_oidc_browser_shape` extended: pending requires `last_signin_at IS NULL`; approved requires it not null and `>= approved_at`.
3. Browser trigger `butler_seal_oidc_browser`: adds the transition approved to approved (only `last_signin_at` can differ, since account, label and approval time are already immutable); an approval must set `last_signin_at = approved_at`; a revocation must keep `last_signin_at`; a renewal is refused if it moves backwards, is more than 5 minutes ahead of the database clock, or the browser's expiry (`last_signin_at + 180 days`) has already passed by the database clock.
4. New trigger `butler_seal_oidc_session` (function and trigger, `BEFORE INSERT ON oidc_sessions`): refuses a session label for a browser that is not approved or has expired by the database clock. This is what makes the database, not only the application, refuse a sign-in on an expired browser. It adds one trigger to a table that had none.
5. Downgrade also drops the new function; the refusal guard is unchanged.
6. **Grant (new): `GRANT UPDATE (last_signin_at) ON public.oidc_browsers TO butler_runtime`** in `runtime_role.py`. This is the narrowest possible: one column, no table-level `UPDATE`, no `DELETE`. The role still cannot approve, revoke, relabel or re-assign a browser, and cannot renew an expired one (trigger). Before this the role had `SELECT, INSERT` only on that table.
The number 180 appears in the trigger SQL and in `BROWSER_LIFETIME`; a test fails if they differ. Rejected: a stored `expires_at` extended by the runtime role (wider write surface, the existing `expires_at` is the pending window and is immutable); a new `expired` state written by the role (needs `state` update privilege, which would let a compromised role also approve); a scheduled job to expire rows (something else that can fail silently); expiring by editing the old row back to pending (the seal forbids it and it would keep a cookie hash that already left the household's control for 180 days).

**Residual risk, stated.** The 5-minute and expiry checks use the database clock; a runtime role that is compromised can still renew a *valid* browser repeatedly or push `last_signin_at` up to 5 minutes ahead. It cannot revive an expired one, approve one, or touch another column.

**Tested (see `convergence.md` for results).** `backend/tests/test_oidc_expiry.py` (in-process, clock moved): approval starts the clock; boundary at 180 days minus 1 second, exactly 180 days and plus 1 second; renewal moves the window; cookie renewed with the same value and `Max-Age`; refused sign-in renews nothing; expired gives the same 403 body as an unlinked account, no session and reason `browser_expired`, including a callback started before expiry; no live session at expiry; status `unknown`; new request and new cookie, old row not re-approvable; revoked stays revoked and is not renewed; a second device keeps its own clock; the operator list. `test_oidc_migration.py`: SQL shape, 180 in both places, the six grants. `integration/test_oidc_postgres.py` (PostgreSQL, **not run here**): grants exact (one column), renewal on the restricted role, expired refused and approved again, trigger refusals (backward, future, expired, revoked, session label), owner approval and revocation rules; all in the fresh-database `ws` fixture.

**Open questions (not answered by the owner).** 20: is 180 days measured from the last *successful sign-in* only, as built, or should a session refresh (an 8 hour session lasts less than a day) also count? Built: sign-in only. 21: the approving operator is not reminded before a browser expires; should `browsers` warn in the last 14 days? Not built. 22: the screen offers a new request on expiry without saying that it expired; wording not owner-reviewed. 23: should the owner connection be able to re-approve an expired browser in place (keeping its cookie) instead of a new request? Not built: it needs a seal change.

## Restart test made diagnosable (task `t_1603d148`; test files only, cause unproven)

**Observed.** Hosted run 51636051220 at `d62cdcf`: the test "revoking a link ends the session, and a restart of the API keeps it ended" failed at its navigation to `/api/v1/auth/oidc/login` with `net::ERR_CERT_AUTHORITY_INVALID`, just after `/` had loaded normally. Twelve tests passed before it; two never ran. **Cause unknown.** The A1Claude measurement on the Mini (Compose 5.8.1) found that `restart api`, `up -d --wait api` (both `--no-deps`) and pause/unpause of `fake_idp` leave its container id, start time and `ca.crt` unchanged, so the theory "the restart recreates the fake provider and its CA" is **not confirmed**; the hosted Compose version may behave differently.

**Change (tests only; no product code, no migration, no grant).**
1. Both Compose calls of the restart now carry `--no-deps` (owner-approved, harmless). This is not claimed as the fix.
2. In that test, before and after the restart, the test prints (`[restart-diagnosis]` lines) and compares: container id and `State.StartedAt` of `fake_idp`, `api` and `caddy`; the SHA-256 of the certificate actually served on `127.0.0.1:19443` (name `idp.localhost`) and on the Butler HTTPS port, read by a Node TLS connection that **verifies** against the CA copy the browser was given and sends no data (if verification fails, the error code is printed and the certificate is read from the failed handshake when Node allows it, otherwise "no certificate readable"); the SHA-256 of `ca.crt` inside the `fake_idp` container (copied to a temporary directory outside the worktree) and of the two CA copies the browser was given. On a navigation failure a third snapshot is printed, and every failed request prints its origin and path only (no query string, code or state). Certificate checks are never disabled, in the browser or in the inspection.
3. The enrolment limiter test fetches from `/`. That page is served by nginx (`frontend/nginx.conf`) with `connect-src 'self'`, and Caddy adds no policy of its own, so a same-origin fetch to `/api/v1/auth/oidc/enroll` is allowed. Left unchanged; the `default-src 'none'` page that forced the earlier change is the API's own 403 page, which this test does not visit.
4. The log test now fails if the `api`, `caddy` or `fake_idp` container has a different id than at the start of the run (recorded in a `beforeAll`), so it cannot pass on the empty logs of a recreated container.

**Open questions (not answered by the owner).** 24: if the next hosted run shows the provider certificate or CA changing, which part is to be changed (compose, the phase script or the test)? Not decided. 25: `docker compose restart --no-deps` needs a Compose version that supports the flag; the hosted version has not been checked, and an older one would fail the test at that call.

## Ninth slice: sign-in status reply read on every path (task `t_c0daceb4`, base `919d35b`)

**Defect (product, not a flake).** `getOidcStatus` in `frontend/src/oidc-api.ts` returned on `!response.ok` without reading the reply. While the feature is off the API answers 404; Chromium keeps such an unread request open, so the page never becomes network-idle and `calendars.spec.ts:68` timed out at reload. Found by A1Claude (receipt `122-a1claude-reload-hang`), not reproduced by me (no browser here).

**Change.** The function reads the reply text before looking at the status, then parses it; any failure still returns `null`. Nothing else changes. `calendars.spec.ts` untouched. No migration, grant or backend change.

**Open (not answered by the owner / not checked).** 26: whether cancelling the body (`response.body?.cancel()`) would also leave nothing open was not tested; reading it is the option A1Claude proved, so it was used.
