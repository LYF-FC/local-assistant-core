"""Spec 122 (provisional number): the settings that switch OIDC sign-in on are strict, and off by default."""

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


def build(**changes):
    return Settings(_env_file=None, **{**BASE, **changes})


def test_everything_is_off_and_empty_by_default():
    settings = build()
    assert settings.oidc_enabled is False and settings.oidc_issuer == ""
    assert (
        settings.oidc_client_secret.get_secret_value() == "" and settings.oidc_require_pkce is True
    )


def test_a_complete_configuration_is_accepted_and_the_secret_is_hidden():
    settings = build(**ON)
    assert settings.oidc_enabled
    assert "synthetic-oidc-client-secret" not in repr(settings)
    assert settings.oidc_redirect_uri == "https://localhost:8443/api/v1/auth/oidc/callback"


@pytest.mark.parametrize("environment", ["development", "test", "family_alpha"])
def test_the_flag_is_available_where_the_application_can_run(environment):
    assert build(env=environment, **ON).oidc_enabled


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_the_flag_is_refused_where_the_application_will_not_start(environment):
    with pytest.raises(ValidationError):
        build(env=environment, **ON)


@pytest.mark.parametrize(
    "issuer",
    [
        "",
        "http://idp.example.test",
        "idp.example.test",
        "https://idp.example.test?x=1",
        "https://idp.example.test#frag",
        "https://user:pass@idp.example.test",
        "https://idp.example.test:notaport",
        " https://idp.example.test",
        "https://" + "a" * 600 + ".example.test",
    ],
)
def test_the_issuer_must_be_an_exact_https_address(issuer):
    with pytest.raises(ValidationError):
        build(**{**ON, "oidc_issuer": issuer})


@pytest.mark.parametrize(
    "name,value", [("oidc_client_id", ""), ("oidc_client_id", "a b"), ("oidc_client_secret", "")]
)
def test_the_client_needs_an_identifier_and_a_secret(name, value):
    with pytest.raises(ValidationError):
        build(**{**ON, name: value})


def test_a_disabled_feature_does_not_validate_leftover_values():
    assert not build(oidc_issuer="not a url").oidc_enabled
