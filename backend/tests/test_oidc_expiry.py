"""Spec 122 O7: an approved browser expires 180 days after its last successful sign-in, and a sign-in renews it.

In-process (SQLite), with the clock moved by patching ``identity.now_utc``. The database half (the trigger, the
column grant, the check constraint) is proved by ``integration/test_oidc_postgres.py``, which does not run here.
"""

from datetime import timedelta

import pytest
from oidc_fixtures import OUTSIDER_SUBJECT, PARENT_A_SUBJECT
from oidc_support import PHONE_AGENT, request_browser, sign_in
from sqlalchemy import func, select

from app import identity, oidc_pairing
from app.models import AuditEvent, AuthSession, OidcBrowser, OidcSession, User

REAL_NOW = identity.now_utc
LIFETIME = timedelta(days=180)
BROWSER_COOKIE = oidc_pairing.BROWSER_COOKIE


@pytest.fixture
def paired(world):
    desktop = world.browser()
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop", "Synthetic Parent A")
    return desktop


def browser_row(world):
    with world.store() as db:
        row = db.scalar(select(OidcBrowser).where(OidcBrowser.state != "pending"))
        db.expunge(row)
        return row


def move_to(monkeypatch, instant):
    monkeypatch.setattr(identity, "now_utc", lambda: instant)


def last_sign_in(world):
    return identity.aware(browser_row(world).last_signin_at)


def refusals(world):
    with world.store() as db:
        return [
            row.metadata_json["reason"]
            for row in db.scalars(
                select(AuditEvent)
                .where(AuditEvent.event_type == "oidc.login_refused")
                .order_by(AuditEvent.occurred_at)
            )
        ]


def test_approval_starts_the_clock_and_the_lifetime_is_180_days(world, paired):
    row = browser_row(world)
    assert oidc_pairing.BROWSER_LIFETIME == LIFETIME
    assert row.last_signin_at is not None
    assert identity.aware(row.last_signin_at) == identity.aware(row.approved_at)
    assert oidc_pairing.browser_expires_at(row) == identity.aware(row.approved_at) + LIFETIME


@pytest.mark.parametrize(
    ("offset", "signs_in"),
    [
        (LIFETIME - timedelta(seconds=1), True),
        (LIFETIME, False),  # the instant of expiry is already expired
        (LIFETIME + timedelta(seconds=1), False),
    ],
)
def test_the_boundary_is_exactly_180_days_after_the_last_sign_in(
    world, paired, monkeypatch, offset, signs_in
):
    move_to(monkeypatch, last_sign_in(world) + offset)
    response = sign_in(paired, world.provider, PARENT_A_SUBJECT, "Synthetic Parent A")
    assert (response.status_code == 303) is signs_in, response.text
    assert (identity.COOKIE in paired.cookies) is signs_in


def test_a_successful_sign_in_renews_the_browser_for_another_180_days(world, paired, monkeypatch):
    first = last_sign_in(world)
    second = first + timedelta(days=100)
    move_to(monkeypatch, second)
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    assert last_sign_in(world) == second
    # Past the original 180 days, inside the renewed 180 days.
    third = first + timedelta(days=100 + 179)
    move_to(monkeypatch, third)
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    assert last_sign_in(world) == third
    # And the renewed window ends 180 days after the last sign-in, not the first.
    move_to(monkeypatch, third + LIFETIME)
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403


def test_the_device_cookie_is_renewed_with_the_same_value_and_a_fresh_180_days(world, paired):
    value = paired.cookies[BROWSER_COOKIE]
    response = sign_in(paired, world.provider, PARENT_A_SUBJECT)
    renewed = [
        c for c in response.headers.get_list("set-cookie") if c.startswith(f"{BROWSER_COOKIE}=")
    ]
    assert len(renewed) == 1 and renewed[0].startswith(f"{BROWSER_COOKIE}={value};")
    assert f"Max-Age={int(LIFETIME.total_seconds())}" in renewed[0]
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert attribute in renewed[0]
    assert "Domain=" not in renewed[0]
    assert paired.cookies[BROWSER_COOKIE] == value


def test_a_refused_sign_in_renews_nothing_and_sets_no_device_cookie(world, paired):
    before = last_sign_in(world)
    response = sign_in(paired, world.provider, OUTSIDER_SUBJECT, "Synthetic Outsider")
    assert response.status_code == 403
    assert not [
        c for c in response.headers.get_list("set-cookie") if c.startswith(f"{BROWSER_COOKIE}=")
    ]
    assert last_sign_in(world) == before


