"""A fake OpenID Connect provider for the disposable browser stack (spec 122, provisional number).

Synthetic only: three invented people, one invented client, keys and a certificate authority generated at start and
never stored anywhere but the container. It runs in the backend image (``cryptography`` and ``joserfc`` are locked
there) with this file mounted read-only, and is never part of any real deployment.

It is a real HTTPS server so the browser and the API container exercise the real redirect, the real certificate check
and the real back channel. Its sign-in page lists the people as links; a few links deliberately break one property of
the token (nonce, audience, expiry) so the browser tests can prove those failures grant nothing. It checks the exact
redirect URI, the client secret, the single-use code and the PKCE verifier like a real provider would.

Environment: FAKE_IDP_ISSUER (https URL), FAKE_IDP_PORT, FAKE_IDP_CLIENT_ID, FAKE_IDP_CLIENT_SECRET,
FAKE_IDP_REDIRECT_URI, FAKE_IDP_PKI_DIR (receives ``ca.crt``, the public authority certificate, once it is serving).
"""

import base64
import datetime
import hashlib
import hmac
import html
import json
import os
import secrets
import ssl
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

PEOPLE = {
    "parent-a": ("synthetic-subject-parent-a", "Synthetic Parent A"),
    "parent-b": ("synthetic-subject-parent-b", "Synthetic Parent B"),
    "stranger": ("synthetic-subject-unlinked", "Synthetic Stranger"),
}
# (link text, person, how the token is broken)
CHOICES = (
    ("Continue as Synthetic Parent A", "parent-a", "none"),
    ("Continue as Synthetic Parent B", "parent-b", "none"),
    ("Continue as Synthetic Stranger", "stranger", "none"),
    ("Continue as Synthetic Parent A with a wrong nonce", "parent-a", "nonce"),
    ("Continue as Synthetic Parent A with a wrong audience", "parent-a", "audience"),
    ("Continue as Synthetic Parent A with an expired token", "parent-a", "expired"),
    ("Decline to sign in", "parent-a", "denied"),
)
BREAKS = {choice[2] for choice in CHOICES}
REQUEST_LIMIT = 64
LOCK = threading.Lock()


class Settings:
    def __init__(self, environ):
        self.issuer = environ["FAKE_IDP_ISSUER"].rstrip("/")
        self.port = int(environ.get("FAKE_IDP_PORT", "19443"))
        self.client_id = environ["FAKE_IDP_CLIENT_ID"]
        self.client_secret = environ["FAKE_IDP_CLIENT_SECRET"]
        self.redirect_uri = environ["FAKE_IDP_REDIRECT_URI"]
        self.pki_dir = Path(environ["FAKE_IDP_PKI_DIR"])
        self.host = urlsplit(self.issuer).hostname


def make_pki(host: str, directory: Path) -> Path:
    """A throwaway authority and a server certificate for ``host``. Returns the PEM (key and chain) for the server."""
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic fake provider authority")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    pem = Path(tempfile.mkdtemp(prefix="fake-idp-")) / "server.pem"
    pem.touch(mode=0o600)
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        + leaf.public_bytes(serialization.Encoding.PEM)
    )
    (directory / "ca.crt.tmp").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    return pem


def s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


class Provider:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.key = RSAKey.generate_key(2048, parameters={"kid": "fake-idp-1", "use": "sig"})
        self.requests: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}

    def remember(self, table: dict, key: str, value: dict) -> None:
        with LOCK:
            if len(table) >= REQUEST_LIMIT:
                table.pop(next(iter(table)))
            table[key] = value

    def take(self, table: dict, key: str) -> dict | None:
        with LOCK:
            return table.pop(key, None)

    def discovery(self) -> dict:
        issuer = self.settings.issuer
        return {
            "issuer": issuer,
            "authorization_endpoint": issuer + "/authorize",
            "token_endpoint": issuer + "/token",
            "jwks_uri": issuer + "/jwks",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "code_challenge_methods_supported": ["S256"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic"],
        }

    def id_token(self, grant: dict) -> str:
        subject, name = PEOPLE[grant["person"]]
        now = int(time.time())
        claims = {
            "iss": self.settings.issuer,
            "aud": self.settings.client_id,
            "sub": subject,
            "name": name,
            "nonce": grant["nonce"],
            "iat": now,
            "exp": now + 300,
        }
        if grant["break"] == "nonce":
            claims["nonce"] = "wrong-" + claims["nonce"]
        elif grant["break"] == "audience":
            claims["aud"] = "another-client"
        elif grant["break"] == "expired":
            claims["iat"], claims["exp"] = now - 7200, now - 3600
        return jwt.encode({"alg": "RS256", "kid": self.key.kid}, claims, self.key)


def page(title: str, body: str) -> bytes:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(title)}</title></head><body><main><h1>{html.escape(title)}</h1>{body}</main></body></html>"
    ).encode()


