"""Spec 122 (provisional number): every provider failure closes the door and leaks nothing. In-process, fake provider."""

import json
import logging
import time

import pytest
from oidc_fixtures import PARENT_A_SUBJECT
from oidc_support import CLIENT_ID, CLIENT_SECRET, ISSUER, sign_in
from sqlalchemy import func, select

from app import identity
from app.models import AuditEvent, AuthSession, OidcSession


@pytest.fixture
def paired(world):
    desktop = world.browser()
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop")
    return desktop


def reasons(world):
    with world.store() as db:
        rows = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.event_type == "oidc.callback_failed")
            .order_by(AuditEvent.occurred_at)
        )
        return [row.metadata_json["reason"] for row in rows]


def sessions(world):
    with world.store() as db:
        return db.scalar(select(func.count()).select_from(AuthSession))


NOW = lambda: int(time.time())

TOKEN_FAILURES = [
    ("wrong issuer", {"claims": {"iss": "https://other.example.test"}}, "token_claims"),
    ("wrong audience", {"claims": {"aud": "someone-else"}}, "token_audience"),
    ("audience list without the client", {"claims": {"aud": ["a", "b"]}}, "token_audience"),
    (
        "several audiences without our azp",
        {"claims": {"aud": [CLIENT_ID, "b"], "azp": "b"}},
        "token_audience",
    ),
    ("wrong nonce", {"claims": {"nonce": "invented"}}, "token_nonce"),
    ("missing nonce", {"claims": {"nonce": None}}, "token_nonce"),
    ("expired", {"claims": {"exp": NOW() - 3600, "iat": NOW() - 7200}}, "token_claims"),
    ("missing expiry", {"claims": {"exp": None}}, "token_claims"),
    ("missing issued-at", {"claims": {"iat": None}}, "token_claims"),
    ("missing subject", {"claims": {"sub": None}}, "token_claims"),
    ("empty subject", {"claims": {"sub": ""}}, "token_claims"),
    ("oversize subject", {"claims": {"sub": "s" * 300}}, "token_claims"),
    ("algorithm none", {"alg": "none"}, "token_signature"),
    ("symmetric algorithm", {"alg": "HS256"}, "token_signature"),
    ("signed by another key", {"sign_with": "rogue"}, "token_signature"),
    ("no id token", {"no_id_token": True}, "token_missing"),
    ("token endpoint refusal", {"token_status": 400}, "provider_response"),
    ("token endpoint failure", {"token_status": 500}, "provider_response"),
]


@pytest.mark.parametrize(
    "tamper,reason", [(t, r) for _, t, r in TOKEN_FAILURES], ids=[n for n, _, _ in TOKEN_FAILURES]
)
def test_a_bad_id_token_grants_nothing(world, paired, tamper, reason):
    world.provider.tamper = tamper
    before = sessions(world)
    response = sign_in(paired, world.provider, PARENT_A_SUBJECT)
    assert response.status_code == 403
    assert identity.COOKIE not in paired.cookies
    assert sessions(world) == before
    assert reasons(world)[-1] == reason
    with world.store() as db:
        assert db.scalar(select(func.count()).select_from(OidcSession)) == 0


def test_the_elliptic_curve_algorithm_is_accepted(world, paired):
    world.provider.tamper = {"alg": "ES256"}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303


DISCOVERY_FAILURES = [
    ("issuer mismatch", {"issuer": "https://other.example.test"}, "provider_issuer"),
    ("no S256 support", {"code_challenge_methods_supported": ["plain"]}, "provider_pkce"),
    ("PKCE unadvertised", {"code_challenge_methods_supported": None}, "provider_pkce"),
    (
        "plain-HTTP token endpoint",
        {"token_endpoint": "http://idp.example.test/token"},
        "provider_metadata",
    ),
    ("plain-HTTP keys", {"jwks_uri": "http://idp.example.test/jwks"}, "provider_metadata"),
    ("missing endpoint", {"authorization_endpoint": None}, "provider_metadata"),
    (
        "no usable signing algorithm",
        {"id_token_signing_alg_values_supported": ["HS256"]},
        "provider_metadata",
    ),
]


@pytest.mark.parametrize(
    "document,reason",
    [(d, r) for _, d, r in DISCOVERY_FAILURES],
    ids=[n for n, _, _ in DISCOVERY_FAILURES],
)
def test_bad_provider_metadata_closes_the_door_before_the_redirect(world, paired, document, reason):
    world.provider.discovery = document
    response = paired.get("/api/v1/auth/oidc/login")
    assert response.status_code == 503 and "location" not in response.headers
    with world.store() as db:
        refused = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "oidc.login_refused")
        ).all()
        assert refused[-1].metadata_json["reason"] == reason


