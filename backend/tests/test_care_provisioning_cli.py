"""Spec 121 C6: the operator command for the childcare journal, and the family scope it needs.

SQLite proves the argument guards, the refusals before any write and the command's behaviour on a
development/test database. The table-owner guard needs real PostgreSQL roles and lives in
``integration/test_care_provisioning_family_postgres.py`` (written, not run where this was authored).
Synthetic principals only.
"""

import sys
import uuid

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import func, select

from app import care_provisioning as ops
from app import manage
from app.config import settings
from app.manage import provision
from app.models import AuditEvent, CareJournal, CareJournalMember


@pytest.fixture
def cli(auth_store, monkeypatch, capsys):
    """Run the command against the SQLite test store as the `test` environment."""
    monkeypatch.setattr(ops, "SessionLocal", auth_store)

    def run(*argv, environment="test"):
        monkeypatch.setattr(sys, "argv", ["care_provisioning", "--environment", environment, *argv])
        capsys.readouterr()
        ops.main()
        return capsys.readouterr().out

    return run


@pytest.fixture
def parents(auth_store):
    with auth_store.begin() as db:
        for slug, scopes in (
            ("pa", {"parents_child"}),
            ("pb", {"parents_child"}),
            ("hh", {"household_shared"}),
        ):
            provision(db, slug, "Synthetic " + slug, SYNTHETIC_PASSWORD, scopes)


def counts(auth_store):
    with auth_store() as db:
        return (
            db.scalar(select(func.count()).select_from(CareJournal)),
            db.scalar(select(func.count()).select_from(CareJournalMember)),
            db.scalar(select(func.count()).select_from(AuditEvent)),
        )


# --- family scope -------------------------------------------------------------------------------


def test_the_family_installation_may_give_the_parent_scope():
    assert "parents_child" in manage.FAMILY_SCOPES
    assert manage.FAMILY_SCOPES == {"household_shared", "technical_admin", "parents_child"}


def test_family_create_user_with_the_parent_scope_passes_the_scope_check(auth_store, monkeypatch):
    # Under SQLite the command stops at the PostgreSQL requirement, after the scope check: that is
    # a ValueError. A refused scope would be a SystemExit from the argument parser instead.
    monkeypatch.setattr(settings, "env", "family_alpha")
    monkeypatch.setattr(settings, "postgres_db", "synthetic_family")
    monkeypatch.setattr(manage, "SessionLocal", auth_store)
    argv = ["manage", "--environment", "family_alpha", "--database", "synthetic_family"]
    monkeypatch.setattr(
        sys,
        "argv",
        [*argv, "create-user", "--slug", "p", "--display-name", "P", "--scope", "parents_child"],
    )
    with pytest.raises(ValueError, match="PostgreSQL"):
        manage.main()


@pytest.mark.parametrize("scope", ["finance_private", "member_a_private"])
def test_other_private_scopes_stay_refused_on_the_family_installation(
    auth_store, monkeypatch, scope
):
    monkeypatch.setattr(settings, "env", "family_alpha")
    monkeypatch.setattr(settings, "postgres_db", "synthetic_family")
    monkeypatch.setattr(manage, "SessionLocal", auth_store)
    monkeypatch.setattr(
        sys,
        "argv",
        ["manage", "--environment", "family_alpha", "--database", "synthetic_family",
         "create-user", "--slug", "p", "--display-name", "P", "--scope", scope],
    )  # fmt: skip
    with pytest.raises(SystemExit):
        manage.main()


# --- the command on a development/test database --------------------------------------------------


def test_create_journal_add_list_and_revoke_member(cli, auth_store, parents):
    out = cli("create-journal", "--timezone", "Europe/Paris")
    journal_id = uuid.UUID(out.split("journal ")[1].split()[0])
    cli("add-member", "--journal-id", str(journal_id), "--slug", "pa")
    cli("add-member", "--journal-id", str(journal_id), "--slug", "pb")
    listing = cli("list")
    assert str(journal_id) in listing and "Europe/Paris" in listing
    assert "pa" in listing and "pb" in listing and "active" in listing
    cli("revoke-member", "--journal-id", str(journal_id), "--slug", "pb")
    listing = cli("list")
    assert "pb" in listing and "ended" in listing
    with auth_store() as db:
        active = {
            m.active
            for m in db.scalars(
                select(CareJournalMember).where(CareJournalMember.journal_id == journal_id)
            )
        }
        assert active == {True, False}
        events = [
            e.event_type
            for e in db.scalars(select(AuditEvent).where(AuditEvent.entity_id == str(journal_id)))
        ]
    assert sorted(events) == sorted(
        [
            "admin.care_journal_created",
            "admin.care_member_added",
            "admin.care_member_added",
            "admin.care_member_revoked",
        ]
    )


