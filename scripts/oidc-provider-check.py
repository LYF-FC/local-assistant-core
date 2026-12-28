"""Read-only sign-in check for the household provider (spec 122 O2). The OWNER runs this; nothing else does.

It prints one line per point, ``pass``, ``fail`` or ``not checked``, and never a secret, token, code, nonce, subject or
claim value (claim NAMES may appear). It only reads: discovery, the key set and one token exchange for a sign-in the
owner does by hand. It creates, changes and deletes nothing at the provider and in Butler, and it imports nothing
from the application. It does NOT relax any application check: the nonce is compared exactly as the application does.

Settings come from the environment, the same names the application uses: BUTLER_OIDC_ISSUER, BUTLER_OIDC_CLIENT_ID,
BUTLER_OIDC_CLIENT_SECRET (asked for, hidden, when not set), and BUTLER_OIDC_REDIRECT_ORIGIN or BUTLER_AUTH_ORIGIN.

    uv run --locked python ../scripts/oidc-provider-check.py            # discovery points only
    uv run --locked python ../scripts/oidc-provider-check.py --sign-in  # all points a sign-in can show

``--test-ca-file`` is for the fake provider in tests only: it trusts one private authority and, because that is not
public trust, point 6 is then always ``not checked``.
"""

import argparse
import base64
import getpass
import hashlib
import secrets
import ssl
import sys
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

ALGORITHMS = ("RS256", "ES256")
TIMEOUT_SECONDS = 5.0
MAX_BODY = 64 * 1024
POINTS = {
    1: "discovery issuer equals the configured issuer exactly",
    2: "S256 is advertised",
    3: "the ID token returns the nonce that was sent",
    4: "iat, exp, aud and sub are present, signed with RS256 or ES256",
    5: "sub is stable and not reused after a rename or recreation",
    6: "the certificate is publicly trusted",
    7: "the token endpoint accepts client_secret_basic",
}
PASS, FAIL, SKIP = "pass", "fail", "not checked"


class Report:
    def __init__(self):
        self.status = {
            number: (SKIP, "no sign-in done" if number in (3, 4, 7) else "") for number in POINTS
        }
        self.status[5] = (
            SKIP,
            "needs two sign-ins and a rename; the owner checks it by hand (see the instruction)",
        )
        self.status[6] = (SKIP, "")

    def set(self, number, status, note=""):
        self.status[number] = (status, note)

    def lines(self):
        for number, text in POINTS.items():
            status, note = self.status[number]
            yield f"{number}. {status} - {text}" + (f" ({note})" if note else "")


def new_client(ca_file):
    verify = ssl.create_default_context(cafile=ca_file) if ca_file else True
    return httpx.Client(
        timeout=TIMEOUT_SECONDS, follow_redirects=False, verify=verify, trust_env=False
    )


def untrusted_certificate(error):
    seen = error
    while seen is not None:
        if isinstance(seen, ssl.SSLCertVerificationError):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


def get_json(client, url):
    response = client.get(url, headers={"Accept": "application/json"})
    body = (
        response.json()
        if response.status_code == 200 and len(response.content) <= MAX_BODY
        else None
    )
    return body if isinstance(body, dict) else None


def challenge(verifier):
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )


def discovery_points(report, document, issuer):
    if document.get("issuer") == issuer:
        report.set(1, PASS)
    else:
        report.set(
            1,
            FAIL,
            "the provider names a different issuer; copy it exactly, trailing slash included",
        )
    methods = document.get("code_challenge_methods_supported")
    if isinstance(methods, list) and "S256" in methods:
        report.set(2, PASS)
    else:
        report.set(2, FAIL, "S256 is not listed")


def token_points(report, client, document, settings, nonce, verifier, address):
    """Points 3, 4 and 7 from one real sign-in. ``address`` is the page the browser landed on."""
    target = urlsplit(address.strip())
    query = {
        key: values[0]
        for key, values in parse_qs(target.query if target.query else address.strip()).items()
    }
    if query.get("state") != settings["state"]:
        for number in (3, 4, 7):
            report.set(number, SKIP, "that address does not belong to this run; start again")
        return
    if "code" not in query:
        for number in (3, 4, 7):
            report.set(number, SKIP, "the provider returned no code (sign-in refused or cancelled)")
        return
    form = {
        "grant_type": "authorization_code",
        "code": query["code"],
        "redirect_uri": settings["redirect"],
        "code_verifier": verifier,
    }
    try:
        response = client.post(
            document["token_endpoint"],
            data=form,
            auth=httpx.BasicAuth(settings["client_id"], settings["secret"]),
            headers={"Accept": "application/json"},
        )
    except httpx.HTTPError:
        for number in (3, 4, 7):
            report.set(number, SKIP, "the token endpoint could not be reached")
        return
    if response.status_code in (400, 401) and response.headers.get("content-type", "").startswith(
        "application/json"
    ):
        error = response.json().get("error") if isinstance(response.json(), dict) else None
        if error == "invalid_client" or response.status_code == 401:
            report.set(
                7, FAIL, "the provider refused client_secret_basic; check the client id and secret"
            )
        else:
            report.set(7, SKIP, "the exchange was refused for another reason; start again")
        for number in (3, 4):
            report.set(number, SKIP, "no token was returned")
        return
    body = (
        response.json()
        if response.status_code == 200 and len(response.content) <= MAX_BODY
        else None
    )
    token = body.get("id_token") if isinstance(body, dict) else None
    if not isinstance(token, str) or not token:
        report.set(7, PASS)
        for number in (3, 4):
            report.set(number, FAIL if number == 3 else SKIP, "the answer holds no id_token")
        return
    report.set(7, PASS)
    try:
        keys = get_json(client, document["jwks_uri"])
        decoded = jwt.decode(token, KeySet.import_key_set(keys), algorithms=list(ALGORITHMS))
    except (httpx.HTTPError, JoseError, ValueError, KeyError, TypeError, AttributeError):
        report.set(3, SKIP, "the token signature could not be verified")
        report.set(4, FAIL, "not signed with RS256 or ES256 by a key in the provider's key set")
        return
    claims = decoded.claims
    nonce_claim = claims.get("nonce")
    if isinstance(nonce_claim, str) and secrets.compare_digest(nonce_claim, nonce):
        report.set(3, PASS)
    elif "nonce" not in claims:
        report.set(
            3,
            FAIL,
            "the token has no nonce; Butler refuses every sign-in then and must not be changed",
        )
    else:
        report.set(3, FAIL, "the token's nonce is not the one sent")
    problems = [name for name in ("iat", "exp", "sub") if name not in claims]
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience
    if not isinstance(audiences, list) or settings["client_id"] not in audiences:
        problems.append("aud")
    if decoded.header.get("alg") not in ALGORITHMS:
        problems.append("alg")
    if problems:
        report.set(4, FAIL, "missing or wrong: " + ", ".join(problems))
    else:
        report.set(4, PASS)


