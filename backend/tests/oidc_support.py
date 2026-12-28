"""Fake OpenID provider and clients for spec 122 (provisional number). Synthetic keys, names and hosts only.

The provider is an ``httpx.MockTransport`` handler: no socket is opened. It really signs ID tokens (RSA and EC),
checks the exact redirect URI, the client secret and the PKCE verifier, and serves discovery and the key set.
``tamper`` lets a test break exactly one property of the next token.
"""

import base64
import functools
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import ECKey, KeySet, RSAKey

from app import identity, oidc_pairing
from app.auth_routes import get_db
from app.config import settings
from app.main import app
from app.oidc import pkce_challenge

ISSUER = "https://idp.example.test"
CLIENT_ID = "butler-synthetic-client"
CLIENT_SECRET = "synthetic-oidc-client-secret-0123456789"
ORIGIN = "https://localhost:8443"
CALLBACK = "/api/v1/auth/oidc/callback"
DESKTOP_AGENT = "SyntheticDesktop/1.0 (laptop)"
PHONE_AGENT = "SyntheticPhone/1.0 (mobile)"


@functools.cache
def keys():
    """Generated once per test run: key generation is the slow part. All synthetic, never reused anywhere."""
    return (
        RSAKey.generate_key(2048, parameters={"kid": "rsa-1", "use": "sig"}),
        ECKey.generate_key("P-256", parameters={"kid": "ec-1", "use": "sig"}),
        RSAKey.generate_key(2048, parameters={"kid": "rsa-1", "use": "sig"}),
    )


class FakeProvider:
    def __init__(self):
        self.rsa, self.ec, self.rogue = keys()
        self.codes: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.tamper: dict = {}
        self.discovery: dict = {}
        self.down = False
        self.counter = 0

    # --- the provider's own sign-in page, driven by the test -------------------------------------------
    def authorize(self, location: str, subject: str, name: str | None = None) -> str:
        """The person signs in at the provider. Returns the callback path and query the browser follows."""
        parts = urlsplit(location)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{ISSUER}/authorize"
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        assert query["redirect_uri"] == ORIGIN + CALLBACK and query["client_id"] == CLIENT_ID
        self.counter += 1
        code = f"synthetic-code-{self.counter}"
        self.codes[code] = {"query": query, "subject": subject, "name": name}
        return f"{CALLBACK}?code={code}&state={query['state']}"

    # --- back channel ----------------------------------------------------------------------------------
    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path))
        if self.down:
            raise httpx.ConnectError("synthetic outage")
        path = request.url.path
        if path == "/.well-known/openid-configuration":
            document = {
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/authorize",
                "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/jwks",
                "code_challenge_methods_supported": ["S256"],
                "id_token_signing_alg_values_supported": ["RS256", "ES256"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic"],
                **self.discovery,
            }
            document = {key: value for key, value in document.items() if value is not None}
            return httpx.Response(200, json=document)
        if path == "/jwks":
            keys = KeySet([self.rsa, self.ec]).as_dict(private=False)
            return httpx.Response(200, json=keys)
        if path == "/token":
            return self.token(request)
        return httpx.Response(404)

    def token(self, request: httpx.Request) -> httpx.Response:
        if self.tamper.get("token_status"):
            return httpx.Response(self.tamper["token_status"], json={"error": "invalid_grant"})
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        expected = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if request.headers.get("authorization") != expected:
            return httpx.Response(401, json={"error": "invalid_client"})
        record = self.codes.pop(form.get("code", ""), None)  # single use
        if record is None or form.get("redirect_uri") != ORIGIN + CALLBACK:
            return httpx.Response(400, json={"error": "invalid_grant"})
        query = record["query"]
        if (
            "code_challenge" in query
            and pkce_challenge(form.get("code_verifier", "")) != query["code_challenge"]
        ):
            return httpx.Response(400, json={"error": "invalid_grant"})
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": record["subject"],
            "nonce": query["nonce"],
            "iat": now,
            "exp": now + 300,
            **({"name": record["name"]} if record["name"] else {}),
            **self.tamper.get("claims", {}),
        }
        claims = {key: value for key, value in claims.items() if value is not None}
        key, alg = (self.ec, "ES256") if self.tamper.get("alg") == "ES256" else (self.rsa, "RS256")
        if self.tamper.get("sign_with") == "rogue":
            key = self.rogue
        header = {"alg": alg, "kid": key.kid}
        if self.tamper.get("alg") == "none":
            token = unsigned(claims)
        elif self.tamper.get("alg") == "HS256":
            token = hmac_token(claims)
        else:
            token = jwt.encode(header, claims, key)
        body = {"access_token": "synthetic-access-token", "token_type": "Bearer", "id_token": token}
        if self.tamper.get("no_id_token"):
            body.pop("id_token")
        return httpx.Response(200, json=body)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unsigned(claims: dict) -> str:
    header = b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    return f"{header}.{b64(json.dumps(claims).encode())}."


def hmac_token(claims: dict) -> str:
    import hashlib
    import hmac

    header = b64(json.dumps({"alg": "HS256", "kid": "rsa-1"}).encode())
    signing = f"{header}.{b64(json.dumps(claims).encode())}"
    signature = hmac.new(CLIENT_SECRET.encode(), signing.encode(), hashlib.sha256).digest()
    return f"{signing}.{b64(signature)}"


def configure(monkeypatch, provider: FakeProvider) -> None:
    """Switch the feature on for one test and route the back channel to the fake provider."""
    from pydantic import SecretStr

    from app import oidc

    monkeypatch.setattr(settings, "oidc_enabled", True)
    monkeypatch.setattr(settings, "oidc_issuer", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "oidc_client_secret", SecretStr(CLIENT_SECRET))
    monkeypatch.setattr(settings, "oidc_require_pkce", True)
    monkeypatch.setattr(
        oidc,
        "client_factory",
        lambda: httpx.Client(
            transport=httpx.MockTransport(provider.handle), follow_redirects=False
        ),
    )


def make_client(agent: str, source: str) -> TestClient:
    """A separate browser: its own cookie jar and user agent. The dependency override is the test store's."""
    return TestClient(
        app,
        base_url=ORIGIN,
        headers={"Origin": ORIGIN, "User-Agent": agent},
        client=(source, 50000),
        follow_redirects=False,
    )


def sign_in(client: TestClient, provider: FakeProvider, subject: str, name: str | None = None):
    """The whole browser journey: start, provider sign-in, callback. Returns the callback response."""
    start = client.get("/api/v1/auth/oidc/login")
    if start.status_code != 303:
        return start
    return client.get(provider.authorize(start.headers["location"], subject, name))


def request_browser(client: TestClient) -> str:
    """The browser asks for approval; returns the pairing code the person reads to the operator."""
    response = client.post("/api/v1/auth/oidc/browser")
    assert response.status_code == 200, response.text
    assert oidc_pairing.BROWSER_COOKIE in client.cookies
    text = response.text
    marker = "<strong>"
    return text[text.index(marker) + len(marker) : text.index("</strong>")]


def enroll(client: TestClient, provider: FakeProvider, code: str, subject: str, name=None):
    start = client.post(
        "/api/v1/auth/oidc/enroll",
        content=f"code={code}",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if start.status_code != 303:
        return start
    return client.get(provider.authorize(start.headers["location"], subject, name))


def session_cookie(client: TestClient) -> str | None:
    return client.cookies.get(identity.COOKIE)


def override(store):
    def dependency():
        with store() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