def test_list_prints_no_secrets_and_changes_nothing(cli, auth_store, parents):
    cli("create-journal", "--timezone", "UTC")
    before = counts(auth_store)
    out = cli("list")
    assert counts(auth_store) == before
    assert SYNTHETIC_PASSWORD not in out and "password" not in out.lower()


@pytest.mark.parametrize(
    "argv, message",
    [
        (["create-journal", "--timezone", "Mars/Olympus"], "timezone"),
        (["add-member", "--journal-id", str(uuid.uuid4()), "--slug", "pa"], "Journal not found"),
        (
            ["revoke-member", "--journal-id", str(uuid.uuid4()), "--slug", "pa"],
            "No active membership",
        ),
    ],
)
def test_bad_input_is_refused_and_writes_nothing(cli, auth_store, parents, argv, message):
    before = counts(auth_store)
    with pytest.raises(ValueError, match=message):
        cli(*argv)
    assert counts(auth_store) == before


def test_a_member_must_hold_the_parent_scope_and_exist(cli, auth_store, parents):
    journal_id = cli("create-journal", "--timezone", "UTC").split("journal ")[1].split()[0]
    before = counts(auth_store)
    with pytest.raises(ValueError, match="parents_child"):
        cli("add-member", "--journal-id", journal_id, "--slug", "hh")
    with pytest.raises(ValueError, match="User not found"):
        cli("add-member", "--journal-id", journal_id, "--slug", "nobody")
    assert counts(auth_store) == before


def test_a_second_membership_and_a_second_revocation_are_refused(cli, parents):
    journal_id = cli("create-journal", "--timezone", "UTC").split("journal ")[1].split()[0]
    cli("add-member", "--journal-id", journal_id, "--slug", "pa")
    with pytest.raises(ValueError, match="already exists"):
        cli("add-member", "--journal-id", journal_id, "--slug", "pa")
    cli("revoke-member", "--journal-id", journal_id, "--slug", "pa")
    with pytest.raises(ValueError, match="No active membership"):
        cli("revoke-member", "--journal-id", journal_id, "--slug", "pa")
    with pytest.raises(ValueError, match="already exists"):
        cli("add-member", "--journal-id", journal_id, "--slug", "pa")


# --- guards, same as app.manage -------------------------------------------------------------------


@pytest.mark.parametrize("environment", ["staging", "production", "anything"])
def test_environments_other_than_the_three_are_refused(cli, auth_store, environment):
    before = counts(auth_store)
    with pytest.raises(SystemExit):
        cli("create-journal", "--timezone", "UTC", environment=environment)
    assert counts(auth_store) == before


def test_an_environment_that_does_not_match_the_configuration_is_refused(cli, auth_store):
    before = counts(auth_store)
    with pytest.raises(SystemExit):
        cli("create-journal", "--timezone", "UTC", environment="development")
    assert counts(auth_store) == before


def test_a_database_flag_outside_the_family_installation_is_refused(cli, auth_store):
    with pytest.raises(SystemExit):
        cli("create-journal", "--timezone", "UTC", "--database", "anything")
    assert counts(auth_store)[0] == 0


@pytest.mark.parametrize(
    "argv",
    [
        ["create-journal", "--timezone", "UTC"],
        ["list"],
        ["add-member", "--journal-id", "00000000-0000-0000-0000-000000000001", "--slug", "pa"],
        ["revoke-member", "--journal-id", "00000000-0000-0000-0000-000000000001", "--slug", "pa"],
    ],
)
class TestFamilyGuards:
    @pytest.fixture(autouse=True)
    def family(self, monkeypatch):
        monkeypatch.setattr(settings, "env", "family_alpha")
        monkeypatch.setattr(settings, "postgres_db", "synthetic_family")

    def test_the_database_name_is_required(self, cli, auth_store, argv):
        with pytest.raises(SystemExit):
            cli(*argv, environment="family_alpha")
        assert counts(auth_store)[0] == 0

    def test_the_database_name_must_equal_the_configured_one(self, cli, auth_store, argv):
        with pytest.raises(SystemExit):
            cli(*argv, "--database", "synthetic_other", environment="family_alpha")
        assert counts(auth_store)[0] == 0

    def test_a_non_postgresql_connection_is_refused_before_any_write(self, cli, auth_store, argv):
        with pytest.raises(ValueError, match="PostgreSQL"):
            cli(*argv, "--database", "synthetic_family", environment="family_alpha")
        assert counts(auth_store)[0] == 0
