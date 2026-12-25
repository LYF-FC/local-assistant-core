"""Spec 122 O4 O5 O6 (provisional number): per-browser limit, MFA record, clearing pending approvals. In-process."""

import pytest
from oidc_fixtures import PARENT_A_SUBJECT, account
from oidc_support import request_browser, sign_in
from sqlalchemy import select

from app import oidc_admin, oidc_pairing
from app.models import AuditEvent, OidcBrowser

STATUS = "/api/v1/auth/oidc/status"
SHARED_SOURCE = "198.51.100.77"  # behind the proxy every visitor looks like this


@pytest.fixture
def paired(world):
    desktop = world.browser(source=SHARED_SOURCE)
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop", "Synthetic Parent A")
    return desktop


def exhaust_shared_limit(world):
    stranger = world.browser(source=SHARED_SOURCE)
    codes = [stranger.get(STATUS).status_code for _ in range(40)]
    assert codes[:30] == [200] * 30 and set(codes[30:]) == {429}
    return stranger


def test_a_stranger_exhausting_the_shared_limit_does_not_block_an_approved_browser(world, paired):
    stranger = exhaust_shared_limit(world)
    assert stranger.get(STATUS).status_code == 429  # unknown browsers keep the shared limit
    assert paired.get(STATUS).json() == {"enabled": True, "browser": "approved"}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303


def test_an_approved_browser_has_its_own_limit_and_a_pending_one_has_none(world, paired):
    codes = [paired.get(STATUS).status_code for _ in range(35)]
    assert codes[0] == 200 and 429 in codes  # its own key still limits it
    assert (
        world.browser(source=SHARED_SOURCE).get(STATUS).status_code == 200
    )  # shared key untouched
    pending = world.browser(source=SHARED_SOURCE)
    request_browser(pending)
    stranger = world.browser(source=SHARED_SOURCE)
    assert 429 in [stranger.get(STATUS).status_code for _ in range(40)]
    assert pending.get(STATUS).status_code == 429  # pending is not approved: shared key


def test_a_revoked_browser_falls_back_to_the_shared_limit(world, paired):
    exhaust_shared_limit(world)
    with world.store() as db:
        browser_id = db.scalar(select(OidcBrowser.id))
    world.operate(lambda db, now: oidc_pairing.revoke_browser(db, browser_id, now))
    assert paired.get(STATUS).status_code == 429


def logins(world):
    with world.store() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "oidc.login"))
        return [row.metadata_json for row in rows]


def test_the_audit_records_what_the_provider_reported_about_mfa(world, paired):
    world.provider.tamper = {"claims": {"acr": "urn:example:mfa", "amr": ["pwd", "otp"]}}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    world.provider.tamper = {}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    world.provider.tamper = {"claims": {"amr": ["pwd"], "acr": "x" * 500}}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    first, second, third = logins(world)
    assert first["mfa_reported"] is True and first["acr"] == "urn:example:mfa"
    assert first["amr"] == ["pwd", "otp"]
    assert second["mfa_reported"] is False and second["acr"] is None and second["amr"] == []
    assert third["mfa_reported"] is False and len(third["acr"]) <= 64


def test_a_malformed_mfa_claim_never_blocks_sign_in_and_is_recorded_as_not_reported(world, paired):
    world.provider.tamper = {"claims": {"amr": "otp", "acr": 7}}
    assert sign_in(paired, world.provider, PARENT_A_SUBJECT).status_code == 303
    (entry,) = logins(world)
    assert entry["mfa_reported"] is False and entry["amr"] == [] and entry["acr"] is None


@pytest.fixture
def command(monkeypatch, world):
    monkeypatch.setattr(oidc_admin, "SessionLocal", world.store)
    lines = []

    def run(*argv):
        lines.clear()
        status = oidc_admin.main(["--environment", "test", *argv], out=lines.append)
        return status, list(lines)

    return run


def test_the_operator_can_clear_pending_requests_and_leave_everything_else(
    world, paired, command, monkeypatch
):
    monkeypatch.setattr(oidc_pairing, "PENDING_BROWSER_CAP", 2)
    clients = [world.browser(source=f"198.51.100.{n}") for n in (50, 51, 52)]
    results = [client.post("/api/v1/auth/oidc/browser").status_code for client in clients]
    assert results == [200, 200, 429]
    with world.store() as db:
        code = db.scalar(select(OidcBrowser.pairing_code).where(OidcBrowser.state == "pending"))
    assert command("clear-pending") == (0, ["2 pending requests cleared"])
    assert clients[2].post("/api/v1/auth/oidc/browser").status_code == 200
    assert paired.get(STATUS).json()["browser"] == "approved"
    with world.store() as db:
        assert sorted(db.scalars(select(OidcBrowser.state))) == [
            "approved",
            "pending",
            "revoked",
            "revoked",
        ]
        audit = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "oidc.pending_cleared"))
        assert audit.initiator_type == "local_admin" and audit.metadata_json == {"count": 2}
    with pytest.raises(oidc_pairing.Refused):  # a cleared code can no longer be approved
        world.operate(
            lambda db, now: oidc_pairing.approve_browser(
                db, code, account(db, "parent-a"), "Late", now
            )
        )


def test_clearing_with_nothing_pending_says_so(command):
    assert command("clear-pending") == (0, ["0 pending requests cleared"])
