# OIDC sign-in with locally linked accounts (spec 122, provisional number)

Status: engineering candidate on a branch. Synthetic data and a fake provider only. Nothing here has been used with a real provider or a real account, and the migration and its database privileges await the owner's approval (see `specs/122-oidc-local-pairing/spec.md`). Values below are generic samples: `https://idp.example.test` is the provider and `https://butler.example.test` is the Butler origin.

## What it is

An optional second way to sign in. The local slug and password sign-in is unchanged and stays the recovery path. With the feature on, a person who is **linked** to an existing Butler account and who uses a browser the local operator **approved for that account** can sign in through the provider. The provider only proves who the person is. Scopes, memberships and approvals are whatever the Butler account already has; nothing is taken from the provider, and no account is ever created from a sign-in.

## Settings (off by default)

| Setting | Meaning |
|---|---|
| `BUTLER_OIDC_ENABLED` | `false` unless set. While false every OIDC route answers 404. Accepted only in `development`, `test` and `family_alpha`. |
| `BUTLER_OIDC_ISSUER` | Exact HTTPS issuer, e.g. `https://idp.example.test`. Discovery is read from `<issuer>/.well-known/openid-configuration` and its `issuer` must match exactly. |
| `BUTLER_OIDC_CLIENT_ID`, `BUTLER_OIDC_CLIENT_SECRET` | The client registered for this installation only. Keep the secret in private runtime configuration; never in Git. |
| `BUTLER_OIDC_REQUIRE_PKCE` | `true` unless set. With it, a provider that does not advertise S256 is refused. |
| `BUTLER_OIDC_CA_FILE` | Disposable test stacks only: an absolute `.pem` or `.crt` path whose authority is the only one trusted for the provider. Refused outside `development` and `test`. A real provider behind a private authority is an open owner decision. |

| `BUTLER_OIDC_REDIRECT_ORIGIN` | Blank unless set. An exact HTTPS origin (no path, query or credentials) used only to build the redirect URI. It does not change which host the application accepts (that stays `BUTLER_AUTH_ORIGIN`). |

The redirect URI is `BUTLER_OIDC_REDIRECT_ORIGIN` (when set, otherwise `BUTLER_AUTH_ORIGIN`) plus `/api/v1/auth/oidc/callback`, exactly, with no trailing slash (for the sample origin: `https://butler.example.test/api/v1/auth/oidc/callback`). The settings above are passed to the API by `infra/core/compose.yml` from the installation's private environment, all off or empty by default; the file holds no value, and the secret is never in Git. `BUTLER_OIDC_CA_FILE` is not passed to a real installation. This Compose wiring does not give the API a route to the provider; that path, and access from outside, is `infra/core/external-access.override.yml` ([owner guide](EXTERNAL_ACCESS.md)). Register exactly that value with the provider. A synthetic or preview installation uses its own origin, its own provider client and secret, its own database and its own cookies; none are shared with the stable installation.

## Operator procedure

All operator steps run on the privileged table-owning connection, as `app.manage` does. The restricted application role cannot create a link or approve a browser. `family_alpha` additionally needs `--database <exact name>` and refuses any connection that is not the table owner.

```
python -m app.oidc_admin --environment <env> <action> ...
```

1. **Approve the browser.** On the person's own phone or laptop, open the Butler sign-in page and use "Request approval for this browser" under "Household provider" (the same page as `/api/v1/auth/oidc/browser`) and press the button. The page shows a short code and the browser keeps a device cookie. Read the code to the operator, who runs `approve-browser --code <code> --slug <account> --label <text>`. `browsers` lists pending and approved browsers. A browser is approved for exactly one account.
2. **Start the link.** `enroll --slug <account>` prints a single-use code, valid 15 minutes, bound to that account and environment. Give it to the person.
3. **Person signs in at the provider.** They use "Link my account" on the sign-in page (`/api/v1/auth/oidc/enroll`), enter the code and sign in to their own provider account. This records a pending pairing and nothing else: no session, no link, no new account.
4. **Confirm.** `pairings` shows the pending pairings (account, the name the provider reported, a digest of the subject). Check it is the right person, then `confirm-link --enrollment <id>`. An account that already has a link is refused unless `--replace` is given, which also ends every session opened through the old link. A subject already linked elsewhere is always refused.
5. **Sign in.** On an approved browser the sign-in page shows "Sign in with the household provider" (`/api/v1/auth/oidc/login`). A successful callback redirects to `/`, where the application bootstraps its CSRF value exactly as after a password sign-in.

Older sessions: starting a sign-in remembers (as a hash) the session the browser holds. When the sign-in succeeds, that session, any session of the cookie that reached the callback, and every earlier session opened through the same approved browser are revoked together with the new session's creation, so the browser keeps exactly one live provider session. A refused or failed sign-in revokes nothing.

