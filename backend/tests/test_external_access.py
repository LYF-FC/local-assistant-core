"""Spec 127: two exact origins. Outside signs in with the provider only, the home computer with the password only."""

import oidc_support
import pytest
from conftest import SYNTHETIC_PASSWORD
from fastapi.testclient import TestClient
from oidc_fixtures import PARENT_A_SUBJECT
from oidc_support import sign_in
from pydantic import ValidationError
from sqlalchemy import select

from app import identity
from app.config import Settings, settings
from app.main import app
from app.models import AuditEvent

EXTERNAL = "https://butler.example.test"
LOCAL = "https://localhost:8443"
STATUS = "/api/v1/auth/oidc/status"
LOGIN = {"slug": "parent-a", "password": SYNTHETIC_PASSWORD}
BASE = {
    "postgres_password": "synthetic-config-only-password-0123456789",
    "env": "test",
    "auth_origin": LOCAL,
    "oidc_enabled": True,
    "oidc_issuer": "https://idp.example.test",
    "oidc_client_id": "butler-synthetic-client",
    "oidc_client_secret": "synthetic-oidc-client-secret-0123456789",
}


def client(origin, source="203.0.113.10"):
    return TestClient(
        app,
        base_url=origin,
        headers={"Origin": origin},
        client=(source, 50000),
        follow_redirects=False,
    )


@pytest.fixture
def outside(world, monkeypatch):
    monkeypatch.setattr(settings, "external_origin", EXTERNAL)
    monkeypatch.setattr(oidc_support, "ORIGIN", EXTERNAL)  # the redirect the fake provider expects
    return client(EXTERNAL)


def test_the_provider_returns_to_the_external_address():
    configured = Settings(_env_file=None, **BASE, external_origin=EXTERNAL)
    assert configured.oidc_redirect_uri == EXTERNAL + "/api/v1/auth/oidc/callback"
    assert configured.auth_origin == LOCAL


@pytest.mark.parametrize(
    "change",
    [
        {"external_origin": "http://butler.example.test"},
        {"external_origin": EXTERNAL + "/"},
        {"external_origin": EXTERNAL + ":443"},
        {"external_origin": "https://Butler.example.test"},
        {"external_origin": "https://localhost:9443"},
        {"external_origin": "https://butler"},
        {"external_origin": EXTERNAL, "oidc_enabled": False},
        {"external_origin": EXTERNAL, "oidc_redirect_origin": LOCAL},
    ],
)
def test_an_inexact_or_unprotected_external_origin_is_refused_at_start(change):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{**BASE, **change})


def test_no_password_is_looked_at_from_outside(outside, world, monkeypatch):
    class Never:
        def verify(self, *_):
            raise AssertionError("hashing attempted")

    monkeypatch.setattr(identity, "_hasher", Never())
    refused = outside.post("/api/v1/auth/login", json=LOGIN)
    assert refused.status_code == 403 and refused.json() == {"detail": "Access denied"}
    with world.store() as db:
        assert "auth.origin_denied" in set(db.scalars(select(AuditEvent.event_type)))


def test_the_password_still_works_on_the_home_computer(outside):
    assert client(LOCAL).post("/api/v1/auth/login", json=LOGIN).status_code == 200


def test_provider_sign_in_exists_outside_only(outside):
    assert outside.get(STATUS).json() == {
        "enabled": True,
        "browser": "unknown",
        "local_sign_in": False,
    }
    home = client(LOCAL)
    assert home.get(STATUS).status_code == 403
    assert home.get("/api/v1/auth/oidc/login").status_code == 403
    assert home.post("/api/v1/auth/oidc/browser").status_code == 403


@pytest.mark.parametrize(
    ("host", "origin"),
    [
        (EXTERNAL, LOCAL),
        (LOCAL, EXTERNAL),
        (EXTERNAL, "null"),
        ("https://evil.example.test", EXTERNAL),
    ],
)
def test_the_two_origins_never_stand_in_for_each_other(outside, host, origin):
    mixed = client(host)
    answer = mixed.post("/api/v1/auth/session", json={}, headers={"Origin": origin})
    assert answer.status_code == 403


def test_without_the_setting_the_external_host_is_refused(world):
    assert client(EXTERNAL).get("/api/v1/auth/me").status_code == 403


def test_a_parent_links_and_signs_in_from_outside(outside, world):
    world.pair(outside, "parent-a", PARENT_A_SUBJECT, "Phone", "Synthetic Parent A")
    assert sign_in(outside, world.provider, PARENT_A_SUBJECT).headers["location"] == "/"
    session = outside.post("/api/v1/auth/session", json={})
    assert session.status_code == 200
    assert session.json()["user"]["display_name"] == "Synthetic Parent A"


def test_visitors_are_limited_separately_once_their_address_is_known(outside):
    codes = [outside.get(STATUS).status_code for _ in range(31)]
    assert codes[0] == 200 and codes[-1] == 429
    assert client(EXTERNAL, "203.0.113.11").get(STATUS).status_code == 200
