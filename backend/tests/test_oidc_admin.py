"""Spec 122 (provisional number): the local operator command. In-process (the owner check is in the PostgreSQL module)."""

import pytest
from oidc_fixtures import PARENT_A_SUBJECT
from oidc_support import enroll, request_browser, sign_in
from sqlalchemy import select

from app import identity, oidc_admin
from app.config import settings
from app.models import AuditEvent, OidcBrowser, OidcLink


@pytest.fixture
def command(monkeypatch, world):
    monkeypatch.setattr(oidc_admin, "SessionLocal", world.store)
    lines = []

    def run(*argv, environment="test"):
        lines.clear()
        status = oidc_admin.main(["--environment", environment, *argv], out=lines.append)
        return status, list(lines)

    return run


def test_the_whole_operator_sequence_links_and_approves_through_the_command(command, world):
    client = world.browser()
    pairing_code = request_browser(client)
    status, out = command(
        "approve-browser", "--code", pairing_code, "--slug", "parent-a", "--label", "Laptop"
    )
    assert status == 0 and out[0].endswith("approved")
    assert command("browsers")[1][0].split()[2] == "approved"

    status, out = command("enroll", "--slug", "parent-a")
    code = out[1].split()[1]
    assert status == 0 and out[0].startswith("enrollment ")
    assert (
        enroll(client, world.provider, code, PARENT_A_SUBJECT, "Synthetic Parent A").status_code
        == 200
    )
    status, out = command("pairings")
    assert status == 0 and "account parent-a" in out[0] and "hint Synthetic Parent A" in out[0]
    assert PARENT_A_SUBJECT not in out[0]  # only a digest is shown
    enrollment = out[0].split()[1]

    assert command("confirm-link", "--enrollment", enrollment)[1][0].endswith("confirmed")
    assert sign_in(client, world.provider, PARENT_A_SUBJECT).status_code == 303

    status, out = command("revoke-link", "--slug", "parent-a")
    assert status == 0 and "1 sessions revoked" in out[0]
    assert client.get("/api/v1/auth/me").status_code == 401
    with world.store() as db:
        browser = db.scalar(select(OidcBrowser.id))
    assert command("revoke-browser", "--id", str(browser))[0] == 0
    with world.store() as db:
        names = {e.event_type for e in db.scalars(select(AuditEvent))}
        assert {
            "oidc.browser_approved",
            "oidc.enrollment_created",
            "oidc.link_confirmed",
            "oidc.link_revoked",
            "oidc.browser_revoked",
        } <= names
        operator_rows = db.scalars(
            select(AuditEvent).where(AuditEvent.initiator_type == "local_admin")
        ).all()
        assert all(
            PARENT_A_SUBJECT not in str(r.metadata_json) + str(r.after_json) for r in operator_rows
        )
        assert db.scalar(select(OidcLink)).revoked_at is not None


def test_refusals_are_reported_and_change_nothing(command, world):
    status, out = command("confirm-link", "--enrollment", "00000000-0000-0000-0000-000000000000")
    assert (status, out) == (1, ["refused: pairing_unknown"])
    assert command("enroll", "--slug", "nobody")[1] == ["refused: user_unknown"]
    assert command("approve-browser", "--code", "ABCDEFGH", "--slug", "parent-a", "--label", "x")[
        1
    ] == ["refused: browser_unknown"]
    assert command("revoke-link", "--slug", "parent-a")[1] == ["refused: link_unknown"]
    with world.store() as db:
        assert db.scalar(select(OidcLink)) is None


@pytest.mark.parametrize(
    "argv",
    [
        ["enroll"],
        ["confirm-link"],
        ["confirm-link", "--enrollment", "not-an-id"],
        ["revoke-browser", "--id", "1"],
        ["approve-browser", "--code", "X", "--slug", "parent-a"],
        ["browsers", "--database", "x"],
    ],
)
def test_bad_command_lines_are_argument_errors(command, argv):
    with pytest.raises(SystemExit) as stop:
        command(*argv)
    assert stop.value.code == 2


@pytest.mark.parametrize("environment", ["staging", "production", "family"])
def test_other_environments_stay_refused(command, environment):
    with pytest.raises(SystemExit) as stop:
        command("browsers", environment=environment)
    assert stop.value.code == 2


def test_the_environment_must_match_the_configuration(command):
    with pytest.raises(SystemExit) as stop:
        command("browsers", environment="development")
    assert stop.value.code == 2


def test_the_family_installation_needs_the_exact_database_and_the_owner_connection(
    command, monkeypatch
):
    monkeypatch.setattr(settings, "env", "family_alpha")
    monkeypatch.setattr(settings, "postgres_db", "butler_synthetic_family")
    with pytest.raises(SystemExit):
        oidc_admin.main(["--environment", "family_alpha", "browsers"])
    with pytest.raises(SystemExit):
        oidc_admin.main(["--environment", "family_alpha", "browsers", "--database", "other"])
    # SQLite is not the owner connection, so the preflight refuses before anything is read.
    with pytest.raises(ValueError, match="PostgreSQL"):
        oidc_admin.main(
            ["--environment", "family_alpha", "browsers", "--database", "butler_synthetic_family"]
        )


def test_the_enrolment_code_is_stored_only_as_a_hash(command, world):
    code = command("enroll", "--slug", "parent-a")[1][1].split()[1]
    with world.store() as db:
        from app.models import OidcEnrollment

        row = db.scalar(select(OidcEnrollment))
        assert row.code_hash == identity.digest(code) and code not in row.code_hash
