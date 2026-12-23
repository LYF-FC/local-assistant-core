# Spec 122 (provisional number): OIDC sign-in with locally confirmed account links and separately approved browsers

Follows spec 001 (identity and scopes), spec 118 (local account provisioning) and the existing session and CSRF boundary in `backend/app/identity.py` and `auth_routes.py`. Synthetic data and a fake provider only. No deployment, production access, live provider, real family identity or merge. This document claims no gate acceptance and no status change.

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

`BUTLER_OIDC_ENABLED` defaults to `false`. While it is false every route below answers 404 with no session, no cookie, no database write and no provider contact. `BUTLER_OIDC_ENABLED=true` is accepted only in `development`, `test` and `family_alpha` (`staging` and `production` are already refused by the application) and requires `BUTLER_OIDC_ISSUER` (exact `https` URL, no query, fragment or credentials), `BUTLER_OIDC_CLIENT_ID` and `BUTLER_OIDC_CLIENT_SECRET` (a `SecretStr`, never shown or audited). The redirect URI is derived, never configured: `BUTLER_AUTH_ORIGIN` + `/api/v1/auth/oidc/callback`, exactly, with no trailing slash. A separate synthetic origin therefore always has its own redirect URI, client, secret, cookies and database. `BUTLER_OIDC_REQUIRE_PKCE` defaults to `true`.

### Library

The provider exchange is the maintained locked library stack, used through its supported, non-deprecated parts:

- `joserfc` verifies the ID token (signature, algorithm allow-list `RS256` and `ES256` only, `iss`, `aud`, `exp`, `iat`, `nonce`, `azp`), against the key set fetched from the provider's `jwks_uri`;
- `authlib` supplies the PKCE S256 challenge (`authlib.oauth2.rfc7636`) and the token generator (`authlib.common.security`);
- the back channel (discovery, key set, token endpoint) is the project's own `httpx`: HTTPS only, redirects refused, five second timeout, size limits, certificate verification on.

Authlib 1.10.0 deprecates its own `httpx` integration (it asks for `httpx2`, which is not locked) and its `authlib.jose` module (it asks for `joserfc`). Neither deprecated module is imported. Importing any module that emits an `AuthlibDeprecationWarning` fails a test. `joserfc` 1.8.0 is locked today only as Authlib's own dependency. Importing it directly without declaring it is a maintenance gap: declaring it in `backend/pyproject.toml` needs a `uv lock` run, which is a separate maintenance command named to A1 and **not** run here (see Open questions 8).

### Routes (`backend/app/oidc_routes.py`, prefix `/api/v1/auth/oidc`)

| Route | Purpose |
|---|---|
| `GET /login` | Starts a sign-in. Needs the device cookie of an **approved** browser, else 403 before any provider contact. Records a transaction (state, nonce, PKCE verifier) bound to a short-lived pre-login cookie and redirects (303) to the provider's authorization endpoint. |
| `GET /callback` | The only redirect URI. Consumes the transaction exactly once, exchanges the code, verifies the ID token and then either opens a session (login) or records a pending pairing (enrolment). |
| `GET /browser`, `POST /browser` | A browser asks to be approved. It receives a device cookie and a short pairing code to read to the operator. It cannot approve itself. |
| `GET /enroll`, `POST /enroll` | A person holding an enrolment code (given by the operator) starts the one provider sign-in that records a pending pairing. The code is posted in the body, never placed in a URL. |

The pages are minimal HTML with no script and no inline style (the existing response headers, `Content-Security-Policy: default-src 'none'`, stay). `POST` routes require the exact `Origin`, as the existing unsafe routes do. All routes apply the existing `request_guard` (TLS, exact host) and the existing rate limiter (`identity.attempt`).

### Cookies

