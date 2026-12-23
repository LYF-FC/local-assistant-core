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
