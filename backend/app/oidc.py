"""OpenID Connect protocol steps for spec 122 (provisional number). No database access here.

Library use: ``joserfc`` verifies the ID token, ``authlib`` supplies PKCE and token generation, and the back
channel is the project's own ``httpx`` (HTTPS only, no redirects, bounded). Authlib's own httpx integration and
``authlib.jose`` are deprecated by Authlib 1.10 and are not imported. Every failure is a ``ProviderError`` with a
fixed reason code; nothing the provider sent is put into a message.
"""

import ssl
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import httpx
from authlib.common.security import generate_token
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from app.config import settings

ALGORITHMS = ("RS256", "ES256")
TIMEOUT_SECONDS = 5.0
MAX_BODY = 64 * 1024
LEEWAY_SECONDS = 30
MAX_SUBJECT = 255
MAX_HINT = 64


class ProviderError(Exception):
    """A closed set of reason codes; the code is the whole message."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def new_client() -> httpx.Client:
    """The back-channel client. Tests replace this factory with a mock transport."""
    verify: ssl.SSLContext | bool = True
    if settings.oidc_ca_file:
        # Development and test only (checked in config): trust exactly this authority, nothing else.
        try:
            verify = ssl.create_default_context(cafile=settings.oidc_ca_file)
        except (OSError, ssl.SSLError):
            raise ProviderError("provider_unavailable") from None
    return httpx.Client(
        timeout=TIMEOUT_SECONDS, follow_redirects=False, verify=verify, trust_env=False
    )


client_factory = new_client


@dataclass(frozen=True)
class Provider:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    pkce: bool
    basic_auth: bool


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str
    hint: str | None
    mfa_reported: bool = False
    acr: str | None = None
    amr: tuple[str, ...] = ()


def _https(value: object) -> str:
    if not isinstance(value, str) or len(value) > 1024:
        raise ProviderError("provider_metadata")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ProviderError("provider_metadata")
    return value


def _json(response: httpx.Response) -> dict:
    if response.status_code != 200 or len(response.content) > MAX_BODY:
        raise ProviderError("provider_response")
    try:
        body = response.json()
    except ValueError:
        raise ProviderError("provider_response") from None
    if not isinstance(body, dict):
        raise ProviderError("provider_response")
    return body


def _get(http: httpx.Client, url: str) -> dict:
    try:
        return _json(http.get(url, headers={"Accept": "application/json"}))
    except httpx.HTTPError:
        raise ProviderError("provider_unavailable") from None


def discover(http: httpx.Client) -> Provider:
    issuer = settings.oidc_issuer
    document = _get(http, issuer.rstrip("/") + "/.well-known/openid-configuration")
    if document.get("issuer") != issuer:
        raise ProviderError("provider_issuer")
    methods = document.get("code_challenge_methods_supported")
    pkce = isinstance(methods, list) and "S256" in methods
    if settings.oidc_require_pkce and not pkce:
        raise ProviderError("provider_pkce")
    algorithms = document.get("id_token_signing_alg_values_supported")
    if algorithms is not None and (
        not isinstance(algorithms, list) or not set(ALGORITHMS) & set(algorithms)
    ):
        raise ProviderError("provider_metadata")
    auth_methods = document.get("token_endpoint_auth_methods_supported")
    basic = not (
        isinstance(auth_methods, list)
        and "client_secret_basic" not in auth_methods
        and "client_secret_post" in auth_methods
    )
    return Provider(
        issuer=issuer,
        authorization_endpoint=_https(document.get("authorization_endpoint")),
        token_endpoint=_https(document.get("token_endpoint")),
        jwks_uri=_https(document.get("jwks_uri")),
        pkce=pkce,
        basic_auth=basic,
    )


def new_secret(size: int = 48) -> str:
    return generate_token(size)


def pkce_challenge(verifier: str) -> str:
    return create_s256_code_challenge(verifier)


def authorization_url(provider: Provider, state: str, nonce: str, verifier: str | None) -> str:
    query = {
        "response_type": "code",
        "client_id": settings.oidc_client_id,
        "redirect_uri": settings.oidc_redirect_uri,
        "scope": "openid",
        "state": state,
        "nonce": nonce,
    }
    if verifier is not None:
        query["code_challenge"] = pkce_challenge(verifier)
        query["code_challenge_method"] = "S256"
    return (
        provider.authorization_endpoint
        + ("&" if "?" in provider.authorization_endpoint else "?")
        + urlencode(query)
    )


def exchange(http: httpx.Client, provider: Provider, code: str, verifier: str | None) -> str:
    """Trade the code for an ID token. The access and refresh tokens in the answer are never read."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.oidc_redirect_uri,
    }
    if verifier is not None:
        form["code_verifier"] = verifier
    secret = settings.oidc_client_secret.get_secret_value()
    auth = None
    if provider.basic_auth:
        auth = httpx.BasicAuth(settings.oidc_client_id, secret)
    else:
        form.update(client_id=settings.oidc_client_id, client_secret=secret)
    try:
        response = http.post(
            provider.token_endpoint, data=form, auth=auth, headers={"Accept": "application/json"}
        )
    except httpx.HTTPError:
        raise ProviderError("provider_unavailable") from None
    body = _json(response)
    token = body.get("id_token")
    if not isinstance(token, str) or not token or len(token) > MAX_BODY:
        raise ProviderError("token_missing")
    return token