def test_an_expired_browser_gets_the_same_denial_as_any_other_and_no_session(
    world, paired, monkeypatch
):
    unlinked = sign_in(paired, world.provider, OUTSIDER_SUBJECT, "Synthetic Outsider")
    expiry = last_sign_in(world) + LIFETIME
    move_to(monkeypatch, expiry)
    sessions = (
        len(world.operate(lambda db, now: db.scalars(select(AuthSession)).all())),
        len(world.operate(lambda db, now: db.scalars(select(OidcSession)).all())),
    )
    calls = len(world.provider.calls)
    # The login does not even reach the provider...
    denied = paired.get("/api/v1/auth/oidc/login")
    assert denied.status_code == 403 and len(world.provider.calls) == calls
    assert denied.text == unlinked.text
    assert identity.COOKIE not in paired.cookies
    # ...and a callback that was started while the browser was still valid is refused the same way.
    move_to(monkeypatch, expiry - timedelta(seconds=30))
    started = paired.get("/api/v1/auth/oidc/login")
    assert started.status_code == 303
    move_to(monkeypatch, expiry)
    late = paired.get(world.provider.authorize(started.headers["location"], PARENT_A_SUBJECT))
    assert late.status_code == 403 and late.text == unlinked.text
    assert identity.COOKIE not in paired.cookies
    assert (
        len(world.operate(lambda db, now: db.scalars(select(AuthSession)).all())),
        len(world.operate(lambda db, now: db.scalars(select(OidcSession)).all())),
    ) == sessions
    assert refusals(world)[-2:] == ["browser_expired", "browser_expired"]
    assert last_sign_in(world) + LIFETIME == expiry  # not renewed by the refusal


def test_an_expired_browser_holds_no_live_session(world, paired, monkeypatch):
    sign_in(paired, world.provider, PARENT_A_SUBJECT)
    assert paired.get("/api/v1/auth/me").status_code == 200
    move_to(monkeypatch, last_sign_in(world) + LIFETIME)
    assert paired.get("/api/v1/auth/me").status_code == 401
    assert paired.post("/api/v1/auth/session", json={}).status_code == 401
    with world.store() as db:
        # No session of this browser is still inside its own lifetime at the moment of expiry.
        live = db.scalars(
            select(AuthSession).where(
                AuthSession.id.in_(select(OidcSession.session_id)), AuthSession.revoked_at.is_(None)
            )
        ).all()
        assert all(identity.aware(row.expires_at) <= identity.now_utc() for row in live)
    assert identity.SESSION_LIFETIME < LIFETIME


def test_the_status_of_an_expired_browser_is_unknown_and_it_earns_no_limit_key(
    world, paired, monkeypatch
):
    assert paired.get("/api/v1/auth/oidc/status").json()["browser"] == "approved"
    move_to(monkeypatch, last_sign_in(world) + LIFETIME)
    assert paired.get("/api/v1/auth/oidc/status").json()["browser"] == "unknown"


def test_an_expired_browser_must_be_approved_again_with_a_new_device_cookie(
    world, paired, monkeypatch
):
    old_cookie = paired.cookies[BROWSER_COOKIE]
    old = browser_row(world)
    move_to(monkeypatch, last_sign_in(world) + LIFETIME)
    code = request_browser(paired)  # a second request gives a fresh pending row and cookie
    assert paired.cookies[BROWSER_COOKIE] != old_cookie
    assert code != old.pairing_code
    # The expired row cannot be approved again, so approval always goes through a new pending request.
    with pytest.raises(oidc_pairing.Refused) as refusal:
        world.operate(
            lambda db, now: oidc_pairing.approve_browser(
                db, old.pairing_code, db.query(User).filter_by(slug="parent-a").one(), "Again", now
            )
        )
    assert refusal.value.reason == "browser_unknown"
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403  # pending only
    world.operate(
        lambda db, now: oidc_pairing.approve_browser(
            db, code, db.query(User).filter_by(slug="parent-a").one(), "Desktop again", now
        )
    )
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    with world.store() as db:
        assert db.scalar(select(func.count()).select_from(OidcBrowser)) == 2


def test_a_revoked_browser_stays_revoked_and_is_never_renewed(world, paired, monkeypatch):
    before = last_sign_in(world)
    row = browser_row(world)
    world.operate(lambda db, now: oidc_pairing.revoke_browser(db, row.id, now))
    move_to(monkeypatch, before + timedelta(days=10))
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403
    assert refusals(world)[-1] == "browser_unapproved"
    assert browser_row(world).state == "revoked" and last_sign_in(world) == before
    # Asking again with the same cookie still shows it is no longer approved and creates nothing.
    again = paired.post("/api/v1/auth/oidc/browser")
    assert again.status_code == 403
    with world.store() as db:
        assert db.scalar(select(func.count()).select_from(OidcBrowser)) == 1


def test_an_expired_browser_can_still_be_revoked_by_the_operator(world, paired, monkeypatch):
    row = browser_row(world)
    move_to(monkeypatch, last_sign_in(world) + LIFETIME + timedelta(days=1))
    world.operate(lambda db, now: oidc_pairing.revoke_browser(db, row.id, now))
    assert browser_row(world).state == "revoked"


def test_a_second_device_of_the_same_account_keeps_its_own_clock(world, paired, monkeypatch):
    phone = world.browser(PHONE_AGENT, "198.51.100.20")
    first = last_sign_in(world)
    move_to(monkeypatch, first + timedelta(days=170))
    world.approve(phone, "parent-a", "Phone")  # approved on day 170, so valid until day 350
    move_to(monkeypatch, first + timedelta(days=181))
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 403
    assert sign_in(phone, world.provider, PARENT_A_SUBJECT).status_code == 303


def test_the_operator_list_says_which_browsers_have_expired(world, paired):
    row = browser_row(world)
    assert oidc_pairing.browser_status(row, identity.now_utc()) == "approved"
    expiry = identity.aware(row.last_signin_at) + LIFETIME
    assert oidc_pairing.browser_status(row, expiry) == "expired"
    assert oidc_pairing.browser_status(row, expiry - timedelta(seconds=1)) == "approved"
