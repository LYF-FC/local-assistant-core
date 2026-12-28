"""Spec 122 O1: the Compose file of a real installation carries the OIDC settings, off and without secret values."""

from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "infra/core/compose.yml"
SETTINGS = {
    "BUTLER_OIDC_ENABLED",
    "BUTLER_OIDC_ISSUER",
    "BUTLER_OIDC_CLIENT_ID",
    "BUTLER_OIDC_CLIENT_SECRET",
    "BUTLER_OIDC_REQUIRE_PKCE",
    "BUTLER_OIDC_REDIRECT_ORIGIN",
}


def services():
    return yaml.safe_load(COMPOSE.read_text())["services"]


def test_the_api_service_passes_every_oidc_setting_from_the_installation_environment():
    assert SETTINGS <= set(services()["api"]["environment"])


def test_the_feature_is_off_by_default_and_no_value_is_written_in_the_file():
    environment = services()["api"]["environment"]
    assert environment["BUTLER_OIDC_ENABLED"] == "${BUTLER_OIDC_ENABLED:-false}"
    assert environment["BUTLER_OIDC_REQUIRE_PKCE"] == "${BUTLER_OIDC_REQUIRE_PKCE:-true}"
    for name in SETTINGS - {"BUTLER_OIDC_ENABLED", "BUTLER_OIDC_REQUIRE_PKCE"}:
        assert environment[name] == "${" + name + ":-}", name


def test_the_certificate_authority_option_is_not_offered_to_a_real_installation():
    assert "OIDC_CA_FILE" not in COMPOSE.read_text()


def test_only_the_api_service_receives_the_settings():
    for name, service in services().items():
        if name != "api":
            assert not [k for k in service.get("environment", {}) if k.startswith("BUTLER_OIDC")], (
                name
            )