def verify(http: httpx.Client, provider: Provider, token: str, nonce_hash: str, digest) -> Identity:
    """Verify the ID token against the provider's keys and this transaction. ``digest`` hashes the nonce claim."""
    keys = _get(http, provider.jwks_uri)
    try:
        key_set = KeySet.import_key_set(keys)
        decoded = jwt.decode(token, key_set, algorithms=list(ALGORITHMS))
    except (JoseError, ValueError, KeyError, TypeError):
        raise ProviderError("token_signature") from None
    claims = decoded.claims
    if decoded.header.get("alg") not in ALGORITHMS:
        raise ProviderError("token_signature")
    try:
        registry = jwt.JWTClaimsRegistry(
            leeway=LEEWAY_SECONDS,
            iss={"essential": True, "value": provider.issuer},
            sub={"essential": True},
            exp={"essential": True},
            iat={"essential": True},
        )
        registry.validate(claims)
    except (JoseError, ValueError, TypeError):
        raise ProviderError("token_claims") from None
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience
    if not isinstance(audiences, list) or settings.oidc_client_id not in audiences:
        raise ProviderError("token_audience")
    if len(audiences) > 1 and claims.get("azp") != settings.oidc_client_id:
        raise ProviderError("token_audience")
    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not nonce or digest(nonce) != nonce_hash:
        raise ProviderError("token_nonce")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not 1 <= len(subject) <= MAX_SUBJECT:
        raise ProviderError("token_claims")
    return Identity(issuer=provider.issuer, subject=subject, hint=_hint(claims), **_mfa(claims))


def _hint(claims: dict) -> str | None:
    """A short label the operator may use to recognise the person. It never decides the link."""
    for name in ("name", "preferred_username"):
        value = claims.get(name)
        if isinstance(value, str):
            cleaned = "".join(ch for ch in value if ch.isprintable()).strip()
            if cleaned:
                return cleaned[:MAX_HINT]
    return None


MAX_ACR = 64
MAX_AMR = 8


def _mfa(claims: dict) -> dict:
    """What the provider said about authentication strength. It is recorded, never enforced: whether a second
    factor is required is the owner's condition on the provider account, and a missing or odd claim never blocks.
    Reported means ``amr`` names ``mfa`` or at least two different methods."""
    acr = claims.get("acr")
    acr = "".join(ch for ch in acr if ch.isprintable())[:MAX_ACR] if isinstance(acr, str) else None
    raw = claims.get("amr")
    methods = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                cleaned = "".join(ch for ch in item if ch.isprintable())[:MAX_ACR]
                if cleaned and cleaned not in methods:
                    methods.append(cleaned)
    methods = methods[:MAX_AMR]
    reported = "mfa" in methods or len(methods) >= 2
    return {"mfa_reported": reported, "acr": acr or None, "amr": tuple(methods)}