def default_ask(authorize_url):
    print(
        "\nOpen this address in your browser, sign in with the TEST account, then copy the address bar"
    )
    print("(it may show an error page; that is fine) and paste it here. Input is hidden.\n")
    print(authorize_url + "\n")
    return getpass.getpass("Address you landed on: ")


def main(argv=None, environ=None, ask=None, out=None):
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description="Read-only provider sign-in check (spec 122 O2).")
    parser.add_argument(
        "--sign-in", action="store_true", help="also do one sign-in by hand (points 3, 4, 7)"
    )
    parser.add_argument(
        "--test-ca-file", help="tests only: trust this one authority; point 6 is then not checked"
    )
    options = parser.parse_args(argv)
    environ = environ if environ is not None else {}

    def say(text=""):
        print(text, file=out)

    issuer = environ.get("BUTLER_OIDC_ISSUER", "")
    client_id = environ.get("BUTLER_OIDC_CLIENT_ID", "")
    origin = environ.get("BUTLER_OIDC_REDIRECT_ORIGIN") or environ.get("BUTLER_AUTH_ORIGIN", "")
    missing = [
        name
        for name, value in (
            ("BUTLER_OIDC_ISSUER", issuer),
            ("BUTLER_OIDC_CLIENT_ID", client_id),
            ("BUTLER_OIDC_REDIRECT_ORIGIN or BUTLER_AUTH_ORIGIN", origin),
        )
        if not value
    ]
    if missing:
        say("Missing settings: " + ", ".join(missing))
        return 2
    if not issuer.startswith("https://"):
        say("BUTLER_OIDC_ISSUER must be an https address.")
        return 2
    secret = ""
    if options.sign_in:
        secret = environ.get("BUTLER_OIDC_CLIENT_SECRET") or getpass.getpass(
            "Client secret (hidden): "
        )
        if not secret:
            say("Missing settings: BUTLER_OIDC_CLIENT_SECRET")
            return 2

    report = Report()
    redirect = origin + "/api/v1/auth/oidc/callback"
    client = new_client(options.test_ca_file)
    document = None
    try:
        document = get_json(client, issuer.rstrip("/") + "/.well-known/openid-configuration")
        if document is None:
            for number in (1, 2):
                report.set(number, FAIL if number == 1 else SKIP, "discovery gave no usable answer")
        else:
            if not options.test_ca_file:
                report.set(6, PASS)
            else:
                report.set(
                    6,
                    SKIP,
                    "a private test authority was trusted; this says nothing about public trust",
                )
            discovery_points(report, document, issuer)
    except httpx.HTTPError as error:
        if untrusted_certificate(error) and not options.test_ca_file:
            report.set(
                6,
                FAIL,
                "the certificate is not trusted by the public authorities (a private CA is refused)",
            )
        for number in (1, 2):
            report.set(number, SKIP, "the provider could not be read")

    if options.sign_in and document is not None and report.status[1][0] != SKIP:
        endpoints = [
            document.get("authorization_endpoint"),
            document.get("token_endpoint"),
            document.get("jwks_uri"),
        ]
        if not all(isinstance(url, str) and url.startswith("https://") for url in endpoints):
            for number in (3, 4, 7):
                report.set(number, SKIP, "discovery lists an endpoint that is not https")
        else:
            state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
            query = {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect,
                "scope": "openid",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge(verifier),
                "code_challenge_method": "S256",
            }
            separator = "&" if "?" in document["authorization_endpoint"] else "?"
            address = (ask or default_ask)(
                document["authorization_endpoint"] + separator + urlencode(query)
            )
            settings = {
                "state": state,
                "redirect": redirect,
                "client_id": client_id,
                "secret": secret,
            }
            token_points(report, client, document, settings, nonce, verifier, address)

    for line in report.lines():
        say(line)
    failed = any(status == FAIL for status, _ in report.status.values())
    say()
    say(
        "Result: "
        + (
            "at least one point FAILED; bring this output back to the owner decision, change nothing in Butler"
            if failed
            else "no point failed (points marked not checked are not proven)"
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], __import__("os").environ))
