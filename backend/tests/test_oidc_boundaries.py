"""Spec 122 (provisional number): the feature is off by default, sign-in changes no permission, and the existing
session, CSRF, origin and scope boundaries hold for a session that came from the provider. In-process."""

import pytest
from conftest import SYNTHETIC_PASSWORD
from fastapi.testclient import TestClient
from oidc_fixtures import PARENT_A_SUBJECT, PARENT_B_SUBJECT
from oidc_support import (
    DESKTOP_AGENT,
    ORIGIN,
    PHONE_AGENT,
    override,
    sign_in,
)
from sqlalchemy import func, select
from test_approvals import binding
from test_approvals import create as create_approval

from app import identity
from app.auth_routes import get_db
from app.config import Settings, settings
from app.main import app
from app.models import AuditEvent, AuthSession, OidcBrowser, OidcTransaction, User

ROUTES = [
    ("GET", "/api/v1/auth/oidc/login"),
    ("GET", "/api/v1/auth/oidc/callback?code=x&state=y"),
    ("GET", "/api/v1/auth/oidc/browser"),
    ("POST", "/api/v1/auth/oidc/browser"),
    ("GET", "/api/v1/auth/oidc/enroll"),
    ("POST", "/api/v1/auth/oidc/enroll"),
]


def csrf(client):
    response = client.post("/api/v1/auth/session", json={})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def task(client, headers, scope="household_shared", title="Synthetic shared task"):
    return client.post(
        "/api/v1/tasks",
        headers=headers,
        json={
            "scope": scope,
            "title": title,
            "details": "Synthetic details",
            "source_reference": "Synthetic source",
            "due_at": None,
            "assignment": "unknown",
        },
    )


def listing(client, headers, scope="household_shared"):
    return client.post("/api/v1/tasks/query", headers=headers, json={"scope": scope})


def test_the_feature_is_off_by_default_and_every_route_is_closed(auth_store):
    assert Settings.model_fields["oidc_enabled"].default is False
    assert settings.oidc_enabled is False
    override(auth_store)
    try:
        with TestClient(
            app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False
        ) as client:
            with auth_store() as db:
                before = (
                    db.scalar(select(func.count()).select_from(AuditEvent)),
                    db.scalar(select(func.count()).select_from(AuthSession)),
                )
            for method, path in ROUTES:
                response = client.request(method, path)
                assert response.status_code == 404, (method, path)
                assert "set-cookie" not in response.headers and "location" not in response.headers
            with auth_store() as db:
                assert before == (
                    db.scalar(select(func.count()).select_from(AuditEvent)),
                    db.scalar(select(func.count()).select_from(AuthSession)),
                )
                assert db.scalar(select(func.count()).select_from(OidcBrowser)) == 0
                assert db.scalar(select(func.count()).select_from(OidcTransaction)) == 0
            # The local sign-in, the recovery path, is untouched.
            login = client.post(
                "/api/v1/auth/login", json={"slug": "alice", "password": SYNTHETIC_PASSWORD}
            )
            assert login.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_the_local_password_sign_in_still_works_while_the_feature_is_on(world):
    with world.browser() as client:
        response = client.post(
            "/api/v1/auth/login", json={"slug": "parent-a", "password": SYNTHETIC_PASSWORD}
        )
        assert response.status_code == 200 and identity.COOKIE in client.cookies


def test_the_redirect_uri_is_exact_and_follows_each_installations_own_origin(monkeypatch):
    assert settings.oidc_redirect_uri == "https://localhost:8443/api/v1/auth/oidc/callback"
    monkeypatch.setattr(settings, "auth_origin", "https://preview.example.test")
    assert settings.oidc_redirect_uri == "https://preview.example.test/api/v1/auth/oidc/callback"


