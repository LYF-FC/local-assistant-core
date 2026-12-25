"""Spec 122 (provisional number): the sign-in, enrolment, confirmation and approval flow, in-process (SQLite)."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from oidc_fixtures import OUTSIDER_SUBJECT, PARENT_A_SUBJECT, PARENT_B_SUBJECT
from oidc_support import CALLBACK, CLIENT_ID, ISSUER, ORIGIN, PHONE_AGENT, sign_in
from sqlalchemy import func, select

from app import identity, oidc_pairing
from app.models import (
    AuditEvent,
    AuthSession,
    OidcBrowser,
    OidcEnrollment,
    OidcLink,
    OidcSession,
    OidcTransaction,
    User,
)


def count(world, model, *where):
    with world.store() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where))


def events(world, name):
    with world.store() as db:
        return list(db.scalars(select(AuditEvent).where(AuditEvent.event_type == name)))


def start_login(client):
    response = client.get("/api/v1/auth/oidc/login")
    assert response.status_code == 303, response.text
    return response


def signed_in(client):
    assert identity.COOKIE in client.cookies
    return client.get("/api/v1/auth/me")


@pytest.fixture
def paired(world):
    """Parent A linked, and a desktop browser approved for them."""
    desktop = world.browser()
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop", "Synthetic Parent A")
    return desktop


def test_the_authorization_request_carries_state_nonce_pkce_and_the_exact_redirect(world, paired):
    response = start_login(paired)
    target = urlsplit(response.headers["location"])
    query = {key: values[0] for key, values in parse_qs(target.query).items()}
    assert f"{target.scheme}://{target.netloc}{target.path}" == f"{ISSUER}/authorize"
    assert query["response_type"] == "code" and query["scope"] == "openid"
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == ORIGIN + "/api/v1/auth/oidc/callback"
    assert query["code_challenge_method"] == "S256" and len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 40 and len(query["nonce"]) >= 40
    assert query["state"] != query["nonce"]
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-butler_oidc=")
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert "Path=/" in cookie and "Domain=" not in cookie
    with world.store() as db:
        row = db.scalar(select(OidcTransaction).where(OidcTransaction.purpose == "login"))
        # Only hashes of the state, nonce and cookie are stored; the verifier waits for the exchange.
        assert row.state_hash == identity.digest(query["state"])
        assert query["state"] not in row.state_hash and row.code_verifier


def test_a_linked_account_on_an_approved_browser_gets_a_normal_session(world, paired):
    response = sign_in(paired, world.provider, PARENT_A_SUBJECT, "Synthetic Parent A")
    assert response.status_code == 303 and response.headers["location"] == "/"
    cookies = response.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("__Host-butler_session="))
    assert "HttpOnly" in session and "Secure" in session and "SameSite=strict" in session
    me = signed_in(paired)
    assert me.status_code == 200 and me.json()["display_name"] == "Synthetic Parent A"
    assert me.json()["scopes"] == ["household_shared", "member_a_private"]
    # CSRF is the existing flow: the page bootstraps it from the session cookie.
    boot = paired.post("/api/v1/auth/session", json={})
    assert boot.status_code == 200 and len(boot.json()["csrf_token"]) >= 40
    with world.store() as db:
        label = db.scalar(select(OidcSession))
        assert label is not None and db.get(AuthSession, label.session_id).revoked_at is None
        # The transaction cookie is gone and the verifier was cleared on use.
        transaction = db.scalar(select(OidcTransaction).where(OidcTransaction.purpose == "login"))
        assert transaction.consumed_at is not None and transaction.code_verifier is None
    assert len(events(world, "oidc.login")) == 1


def test_a_valid_provider_account_that_is_not_linked_gets_nothing(world, paired):
    users, links, sessions = (count(world, m) for m in (User, OidcLink, AuthSession))
    response = sign_in(paired, world.provider, OUTSIDER_SUBJECT, "Synthetic Outsider")
    assert response.status_code == 403
    assert (
        "set-cookie" not in response.headers
        or identity.COOKIE not in response.headers["set-cookie"]
    )
    assert identity.COOKIE not in paired.cookies
    assert (count(world, User), count(world, OidcLink), count(world, AuthSession)) == (
        users,
        links,
        sessions,
    )
    refused = events(world, "oidc.login_refused")
    assert refused[-1].metadata_json["reason"] == "unlinked"


def test_an_unapproved_browser_cannot_even_start_and_never_approves_itself(world, paired):
    stranger = world.browser(PHONE_AGENT, "198.51.100.20")
    calls = len(world.provider.calls)
    assert stranger.get("/api/v1/auth/oidc/login").status_code == 403  # no device cookie at all
    page = stranger.post("/api/v1/auth/oidc/browser")
    assert page.status_code == 200 and "Read this code" in page.text
    assert stranger.get("/api/v1/auth/oidc/login").status_code == 403  # pending is not approved
    assert len(world.provider.calls) == calls  # the provider was never contacted
    with world.store() as db:
        assert db.scalar(select(OidcBrowser).where(OidcBrowser.state == "pending")) is not None
    # Asking again with the same cookie never creates a second row or an approval.
    before = count(world, OidcBrowser)
    stranger.post("/api/v1/auth/oidc/browser")
    assert count(world, OidcBrowser) == before


def test_a_browser_approved_for_another_account_does_not_sign_in_the_linked_account(world, paired):
    phone = world.browser(PHONE_AGENT, "198.51.100.20")
    world.pair(phone, "parent-b", PARENT_B_SUBJECT, "Phone B", "Synthetic Parent B")
    # Parent B's identity arriving on the browser approved for parent A is refused.
    response = sign_in(paired, world.provider, PARENT_B_SUBJECT)
    assert response.status_code == 403 and identity.COOKIE not in paired.cookies
    assert events(world, "oidc.login_refused")[-1].metadata_json["reason"] == "browser_account"
    assert sign_in(phone, world.provider, PARENT_B_SUBJECT).status_code == 303


def test_a_disabled_account_cannot_sign_in(world, paired):
    from app.manage import set_active

    world.operate(
        lambda db, now: set_active(db, db.query(User).filter_by(slug="parent-a").one(), False)
    )
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403
    assert identity.COOKIE not in paired.cookies


def test_a_replayed_callback_and_a_foreign_cookie_are_refused_before_the_provider(world, paired):
    start = start_login(paired)
    callback = world.provider.authorize(start.headers["location"], PARENT_A_SUBJECT)
    other = world.browser(PHONE_AGENT, "198.51.100.30")
    held = paired.cookies.get(oidc_pairing.TRANSACTION_COOKIE)
    calls = len(world.provider.calls)
    assert other.get(callback).status_code == 403  # state without the transaction cookie
    assert len(world.provider.calls) == calls
    assert paired.get(callback).status_code == 303  # the real browser still can
    paired.cookies.delete(identity.COOKIE)
    # The cookie was deleted by the callback; a replay holding a copy is still refused as spent.
    paired.cookies.set(oidc_pairing.TRANSACTION_COOKIE, held, domain="localhost.local", path="/")
    assert paired.get(callback).status_code == 403
    assert identity.COOKIE not in paired.cookies
    reasons = [e.metadata_json["reason"] for e in events(world, "oidc.callback_failed")]
    assert reasons == ["state_binding", "state_replayed"]


def test_unknown_state_and_expired_state_are_refused(world, paired, monkeypatch):
    start = start_login(paired)
    callback = world.provider.authorize(start.headers["location"], PARENT_A_SUBJECT)
    assert paired.get(CALLBACK + "?code=x&state=invented").status_code == 403
    real = identity.now_utc
    monkeypatch.setattr(identity, "now_utc", lambda: real() + timedelta(minutes=11))
    assert paired.get(callback).status_code == 403
    reasons = [e.metadata_json["reason"] for e in events(world, "oidc.callback_failed")]
    assert reasons == ["state_unknown", "state_expired"]


def test_a_provider_error_response_consumes_the_transaction_and_grants_nothing(world, paired):
    start = start_login(paired)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    assert paired.get(f"{CALLBACK}?error=access_denied&state={state}").status_code == 403
    assert paired.get(f"{CALLBACK}?code=x&state={state}").status_code == 403
    assert [e.metadata_json["reason"] for e in events(world, "oidc.callback_failed")] == [
        "provider_error",
        "state_replayed",
    ]


def test_enrolment_records_only_a_pending_pairing_and_confirmation_creates_one_link(world):
    desktop = world.browser()
    code, row = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.query(User).filter_by(slug="parent-a").one(), now
        )
    )
    from oidc_support import enroll

    response = enroll(desktop, world.provider, code, PARENT_A_SUBJECT, "Synthetic Parent A")
    assert response.status_code == 200 and "Nothing is linked yet" in response.text
    assert identity.COOKIE not in desktop.cookies
    assert (count(world, OidcLink), count(world, AuthSession)) == (0, 0)
    with world.store() as db:
        pending = db.get(OidcEnrollment, row.id)
        assert pending.state == "pending" and pending.pending_hint == "Synthetic Parent A"
        assert pending.pending_subject == PARENT_A_SUBJECT
    # Even with a pending pairing, a login does not work: nothing is linked and no browser is approved.
    assert desktop.get("/api/v1/auth/oidc/login").status_code == 403
    link = world.operate(lambda db, now: oidc_pairing.confirm_link(db, row.id, False, now))
    assert count(world, OidcLink) == 1 and link.subject == PARENT_A_SUBJECT
    with world.store() as db:
        assert db.get(OidcEnrollment, row.id).state == "confirmed"
    assert world.operate(lambda db, now: oidc_pairing.pending_pairings(db)) == []


def test_an_enrolment_code_works_once_and_only_while_it_is_fresh(world, monkeypatch):
    from oidc_support import enroll

    desktop = world.browser()
    code = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.query(User).filter_by(slug="parent-a").one(), now
        )
    )[0]
    assert enroll(desktop, world.provider, code, PARENT_A_SUBJECT).status_code == 200
    assert enroll(desktop, world.provider, code, PARENT_A_SUBJECT).status_code == 403  # spent
    stale = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.query(User).filter_by(slug="parent-b").one(), now
        )
    )[0]
    real = identity.now_utc
    monkeypatch.setattr(identity, "now_utc", lambda: real() + timedelta(minutes=16))
    assert enroll(desktop, world.provider, stale, PARENT_B_SUBJECT).status_code == 403
    assert enroll(desktop, world.provider, "invented-code", PARENT_B_SUBJECT).status_code == 403


def test_an_enrolment_from_another_environment_is_refused(world, monkeypatch):
    from oidc_support import enroll

    from app.config import settings

    desktop = world.browser()
    code = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.query(User).filter_by(slug="parent-a").one(), now
        )
    )[0]
    monkeypatch.setattr(settings, "env", "development")
    assert enroll(desktop, world.provider, code, PARENT_A_SUBJECT).status_code == 403


def test_confirmation_refuses_conflicts_and_replacement_invalidates_sessions(world, paired):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    assert signed_in(paired).status_code == 200
    from oidc_support import enroll

    def pending_for(slug, subject):
        code = world.operate(
            lambda db, now: oidc_pairing.create_enrollment(
                db, db.query(User).filter_by(slug=slug).one(), now
            )
        )[0]
        assert (
            enroll(
                world.browser(PHONE_AGENT, "198.51.100.40"), world.provider, code, subject
            ).status_code
            == 200
        )
        return world.operate(lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id)

    # The same subject for the other account: refused at the callback (already linked), nothing pending.
    code = world.operate(
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.query(User).filter_by(slug="parent-b").one(), now
        )
    )[0]
    clash = enroll(
        world.browser(PHONE_AGENT, "198.51.100.41"), world.provider, code, PARENT_A_SUBJECT
    )
    assert clash.status_code == 403
    assert events(world, "oidc.callback_failed")[-1].metadata_json["reason"] == "already_linked"
    # A second identity for the same account needs an explicit replacement.
    replacement = pending_for("parent-a", "synthetic-subject-parent-a-new")
    with pytest.raises(oidc_pairing.Refused) as refusal:
        world.operate(lambda db, now: oidc_pairing.confirm_link(db, replacement, False, now))
    assert refusal.value.reason == "account_already_linked"
    assert signed_in(paired).status_code == 200  # the refusal changed nothing
    world.operate(lambda db, now: oidc_pairing.confirm_link(db, replacement, True, now))
    assert signed_in(paired).status_code == 401  # the old link's session is gone
    assert count(world, OidcLink, OidcLink.revoked_at.is_(None)) == 1
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403  # old subject
    assert sign_in(paired, world.provider, "synthetic-subject-parent-a-new").status_code == 303


def test_revoking_a_browser_ends_its_sessions_and_it_cannot_return(world, paired):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    assert signed_in(paired).status_code == 200
    with world.store() as db:
        browser_id = db.scalar(select(OidcBrowser.id).where(OidcBrowser.state == "approved"))
    revoked = world.operate(lambda db, now: oidc_pairing.revoke_browser(db, browser_id, now))
    assert revoked == 1
    assert signed_in(paired).status_code == 401  # refresh does not bring it back
    assert paired.post("/api/v1/auth/session", json={}).status_code == 401
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403
    # Asking again with the same cookie shows it is no longer approved and creates nothing.
    before = count(world, OidcBrowser)
    again = paired.post("/api/v1/auth/oidc/browser")
    assert again.status_code == 403 and count(world, OidcBrowser) == before


def test_revoking_a_link_ends_its_sessions(world, paired):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    revoked = world.operate(
        lambda db, now: oidc_pairing.revoke_link(
            db, db.query(User).filter_by(slug="parent-a").one(), now
        )
    )
    assert revoked == 1 and signed_in(paired).status_code == 401
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403


def test_a_browser_pairing_code_cannot_be_reused_or_approved_after_it_expired(world, monkeypatch):
    from oidc_support import request_browser

    client = world.browser()
    code = request_browser(client)
    real = identity.now_utc
    monkeypatch.setattr(identity, "now_utc", lambda: real() + timedelta(minutes=31))
    with pytest.raises(oidc_pairing.Refused) as refusal:
        world.operate(
            lambda db, now: oidc_pairing.approve_browser(
                db, code, db.query(User).filter_by(slug="parent-a").one(), "Late", now
            )
        )
    assert refusal.value.reason == "browser_expired"
    with pytest.raises(oidc_pairing.Refused):
        world.operate(
            lambda db, now: oidc_pairing.approve_browser(
                db, "NOSUCHCODE", db.query(User).filter_by(slug="parent-a").one(), "x", now
            )
        )


def test_pending_browser_requests_are_capped(world, monkeypatch):
    monkeypatch.setattr(oidc_pairing, "PENDING_BROWSER_CAP", 2)
    results = [
        world.browser(source=f"198.51.100.{n}").post("/api/v1/auth/oidc/browser")
        for n in (50, 51, 52)
    ]
    assert [r.status_code for r in results] == [200, 200, 429]
    assert count(world, OidcBrowser) == 2
