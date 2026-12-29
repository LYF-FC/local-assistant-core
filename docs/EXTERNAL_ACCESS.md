# Access from outside, through the Synology (spec 127)

Status: engineering only. It was tested with a fake sign-in service and a script playing the Synology. It has not run on the family installation.

```
phone ──https──> Synology reverse proxy ──https + secret──> Mac mini, port 9443 ──> Butler
                                       Butler ──relay──> Synology sign-in service
```

- Butler keeps its local address, `https://localhost:8443`, for the Mac itself. That is where a password works, as the way back in if the Synology sign-in fails.
- From outside, only the Synology sign-in works, on browsers you approved. No password is accepted.
- One more port opens, on the Mac's home network address. It answers 403 to anything that does not carry the secret known to the Synology.

## Before you start

Do not open Butler to the internet until all of these are true:

1. Login limits (spec 126) are part of the version you run.
2. `scripts/oidc-provider-check.py --sign-in` passes with a test account ([how](OIDC_ACCOUNT_LINKING.md#check-the-real-provider-first-owner-read-only)). If the `nonce` line fails, stop.
3. A backup exists and you have restored one copy ([how](BACKUP_RESTORE.md)).
4. Two-factor sign-in is required on the family's Synology accounts. Butler does not enforce it.
5. The Mac mini and the Synology have fixed addresses on the home network (a reservation in the router).

## 1. Settings on the Mac

Create the secret with `openssl rand -hex 32`. Add these lines to the private `.env` of the installation, never to Git:

| Setting | Example | Meaning |
|---|---|---|
| `BUTLER_EXTERNAL_HOST` | `butler.example.test` | The public name of Butler, without `https://` or a port. The Synology must serve it on port 443. |
| `BUTLER_LAN_ADDRESS` | `192.168.1.10` | The Mac's fixed address |
| `BUTLER_PROXY_SECRET` | 64 characters | The secret you just created |
| `BUTLER_OIDC_ENABLED` | `true` | |
| `BUTLER_OIDC_ISSUER` | `https://sso.example.test/webman/sso` | Exactly as the Synology shows it |
| `BUTLER_OIDC_CLIENT_ID`, `BUTLER_OIDC_CLIENT_SECRET` | | From the Synology's application for Butler |
| `BUTLER_PROVIDER_HOST` | `sso.example.test` | The host name inside the issuer |
| `BUTLER_PROVIDER_ADDRESS` | `192.168.1.20:443` | The Synology's home address, and the port in the issuer (443 when it shows none) |

At the Synology, the application's redirect address is `https://<BUTLER_EXTERNAL_HOST>/api/v1/auth/oidc/callback`.

The issuer's certificate must be publicly trusted, for example from Let's Encrypt.

## 2. The Synology

In **Control Panel > Login Portal > Advanced > Reverse Proxy**, create one rule:

- Source: HTTPS, `BUTLER_EXTERNAL_HOST`, port 443.
- Destination: HTTPS, the Mac's address, port 9443.
- **Custom Header**, two lines:

| Name | Value |
|---|---|
| `X-Butler-Proxy` | the secret |
| `X-Butler-Client` | `$remote_addr` |

Assign a valid certificate for the public name. Forward only port 443 from the router to the Synology. Never forward a port to the Mac.

Menu names can differ between DSM versions.

## 3. Start and check

Keep any other `-f` files your installation already uses, and add the last one:

```sh
python3 scripts/external-access-config.py .env
docker compose --env-file .env -f infra/core/compose.yml -f infra/core/external-access.override.yml up --build -d
```

macOS may ask whether Docker can accept incoming connections: allow it.

Then check, in this order:

1. On the Mac, `https://localhost:8443` still opens, and a password works.
2. On the Mac, the new port refuses you: this prints `403`. Use the public root certificate exported by `scripts/export-dev-ca.sh`.

   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' --cacert <exported root certificate> \
     --resolve <BUTLER_EXTERNAL_HOST>:9443:<Mac address> https://<BUTLER_EXTERNAL_HOST>:9443/
   ```

3. On a phone, with Wi-Fi off, the public address shows Butler with no password form.
4. Approve the phone and link the account ([steps](OIDC_ACCOUNT_LINKING.md#operator-procedure)), then sign in.

## Problems

| What you see | Likely cause |
|---|---|
| 403 with an empty page from outside | The two custom headers are missing, or the secret differs |
| "Access denied" | The public name differs from `BUTLER_EXTERNAL_HOST`, or the browser is not approved |
| "Sign-in unavailable" | `docker compose … logs provider_relay`. `unreachable`: wrong `BUTLER_PROVIDER_ADDRESS`. `closed`: the certificate or issuer is not accepted |
| Synology error page | The Mac is asleep, its address changed, or port 9443 is blocked |

## Close it again

Disable the reverse proxy rule: outside access stops at once. To close the port too, start without the last `-f` file, adding `--remove-orphans`. Local use and all data are unaffected. To change the secret, change it in `.env` and in the Synology rule, then start again.

## Limits

- The Synology does not verify the Mac's certificate, so someone who can already redirect traffic inside your home network could intercept that one hop.
- Anyone who learns the secret and is on the home network can pose as the Synology. They would still need an approved browser and a Synology sign-in.
- Every device in the family uses the public address, at home too. Your router must let home devices reach it, or the Synology's DNS must point the name to the Synology.
- Do not let the Synology log the query string of `/api/v1/auth/oidc/callback`.