def test_a_provider_outage_fails_closed_at_each_step(world, paired):
    world.provider.down = True
    assert paired.get("/api/v1/auth/oidc/login").status_code == 503
    world.provider.down = False
    start = paired.get("/api/v1/auth/oidc/login")
    callback = world.provider.authorize(start.headers["location"], PARENT_A_SUBJECT)
    world.provider.down = True
    assert paired.get(callback).status_code == 503
    assert identity.COOKIE not in paired.cookies
    assert reasons(world)[-1] == "provider_unavailable"
    # The transaction is spent: bringing the provider back does not let the same callback through.
    world.provider.down = False
    assert paired.get(callback).status_code == 403


def test_a_key_set_without_the_signing_key_fails_closed(world, paired, monkeypatch):
    original = world.provider.handle

    def without_keys(request):
        if request.url.path == "/jwks":
            import httpx

            return httpx.Response(200, json={"keys": []})
        return original(request)

    from app import oidc

    monkeypatch.setattr(
        oidc,
        "client_factory",
        lambda: __import__("httpx").Client(
            transport=__import__("httpx").MockTransport(without_keys)
        ),
    )
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403
    assert reasons(world)[-1] == "token_signature"


def test_an_oversize_provider_response_is_refused(world, paired, monkeypatch):
    import httpx

    from app import oidc

    def huge(request):
        return httpx.Response(200, content=b'{"x": "' + b"a" * 70000 + b'"}')

    monkeypatch.setattr(
        oidc, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(huge))
    )
    assert paired.get("/api/v1/auth/oidc/login").status_code == 503


def test_a_redirecting_provider_is_not_followed(world, paired, monkeypatch):
    import httpx

    from app import oidc

    def redirect(request):
        return httpx.Response(302, headers={"location": "https://elsewhere.example.test/"})

    monkeypatch.setattr(
        oidc,
        "client_factory",
        lambda: httpx.Client(transport=httpx.MockTransport(redirect), follow_redirects=False),
    )
    assert paired.get("/api/v1/auth/oidc/login").status_code == 503


def test_pkce_is_required_unless_explicitly_switched_off(world, paired, monkeypatch):
    from app.config import settings

    world.provider.discovery = {"code_challenge_methods_supported": None}
    assert paired.get("/api/v1/auth/oidc/login").status_code == 503
    monkeypatch.setattr(settings, "oidc_require_pkce", False)
    start = paired.get("/api/v1/auth/oidc/login")
    assert start.status_code == 303 and "code_challenge" not in start.headers["location"]


def test_the_token_request_is_authenticated_and_carries_the_verifier(world, paired):
    # The fake provider rejects a wrong secret, a wrong redirect and a wrong verifier, so success proves them.
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    assert ("POST", "/token") in world.provider.calls


def test_a_post_only_provider_receives_the_credentials_in_the_form(world, paired, monkeypatch):
    import httpx

    from app import oidc

    seen = {}
    original = world.provider.handle

    def post_only(request):
        if request.url.path == "/token":
            seen["authorization"] = request.headers.get("authorization")
            seen["body"] = request.content.decode()
            return httpx.Response(400, json={})
        return original(request)

    world.provider.discovery = {"token_endpoint_auth_methods_supported": ["client_secret_post"]}
    monkeypatch.setattr(
        oidc, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(post_only))
    )
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    assert seen["authorization"] is None and "client_secret=" in seen["body"]


def test_no_credential_or_raw_token_reaches_the_audit_rows_or_the_log(world, paired, caplog):
    caplog.set_level(logging.DEBUG)
    sign_in(paired, world.provider, PARENT_A_SUBJECT, "Synthetic Parent A")
    world.provider.tamper = {"claims": {"aud": "someone-else"}}
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    with world.store() as db:
        dump = json.dumps(
            [
                [row.metadata_json, row.before_json, row.after_json, row.entity_id]
                for row in db.scalars(select(AuditEvent))
            ],
            default=str,
        )
    # The test browser's own request log necessarily shows the callback URL it visited; the application's
    # back channel is what must stay clean. (A deployment's access log also records that URL: the code is
    # single use and bound to the PKCE verifier and client secret, so it is not a credential on its own.)
    log = "\n".join(
        r.getMessage() for r in caplog.records if "localhost:8443" not in r.getMessage()
    )
    token = paired.cookies.get(identity.COOKIE) or ""
    for forbidden in (
        CLIENT_SECRET,
        "synthetic-access-token",
        "synthetic-code-",
        PARENT_A_SUBJECT,
        token,
    ):
        assert forbidden not in dump + log, forbidden
    assert ISSUER not in dump  # the subject digest stands in for the pair


def test_neither_deprecated_authlib_module_is_imported():
    import importlib
    import sys
    import warnings

    from app import oidc

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        importlib.reload(oidc)
    loaded = [
        name
        for name in sys.modules
        if name.startswith(("authlib.jose", "authlib.integrations.httpx_client"))
    ]
    assert loaded == []