Ending access: `revoke-link --slug <account>` ends the link and every session opened through it; `revoke-browser --id <id>` ends that browser's approval and its sessions. A revoked browser stays revoked: clearing its cookies produces a new pending browser that needs a new approval.

## Check the real provider first (owner, read only)

Before anything is connected, check what the household provider (the NAS sign-in service) really does. The script `scripts/oidc-provider-check.py` only reads: discovery, the key set and one token exchange for a sign-in you do yourself. It changes nothing at the provider or in Butler, and it prints `pass`, `fail` or `not checked` for seven points, with no secret, token, code, nonce, subject or claim value. It does not touch Butler's own checks: if point 3 fails, Butler must not be changed, bring the result back.

1. Create (or use) a **test** account and a client at the provider with the redirect address Butler will use (`<origin>/api/v1/auth/oidc/callback`).
2. In a terminal on the Mac, set the settings for this one command (the secret is asked for, hidden, if you leave it out):

```
cd backend
BUTLER_OIDC_ISSUER=<exact issuer> BUTLER_OIDC_CLIENT_ID=<client id> BUTLER_OIDC_REDIRECT_ORIGIN=<origin> \
  uv run --locked python ../scripts/oidc-provider-check.py --sign-in
```

3. Open the address it prints, sign in with the test account, then copy the address in the browser bar (an error page is normal) and paste it into the terminal (hidden). Read the seven lines.

Points: 1 issuer equal to yours exactly; 2 `S256` advertised; 3 the token returns the `nonce`; 4 `iat`, `exp`, `aud`, `sub` present and RS256 or ES256; 5 `sub` stable; 6 the certificate is publicly trusted; 7 the token endpoint accepts `client_secret_basic`. Point 5 is always `not checked`: sign in twice, rename the test account, sign in again and recreate it, and compare by hand that Butler's pairing list shows the same subject digest for the same person and a different one for a recreated account. Point 6 is `pass` only without `--test-ca-file`; the script trusts the public store shipped with its HTTP library, which may differ from the Mac's own store. Without `--sign-in` only points 1, 2 and 6 are checked. Exit status: 0 when nothing failed, 1 when a point failed, 2 for missing settings.

## What is refused (and audited, with a reason code and no secret)

Unlinked provider accounts; disabled accounts; browsers that are unknown, pending, revoked, expired or approved for another account; wrong or replayed or expired state; a state presented without the browser that started it; a wrong issuer, audience, nonce, signature or algorithm; an expired token; provider outage, redirect, oversize or malformed answers; a provider that does not support S256 while it is required. Each answers a uniform "Access denied" and creates no session. The audit rows hold a digest prefix of the subject, never the subject, issuer, token, code or secret.

## Rollback and data

Turn `BUTLER_OIDC_ENABLED` off. The routes close at once; links and approvals stay in the database; password sign-in is unaffected. The migration's downgrade refuses while any link, pending or confirmed pairing, approved or revoked browser or OIDC session exists, because those are identity records that are never deleted to get around a guard.

## Known limits

- Butler's own access log shows the callback path as `/api/v1/auth/oidc/callback?[redacted]`; the code and state are not logged. A reverse proxy in front of Butler must be configured not to log the query string of that path: that is a host setting not covered here and to be checked in the host rehearsal. The code is single use and useless without the PKCE verifier and the client secret in any case.
- Butler does not check or enforce MFA. The audit row `oidc.login` records `mfa_reported`, `acr` and `amr` exactly as the provider's verified token stated them; that is a record, not proof that a second factor was used. **Owner condition:** two-factor sign-in must be required on the NAS (provider) accounts, at the provider. Whether the real provider emits these claims is unverified.
- Rate limits: an approved browser is counted on its own key, so a stranger who exhausts the shared limit (behind the proxy every visitor shares one source address) does not block it. Unknown, pending, revoked and expired browsers share the source limit.
- If pending approval requests fill the cap (50 for 30 minutes each) or are being abused, the operator runs `clear-pending`, which closes every pending request (approved browsers are untouched) and audits the count. A person whose request was closed requests approval again.
- An approved browser is valid for 180 days after its last successful sign-in (owner decision O7). Each sign-in renews both the stored time and the device cookie, so a browser in regular use never lapses. One not used for 180 days is refused with the same "Access denied" as any other browser, holds no live session, and its sign-in page offers a new approval request (a new device cookie and a new row; the old row cannot be approved again). `browsers` shows it as `expired` and gives the expiry date; `revoke-browser` still works on it. The database enforces this (migration awaiting owner approval, see the spec), so the limit does not depend on the application alone.
- The sign-in screen offers plain links only. There is no web operator page; that is an open question in the spec.
- The browser phase (desktop and phone against a fake provider in disposable containers) is in `frontend/e2e/oidc-sign-in.spec.ts`; see `specs/122-oidc-local-pairing/convergence.md` for what was and was not run.