def make_handler(provider: Provider):
    settings = provider.settings

    class Handler(BaseHTTPRequestHandler):
        server_version = "FakeIdP"
        sys_version = ""

        def log_message(self, format, *args):  # noqa: A002 - signature fixed by the base class
            # Never log the request target: it carries codes and states. Method and path only.
            print(f"fake-idp {self.command} {urlsplit(self.path).path}", flush=True)

        def send(self, status, body: bytes, kind="text/html; charset=utf-8", headers=()):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, value):
            self.send(status, json.dumps(value).encode(), "application/json")

        def do_GET(self):  # noqa: N802 - base class API
            target = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(target.query).items()}
            if target.path == "/.well-known/openid-configuration":
                return self.json(200, provider.discovery())
            if target.path == "/jwks":
                return self.json(200, KeySet([provider.key]).as_dict(private=False))
            if target.path == "/authorize":
                return self.authorize(query)
            if target.path == "/continue":
                return self.proceed(query)
            self.send(404, page("Not found", ""))

        def authorize(self, query):
            ok = (
                query.get("response_type") == "code"
                and query.get("client_id") == settings.client_id
                and query.get("redirect_uri") == settings.redirect_uri
                and query.get("code_challenge_method") == "S256"
                and 20 <= len(query.get("code_challenge", "")) <= 128
                and query.get("scope", "").split()[:1] == ["openid"]
                and 20 <= len(query.get("state", "")) <= 256
                and 20 <= len(query.get("nonce", "")) <= 256
            )
            if not ok:
                return self.send(400, page("Invalid request", "<p>The sign-in request was refused.</p>"))
            request_id = secrets.token_urlsafe(16)
            provider.remember(provider.requests, request_id, query)
            links = "".join(
                f'<li><a href="/continue?req={request_id}&amp;person={quote(person)}&amp;break={kind}">'
                f"{html.escape(text)}</a></li>"
                for text, person, kind in CHOICES
            )
            self.send(200, page("Synthetic household sign-in", f"<p>Choose who is signing in.</p><ul>{links}</ul>"))

        def proceed(self, query):
            request = provider.take(provider.requests, query.get("req", ""))
            person, kind = query.get("person", ""), query.get("break", "")
            if request is None or person not in PEOPLE or kind not in BREAKS:
                return self.send(400, page("Invalid request", "<p>This sign-in link is no longer valid.</p>"))
            target = request["redirect_uri"]
            if kind == "denied":
                params = f"error=access_denied&state={quote(request['state'])}"
            else:
                code = secrets.token_urlsafe(24)
                provider.remember(
                    provider.codes,
                    code,
                    {
                        "person": person,
                        "break": kind,
                        "nonce": request["nonce"],
                        "challenge": request["code_challenge"],
                        "redirect_uri": target,
                    },
                )
                params = f"code={quote(code)}&state={quote(request['state'])}"
            self.send(302, b"", headers=(("Location", f"{target}?{params}"),))

        def do_POST(self):  # noqa: N802 - base class API
            if urlsplit(self.path).path != "/token":
                return self.send(404, page("Not found", ""))
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 8192:
                return self.json(400, {"error": "invalid_request"})
            form = {key: values[0] for key, values in parse_qs(self.rfile.read(length).decode()).items()}
            expected = "Basic " + base64.b64encode(
                f"{settings.client_id}:{settings.client_secret}".encode()
            ).decode()
            if not hmac.compare_digest(self.headers.get("Authorization", ""), expected):
                return self.json(401, {"error": "invalid_client"})
            grant = provider.take(provider.codes, form.get("code", ""))  # single use, even when refused below
            if (
                form.get("grant_type") != "authorization_code"
                or grant is None
                or form.get("redirect_uri") != grant["redirect_uri"]
                or not hmac.compare_digest(s256(form.get("code_verifier", "")), grant["challenge"])
            ):
                return self.json(400, {"error": "invalid_grant"})
            self.json(
                200,
                {"access_token": secrets.token_urlsafe(24), "token_type": "Bearer", "id_token": provider.id_token(grant)},
            )

    return Handler


def main() -> None:
    settings = Settings(os.environ)
    settings.pki_dir.mkdir(parents=True, exist_ok=True)
    pem = make_pki(settings.host, settings.pki_dir)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(str(pem))
    server = ThreadingHTTPServer(("0.0.0.0", settings.port), make_handler(Provider(settings)))  # noqa: S104
    server.socket = context.wrap_socket(server.socket, server_side=True)
    # The authority certificate is published only once the server is listening: it is the readiness signal.
    (settings.pki_dir / "ca.crt.tmp").replace(settings.pki_dir / "ca.crt")
    print(f"fake-idp serving {settings.issuer}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