- Session cookie: the existing `__Host-butler_session` (Secure, HttpOnly, SameSite=Strict, Path=/), created by the same function that password sign-in uses. CSRF stays exactly the existing flow: the single-page application calls `POST /api/v1/auth/session` and receives the CSRF value; the callback never returns one.
- Device cookie `__Host-butler_browser`: Secure, HttpOnly, SameSite=Lax (it must accompany the provider's cross-site redirect back), Path=/, 180 days. Only its SHA-256 is stored.
- Transaction cookie `__Host-butler_oidc`: Secure, HttpOnly, SameSite=Lax, Path=/, ten minutes, deleted by the callback. Only its SHA-256 is stored; a callback with another browser's state is refused.

### Transaction rules (`GET /callback`)

The query carries `code` and `state` (or `error`). In one committed transaction the application looks up the state hash, compares the transaction cookie hash, requires an unexpired, unconsumed transaction and the configured environment, and marks it consumed (the PKCE verifier is cleared in the same statement). Only then does it contact the provider. A replayed, expired, unknown or foreign-cookie state therefore fails before any network call, and a provider failure after consumption cannot be retried with the same transaction.

Token verification fails closed on: provider contact failure or timeout, non-HTTPS endpoint, discovery `issuer` different from the configured issuer, missing or non-S256 PKCE support while required, non-JSON or oversize response, bad signature, unsupported algorithm (including `none` and `HS*`), wrong issuer, wrong audience, `azp` other than the client when several audiences are present, wrong nonce, missing or expired `exp`, missing or empty `sub`, a key set without the signing key. The access token and refresh token are never read, stored or logged. The authorization code does appear in a deployment's access log as the callback's query string; it is single use and useless without the PKCE verifier and the client secret, and the log must be kept private. Raw tokens, codes, secrets and subjects never appear in audit rows or logs; audit rows hold fixed reason codes and a 12-character digest prefix of the subject.

### Login outcome

After a verified token the application resolves `(issuer, subject)` against **active** rows of `oidc_links` only. Then, in this order: the link exists; the linked user is active; the transaction's browser is approved, not revoked, and belongs to that same user. Any miss is one uniform 403 "Access denied" page (the reason is only in the audit row), with no session, no cookie and no new row except the audit event. There is no code path that creates a user, a link or a browser approval from the callback. On success a normal `auth_sessions` row is created by the shared function (which also revokes the session of an old cookie), a row in `oidc_sessions` ties it to the link and the browser, and the response is a 303 to `/` carrying the session cookie. Scopes and memberships are read exactly as for a password session; nothing in the provider token is a permission.

### Enrolment and local confirmation

1. The local operator runs `python -m app.oidc_admin enroll --slug <existing account>`. A single-use enrolment code (high entropy, shown once, stored only as a hash) bound to that account and to the environment, valid for 15 minutes, is created.
2. The person opens `/api/v1/auth/oidc/enroll` on the Butler origin, enters the code and signs in with the provider. The `POST` consumes the code (open to started) and starts a transaction bound to it. The callback records the verified `(issuer, subject)` and a short display hint (provider display name or username, trimmed) on the enrolment (started to pending). It creates no link, no session and no user.
3. The operator runs `oidc_admin pairings` to see pending pairings (account, hint, issuer, subject digest) and `oidc_admin confirm-link --enrollment <id>` after checking that it is the right person. Only this command inserts into `oidc_links`. An account that already holds an active link is refused unless `--replace` is given; `--replace` revokes the old link and every session opened through it in the same transaction. A subject already linked to another account is always refused.
4. `oidc_admin revoke-link --slug <account>` revokes the active link and its sessions.

### Browser approval

`POST /browser` stores a pending browser (cookie hash, pairing code, 30 minute pending window; at most 50 unexpired pending rows, counted under the same rate limit). The operator runs `oidc_admin browsers`, then `oidc_admin approve-browser --code <code> --slug <account> --label <text>`. The approval binds that device cookie to that account; the same browser cannot be approved for two accounts. `oidc_admin revoke-browser --id <id>` revokes it and every session opened from it in the same transaction. A revoked or unknown cookie never regains access by clearing state: it must be approved again, and a login with an unapproved browser is refused before the provider is contacted.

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
| `oidc_browsers` | device cookie hash, pairing code, account, label, state | runtime inserts pending rows; owner approves and revokes |
| `oidc_sessions` | session, link, browser | runtime inserts |

Constraints and seals (PostgreSQL): at most one active link per `(issuer, subject)` and per account (partial unique indexes); unique state, code and cookie hashes; closed state sets with `CHECK`s; a trigger forbids `DELETE` and `TRUNCATE` on links, enrolments and browsers, makes link identity immutable (only `revoked_at`, once), closes the enrolment and browser transition sets and allows browser inserts only as pending without an account.

**Runtime role privileges (new, for review before real use).** `butler_runtime` gets: `SELECT` on `oidc_links`; `SELECT` and column-limited `UPDATE (state, pending_issuer, pending_subject, pending_hint, recorded_at)` on `oidc_enrollments` (no `INSERT`, no `DELETE`); `SELECT, INSERT` and `UPDATE (consumed_at, code_verifier)` on `oidc_transactions`; `SELECT, INSERT` on `oidc_browsers` (no `UPDATE`); `SELECT, INSERT` on `oidc_sessions`. It has no `INSERT` or `UPDATE` on `oidc_links`, so a compromised application role can record a pending pairing or a pending browser, which only the local operator can turn into access, but cannot grant itself any. This is a new write surface reachable before authentication (pending browser rows and rate-limit rows); it is bounded by the rate limit, the pending cap and expiry, and is flagged for the owner's review as a new runtime privilege.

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
5. Whether approved browsers should expire. Implemented: no expiry; they end only by revocation. Sessions keep their existing 8 hour and 30 minute idle limits.
6. Whether the local operator interface should be a protected web page. Implemented: the administration command on the privileged connection, like `app.manage`; no web operator route exists.
7. Whether the interface should show a "sign in with the provider" button. Not implemented: no frontend change. The routes are reached directly.
8. Declaring `joserfc` as a direct dependency (a `uv lock` run by A1) and whether to adopt `httpx2` when it is locked. Not done.
9. Whether `family_alpha` may enable the flag at all before the owner's cutover decision. Implemented: allowed by configuration, off by default; nothing enables it.
10. Whether a browser recording through a Compose stack with a fake provider behind TLS is required before A5. Not implemented (see Test requirements).

## Out of scope

A sign-in button or any frontend change, deployment on the NAS or the Mini, a real provider, real accounts, family cutover, stable edge, live Synology settings, family services, scope or permission mapping from provider groups, account auto-creation, self-service linking, provider-initiated logout, refresh tokens, userinfo calls, and any use of the access token.

## Test requirements

In-process (SQLite, no network; the provider is an `httpx.MockTransport` fake with real RSA and EC keys): default off for every route; configuration validation; exact redirect URI; authorization request content (state, nonce, S256 challenge, redirect); every token failure listed above; replayed, expired, unknown and foreign-cookie state; unlinked, disabled-user, unapproved, revoked and wrong-account-browser logins grant nothing and create no row beyond the audit event; enrolment and confirmation including single use, expiry, mismatched account and environment, conflicting subject and `--replace` with session invalidation; revocation of a link and of a browser invalidating active sessions and the next request; no token, code or secret in audit rows or log output; two parents each reaching their own scopes and the shared scope, denied the other's private scope and technical admin, with the `parents_child` scope still needing its own separate local grant (this base has no journal tables or childcare routes, so journal membership is not exercised here; sign-in adds no membership); a full desktop client and phone client sequence through the fake provider; separate origin settings and cookie names; no deprecated Authlib module imported.

Disposable PostgreSQL (fresh `ws` or `fresh_database` databases only, because links, enrolments and browsers can never be deleted): migration head and `alembic check`; the grants exactly as stated, including `INSERT` refused to the runtime role on links and `UPDATE` refused on browsers; the seal cases (delete, truncate, identity change, closed transitions, approved insert); partial unique indexes under concurrent confirmation of the same subject for two accounts and of two subjects for one account; replay of one state from two threads (one wins); sign-in through the restricted role after a restart of the application engine and refusal after link revocation; provider loss failing closed; audit rows without secrets; downgrade refused with data and succeeding when empty.

Browser and Compose: **not implemented** in this slice. No Compose override, fake provider container or Playwright specification was written, so `scripts/test-containers.sh` is unchanged and no recorded desktop or phone browser evidence exists. The desktop and phone sign-in sequence is exercised in-process by two separate cookie jars with different user agents (not a recording). A browser phase remains for A5.
