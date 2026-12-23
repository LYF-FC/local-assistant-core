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

The redirect URI is not a setting. It is `BUTLER_AUTH_ORIGIN` plus `/api/v1/auth/oidc/callback`, exactly, with no trailing slash (for the sample origin: `https://butler.example.test/api/v1/auth/oidc/callback`). Register exactly that value with the provider. A synthetic or preview installation uses its own origin, its own provider client and secret, its own database and its own cookies; none are shared with the stable installation.

## Operator procedure

All operator steps run on the privileged table-owning connection, as `app.manage` does. The restricted application role cannot create a link or approve a browser. `family_alpha` additionally needs `--database <exact name>` and refuses any connection that is not the table owner.

```
python -m app.oidc_admin --environment <env> <action> ...
```

1. **Approve the browser.** On the person's own phone or laptop, open `/api/v1/auth/oidc/browser` and press the button. The page shows a short code and the browser keeps a device cookie. Read the code to the operator, who runs `approve-browser --code <code> --slug <account> --label <text>`. `browsers` lists pending and approved browsers. A browser is approved for exactly one account.
2. **Start the link.** `enroll --slug <account>` prints a single-use code, valid 15 minutes, bound to that account and environment. Give it to the person.
3. **Person signs in at the provider.** They open `/api/v1/auth/oidc/enroll`, enter the code and sign in to their own provider account. This records a pending pairing and nothing else: no session, no link, no new account.
4. **Confirm.** `pairings` shows the pending pairings (account, the name the provider reported, a digest of the subject). Check it is the right person, then `confirm-link --enrollment <id>`. An account that already has a link is refused unless `--replace` is given, which also ends every session opened through the old link. A subject already linked elsewhere is always refused.
5. **Sign in.** On an approved browser, open `/api/v1/auth/oidc/login`. A successful callback redirects to `/`, where the application bootstraps its CSRF value exactly as after a password sign-in.

Ending access: `revoke-link --slug <account>` ends the link and every session opened through it; `revoke-browser --id <id>` ends that browser's approval and its sessions. A revoked browser stays revoked: clearing its cookies produces a new pending browser that needs a new approval.

## What is refused (and audited, with a reason code and no secret)

Unlinked provider accounts; disabled accounts; browsers that are unknown, pending, revoked or approved for another account; wrong or replayed or expired state; a state presented without the browser that started it; a wrong issuer, audience, nonce, signature or algorithm; an expired token; provider outage, redirect, oversize or malformed answers; a provider that does not support S256 while it is required. Each answers a uniform "Access denied" and creates no session. The audit rows hold a digest prefix of the subject, never the subject, issuer, token, code or secret.

## Rollback and data

Turn `BUTLER_OIDC_ENABLED` off. The routes close at once; links and approvals stay in the database; password sign-in is unaffected. The migration's downgrade refuses while any link, pending or confirmed pairing, approved or revoked browser or OIDC session exists, because those are identity records that are never deleted to get around a guard.

## Known limits

- The authorization code is visible in the deployment's access log as the callback's query string. It is single use and useless without the PKCE verifier and the client secret, but keep access logs private.
- No `acr` or `amr` (MFA) claim is checked; whether the real provider enforces MFA is unverified.
- There is no sign-in button and no web operator page; both are open questions in the spec.