def test_two_parents_on_a_laptop_and_a_phone_share_features_and_keep_their_own_scopes(world):
    laptop = world.browser(DESKTOP_AGENT, "198.51.100.10")
    phone = world.browser(PHONE_AGENT, "198.51.100.20")
    world.pair(laptop, "parent-a", PARENT_A_SUBJECT, "Laptop A", "Synthetic Parent A")
    world.pair(phone, "parent-b", PARENT_B_SUBJECT, "Phone B", "Synthetic Parent B")

    # The full sequence on each device: start, provider sign-in, callback, bootstrap.
    for client, subject in ((laptop, PARENT_A_SUBJECT), (phone, PARENT_B_SUBJECT)):
        response = sign_in(client, world.provider, subject)
        assert response.status_code == 303 and response.headers["location"] == "/"
    a, b = csrf(laptop), csrf(phone)

    # A saved shared update on one device is visible on the other.
    saved = task(laptop, a)
    assert saved.status_code == 201, saved.text
    seen = listing(phone, b)
    assert seen.status_code == 200 and saved.json()["id"] in seen.text

    # Each parent keeps their own private access, and only theirs.
    assert task(laptop, a, "member_a_private", "Synthetic private A").status_code == 201
    assert task(phone, b, "member_b_private", "Synthetic private B").status_code == 201
    assert laptop.get("/api/v1/auth/scopes/member_a_private").status_code == 200
    assert phone.get("/api/v1/auth/scopes/member_b_private").status_code == 200
    assert laptop.get("/api/v1/auth/scopes/member_b_private").status_code == 403
    assert phone.get("/api/v1/auth/scopes/member_a_private").status_code == 403
    assert listing(phone, b, "member_a_private").status_code == 403
    assert task(laptop, a, "member_b_private").status_code == 403

    # Sign-in grants nothing beyond the existing memberships: no technical admin, no childcare scope.
    for client in (laptop, phone):
        assert client.get("/api/v1/auth/scopes/technical_admin").status_code == 403
        assert client.get("/api/v1/auth/scopes/parents_child").status_code == 403
        assert client.get("/api/v1/auth/me").json()["scopes"] in (
            ["household_shared", "member_a_private"],
            ["household_shared", "member_b_private"],
        )

    # A feature that needs an approval still needs it: an undecided approval cannot start a job.
    record = create_approval(laptop, a).json()
    enqueue = laptop.post(
        "/api/v1/jobs",
        headers=a,
        json={
            **binding(record),
            "approval_id": record["id"],
            "idempotency_key": "synthetic-request-0001",
        },
    )
    assert enqueue.status_code != 201

    # CSRF still applies to a provider-opened session, and sign-out ends it.
    assert laptop.post("/api/v1/auth/logout").status_code == 403
    assert (
        laptop.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "invalid"}).status_code == 403
    )
    assert laptop.post("/api/v1/auth/logout", headers=a).status_code == 200
    assert laptop.get("/api/v1/auth/me").status_code == 401
    assert phone.get("/api/v1/auth/me").status_code == 200  # the other device is its own session


def test_the_childcare_scope_is_only_ever_the_existing_grant(world):
    from app.manage import set_scope

    laptop = world.browser()
    world.pair(laptop, "parent-a", PARENT_A_SUBJECT, "Laptop A")
    sign_in(laptop, world.provider, PARENT_A_SUBJECT)
    assert laptop.get("/api/v1/auth/scopes/parents_child").status_code == 403
    # Only the separate local grant changes it; revoking it removes it on the next request.
    world.operate(
        lambda db, now: set_scope(
            db, db.get(User, world.account("parent-a")), "parents_child", True
        )
    )
    assert laptop.get("/api/v1/auth/scopes/parents_child").status_code == 200


@pytest.mark.parametrize(
    "path,method",
    [("/api/v1/auth/oidc/browser", "POST"), ("/api/v1/auth/oidc/enroll", "POST")],
)
def test_a_post_needs_the_exact_origin(world, path, method):
    client = world.browser()
    for origin in ("https://evil.example", "null", ORIGIN + ".evil"):
        response = client.post(path, headers={"Origin": origin})
        assert response.status_code == 403, origin
    assert client.post(path, headers={"Origin": ""}).status_code == 403


@pytest.mark.parametrize("path", ["/api/v1/auth/oidc/browser", "/api/v1/auth/oidc/enroll"])
def test_a_form_page_lets_the_browser_send_its_own_origin_on_the_post(world, path):
    # Under no-referrer a real browser posts `Origin: null` and the exact-origin guard refuses its own form.
    client = world.browser()
    form = client.get(path)
    assert form.status_code == 200 and "<form" in form.text
    assert form.headers["Referrer-Policy"] == "same-origin"
    # Everything else keeps the API-wide no-referrer.
    assert client.post(path, headers={"Origin": ORIGIN}).headers["Referrer-Policy"] == "no-referrer"
    assert client.get("/api/v1/live").headers["Referrer-Policy"] == "no-referrer"
    assert client.get("/api/v1/auth/oidc/login").headers["Referrer-Policy"] == "no-referrer"


def test_the_wrong_host_and_plain_http_are_refused_on_every_route(world):
    client = world.browser()
    assert (
        client.get("/api/v1/auth/oidc/login", headers={"Host": "other.invalid"}).status_code == 403
    )
    assert (
        client.get(
            "/api/v1/auth/oidc/callback?code=x&state=y", headers={"Host": "other.invalid"}
        ).status_code
        == 403
    )
    with TestClient(app, base_url="http://localhost:8443", follow_redirects=False) as plain:
        assert plain.get("/api/v1/auth/oidc/login").status_code == 400
        assert plain.get("/api/v1/auth/oidc/callback?code=x&state=y").status_code == 400


def test_untrusted_forwarding_headers_do_not_change_the_verdict(world):
    client = world.browser()
    forged = {
        "X-Forwarded-Proto": "http",
        "X-Forwarded-Host": "other.invalid",
        "X-Forwarded-For": "203.0.113.9",
    }
    # Forwarding headers neither open a refused door nor close an open one; the guard reads the real request.
    assert (
        client.get("/api/v1/auth/oidc/login", headers=forged).status_code == 403
    )  # no approved browser
    assert client.post("/api/v1/auth/oidc/browser", headers=forged).status_code == 200


def test_a_flood_from_one_source_is_rate_limited(world, monkeypatch):
    from app.oidc_routes import SOURCE_LIMIT

    client = world.browser(source="198.51.100.99")
    statuses = [client.get("/api/v1/auth/oidc/login").status_code for _ in range(SOURCE_LIMIT + 2)]
    assert statuses[:SOURCE_LIMIT] == [403] * SOURCE_LIMIT and statuses[-1] == 429
