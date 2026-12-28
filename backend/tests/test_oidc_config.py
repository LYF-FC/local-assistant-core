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


CA = "/run/oidc-fake-provider/ca.crt"


def test_a_private_authority_file_is_a_development_or_test_option_only():
    assert build(oidc_ca_file=CA, **ON).oidc_ca_file == CA
    assert build(env="development", oidc_ca_file=CA, **ON).oidc_ca_file == CA
    assert build().oidc_ca_file == ""
    for refused in (
        {"env": "family_alpha"},  # a real rollout needs an owner decision first
        {"oidc_enabled": False},  # nothing to trust while the feature is off
    ):
        with pytest.raises(ValidationError):
            build(oidc_ca_file=CA, **{**ON, **refused})
    for path in (
        "ca.crt",
        "/run/../etc/ca.crt",
        "/run/ca.key",
        "/run/ca crt.crt",
        "/" + "a" * 300 + ".crt",
    ):
        with pytest.raises(ValidationError):
            build(oidc_ca_file=path, **ON)


def test_the_back_channel_trusts_only_the_given_authority(monkeypatch, tmp_path):
    from app import oidc
    from app.config import settings

    monkeypatch.setattr(settings, "oidc_ca_file", str(tmp_path / "absent.crt"))
    with pytest.raises(oidc.ProviderError) as refusal:
        oidc.new_client()
    assert refusal.value.reason == "provider_unavailable"
    monkeypatch.setattr(settings, "oidc_ca_file", "")
    with oidc.new_client() as client:  # the default store is untouched
        assert client.timeout.read == oidc.TIMEOUT_SECONDS and not client.follow_redirects
