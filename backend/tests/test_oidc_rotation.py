"""Spec 122 (provisional number): older sessions across the provider callback, the status page and callback log redaction.

The Strict session cookie is not sent on the provider's cross-site redirect, so these tests remove it from the jar
before the callback to reproduce a real browser, and check the old token from a separate cookie jar afterwards.
"""

import logging

import pytest
from conftest import SYNTHETIC_PASSWORD
from oidc_fixtures import PARENT_A_SUBJECT, PARENT_B_SUBJECT
from oidc_support import PHONE_AGENT, make_client, sign_in
from sqlalchemy import select

from app import identity, log_redaction
from app.models import OidcTransaction

LOGIN = "/api/v1/auth/oidc/login"


@pytest.fixture
def paired(world):
    desktop = world.browser()
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop", "Synthetic Parent A")
    return desktop


def password_session(client, slug="operator-t"):
    response = client.post(
        "/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return client.cookies.get(identity.COOKIE)


def token_status(token):
    """What the token is worth now, asked from a jar that holds nothing else."""
    with make_client(PHONE_AGENT, "203.0.113.77") as probe:
        return probe.get(
            "/api/v1/auth/me", headers={"Cookie": f"{identity.COOKIE}={token}"}
        ).status_code


def callback_without_strict_cookie(client, provider, subject):
    """Start with the browser's cookies, then follow the provider's redirect without the Strict cookie."""
    start = client.get(LOGIN)
    assert start.status_code == 303, start.text
    held = client.cookies.get(identity.COOKIE)
    if held:
        client.cookies.delete(identity.COOKIE)
    return client.get(provider.authorize(start.headers["location"], subject)), held


def test_a_session_held_when_sign_in_started_is_revoked_by_the_callback(world, paired):
    held = password_session(paired)
    assert token_status(held) == 200
    response, seen = callback_without_strict_cookie(paired, world.provider, PARENT_A_SUBJECT)
    assert seen == held and response.status_code == 303
    assert token_status(held) == 401  # ended although the callback never carried its cookie
    assert paired.get("/api/v1/auth/me").status_code == 200  # the new session works
    assert paired.cookies.get(identity.COOKIE) != held


def test_another_accounts_session_in_the_same_browser_is_ended_not_inherited(world, paired):
    held = password_session(paired, "parent-b")
    callback_without_strict_cookie(paired, world.provider, PARENT_A_SUBJECT)
    assert token_status(held) == 401
    me = paired.get("/api/v1/auth/me").json()
    assert (
        me["display_name"] == "Synthetic Parent A"
    )  # never the other account, whatever the old cookie was


def test_a_session_whose_cookie_does_reach_the_callback_is_revoked_too(world, paired):
    held = password_session(paired)
    response = sign_in(
        paired, world.provider, PARENT_A_SUBJECT
    )  # the jar keeps the cookie throughout
    assert response.status_code == 303 and token_status(held) == 401


@pytest.mark.parametrize(
    "tamper", [{"claims": {"nonce": "wrong"}}, {"claims": {"aud": "other-client"}}]
)
def test_a_failed_callback_leaves_the_old_session_alone(world, paired, tamper):
    held = password_session(paired)
    world.provider.tamper = tamper
    response, _ = callback_without_strict_cookie(paired, world.provider, PARENT_A_SUBJECT)
    assert response.status_code == 403
    assert token_status(held) == 200  # a refused sign-in must not log the person out


def test_a_refused_unlinked_sign_in_leaves_the_old_session_alone(world, paired):
    held = password_session(paired)
    response, _ = callback_without_strict_cookie(paired, world.provider, PARENT_B_SUBJECT)
    assert response.status_code == 403 and token_status(held) == 200


def test_a_replayed_callback_cannot_revoke_anything(world, paired):
    start = paired.get(LOGIN)
    target = world.provider.authorize(start.headers["location"], PARENT_A_SUBJECT)
    assert paired.get(target).status_code == 303
    later = password_session(paired, "operator-t")
    assert paired.get(target).status_code == 403  # state already consumed
    assert token_status(later) == 200


def test_earlier_sessions_from_the_same_browser_end_at_the_next_sign_in(world, paired):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    first = paired.cookies.get(identity.COOKIE)
    paired.cookies.delete(identity.COOKIE)  # the browser no longer shows the first session at all
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    second = paired.cookies.get(identity.COOKIE)
    assert first != second and token_status(first) == 401 and token_status(second) == 200


def test_a_session_from_a_different_approved_browser_is_not_touched(world, paired):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    desktop = paired.cookies.get(identity.COOKIE)
    phone = world.browser(PHONE_AGENT, "198.51.100.20")
    world.approve(phone, "parent-a", "Phone")
    assert sign_in(phone, world.provider, PARENT_A_SUBJECT).status_code == 303
    assert token_status(desktop) == 200 and phone.get("/api/v1/auth/me").status_code == 200


def test_only_a_hash_of_the_held_session_is_stored_and_a_bad_cookie_is_ignored(world, paired):
    held = password_session(paired)
    assert paired.get(LOGIN).status_code == 303
    with world.store() as db:
        row = db.scalar(select(OidcTransaction).order_by(OidcTransaction.created_at.desc()))
        assert row.prior_session_hash == identity.digest(held)
        assert held not in row.prior_session_hash
    oversize = world.browser(PHONE_AGENT, "198.51.100.21")
    world.approve(oversize, "parent-a", "Phone")
    oversize.cookies.set(identity.COOKIE, "x" * 400, domain="localhost")
    assert oversize.get(LOGIN).status_code == 303
    with world.store() as db:
        row = db.scalar(select(OidcTransaction).order_by(OidcTransaction.created_at.desc()))
        assert row.prior_session_hash is None


# --- the status the sign-in screen reads ---------------------------------------------------------------


def test_the_status_answers_404_while_the_feature_is_off(world, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "oidc_enabled", False)
    response = world.browser().get("/api/v1/auth/oidc/status")
    assert response.status_code == 404 and "set-cookie" not in response.headers


def test_the_status_reports_only_this_browsers_own_state(world):
    client = world.browser()
    first = client.get("/api/v1/auth/oidc/status")
    assert (
        first.json() == {"enabled": True, "browser": "unknown"}
        and "set-cookie" not in first.headers
    )
    code = world.approve(world.browser(PHONE_AGENT, "198.51.100.30"), "parent-a", "Other")
    assert code and client.get("/api/v1/auth/oidc/status").json()["browser"] == "unknown"
    client.post("/api/v1/auth/oidc/browser")
    assert client.get("/api/v1/auth/oidc/status").json()["browser"] == "pending"
    world.approve(client, "parent-a", "Desktop")
    assert client.get("/api/v1/auth/oidc/status").json()["browser"] == "approved"


def test_the_status_needs_the_exact_host(world):
    client = world.browser()
    assert (
        client.get("/api/v1/auth/oidc/status", headers={"Host": "other.invalid"}).status_code != 200
    )


# --- access logs ---------------------------------------------------------------------------------------


def test_the_access_log_filter_is_installed_on_the_uvicorn_access_logger():
    assert any(
        isinstance(item, log_redaction.RedactAuthQuery)
        for item in logging.getLogger("uvicorn.access").filters
    )


def uvicorn_record(target):
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("198.51.100.10:50000", "GET", target, "1.1", 303),
        None,
    )


