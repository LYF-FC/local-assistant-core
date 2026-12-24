"""Spec 122 O3: the redirect address comes from its own setting, not from the browser origin the request guard accepts."""

import pytest
from pydantic import ValidationError

from app.config import Settings

BASE = {"postgres_password": "synthetic-config-only-password-0123456789", "env": "test"}
ON = {
    "oidc_enabled": True,
    "oidc_issuer": "https://idp.example.test",
    "oidc_client_id": "butler-synthetic-client",
    "oidc_client_secret": "synthetic-oidc-client-secret-0123456789",
}
CALLBACK = "/api/v1/auth/oidc/callback"


def build(**changes):
    return Settings(_env_file=None, **{**BASE, **changes})


def test_the_redirect_address_comes_from_its_own_setting_when_one_is_given():
    settings = build(
        **ON,
        auth_origin="https://localhost:8443",
        oidc_redirect_origin="https://butler.example.test",
    )
    assert settings.auth_origin == "https://localhost:8443"
    assert settings.oidc_redirect_uri == "https://butler.example.test" + CALLBACK


def test_the_environment_variable_sets_it(monkeypatch):
    monkeypatch.setenv("BUTLER_OIDC_REDIRECT_ORIGIN", "https://butler.example.test:9443")
    assert build(**ON).oidc_redirect_uri == "https://butler.example.test:9443" + CALLBACK


@pytest.mark.parametrize("blank", ["", None])
def test_a_blank_setting_keeps_the_browser_origin(blank, monkeypatch):
    monkeypatch.setenv("BUTLER_OIDC_REDIRECT_ORIGIN", blank or "")
    settings = build(**ON, auth_origin="https://butler.example.test:9443")
    assert settings.oidc_redirect_uri == "https://butler.example.test:9443" + CALLBACK


@pytest.mark.parametrize(
    "origin",
    [
        "http://butler.example.test",
        "https://butler.example.test/",
        "https://butler.example.test/path",
        "https://user:pw@butler.example.test",
        "https://butler.example.test?x=1",
        "https://butler.example.test:99999",
        "butler.example.test",
    ],
)
def test_a_redirect_origin_must_be_an_exact_https_origin(origin):
    with pytest.raises(ValidationError):
        build(**ON, oidc_redirect_origin=origin)