@pytest.mark.parametrize(
    "target",
    [
        "/api/v1/auth/oidc/callback?code=synthetic-code-1&state=synthetic-state-1",
        "/api/v1/auth/oidc/callback?error=access_denied&error_description=synthetic-secret",
        "/api/v1/auth/oidc/callback?state=synthetic-state-1&code=",
        "/api/v1/auth/login?x=synthetic-secret",
    ],
)
def test_callback_credentials_never_reach_the_access_log(target):
    from uvicorn.logging import AccessFormatter

    record = uvicorn_record(target)
    assert log_redaction.RedactAuthQuery().filter(record) is True
    line = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s').format(record)
    for secret in ("synthetic-code-1", "synthetic-state-1", "synthetic-secret", "access_denied"):
        assert secret not in line
    assert "/api/v1/auth/" in line and "[redacted]" in line


def test_other_requests_are_logged_unchanged_and_the_filter_is_idempotent():
    for target in ("/api/v1/health", "/api/v1/tasks?scope=household_shared", "/api/v1/auth/me"):
        record = uvicorn_record(target)
        log_redaction.RedactAuthQuery().filter(record)
        assert record.args[2] == target
    log_redaction.install()
    log_redaction.install()
    filters = logging.getLogger("uvicorn.access").filters
    assert sum(isinstance(item, log_redaction.RedactAuthQuery) for item in filters) == 1


def test_a_malformed_record_is_passed_through_not_raised():
    odd = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "plain", None, None)
    assert log_redaction.RedactAuthQuery().filter(odd) is True
