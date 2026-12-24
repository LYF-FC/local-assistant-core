"""Spec 121 C6 on a disposable PostgreSQL: the journal operator command on the family installation.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database ``ws``
fixture: journals, memberships and audit rows can never be deleted, so none may reach the shared migrated
database, whose later downgrade tests would then refuse. Accounts are synthetic. Nothing here touches a
real or family installation: ``family_alpha`` is only the configured environment name of the disposable run.
"""

import sys
import uuid

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import select, text
from test_manage_family_postgres import disposable_login_role

from app import care_provisioning, manage
from app.config import settings
from app.models import AuditEvent, CareJournal, CareJournalMember

pytestmark = pytest.mark.integration

FAMILY = "family_alpha"


@pytest.fixture
def operate(ws, monkeypatch, capsys):
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "postgres_db", ws.db.name)

    def run(*argv, maker=None, database=ws.db.name, environment=FAMILY):
        monkeypatch.setattr(care_provisioning, "SessionLocal", maker or ws.db.owner)
        args = ["care_provisioning", "--environment", environment, *argv]
        if database is not None:
            args += ["--database", database]
        monkeypatch.setattr(sys, "argv", args)
        capsys.readouterr()
        care_provisioning.main()
        return capsys.readouterr().out

    return run


@pytest.fixture
def parent(ws):
    with ws.db.owner.begin() as db:
        return manage.provision(
            db, "fam-parent", "Synthetic parent", SYNTHETIC_PASSWORD, {"parents_child"}
        ).id


def journal_count(ws):
    with ws.db.owner() as db:
        return db.scalar(text("SELECT count(*) FROM care_journals"))


def test_the_table_owning_connection_creates_a_journal_adds_lists_and_revokes_a_parent(
    ws, operate, parent
):
    journal_id = (
        operate("create-journal", "--timezone", "Europe/Paris").split("journal ")[1].split()[0]
    )
    operate("add-member", "--journal-id", journal_id, "--slug", "fam-parent")
    listing = operate("list")
    assert journal_id in listing and "fam-parent active" in listing
    operate("revoke-member", "--journal-id", journal_id, "--slug", "fam-parent")
    assert "fam-parent ended" in operate("list")
    with ws.db.owner() as db:
        member = db.scalar(select(CareJournalMember).where(CareJournalMember.user_id == parent))
        events = list(
            db.scalars(
                select(AuditEvent)
                .where(AuditEvent.entity_id == journal_id)
                .order_by(AuditEvent.occurred_at)
            )
        )
    assert member.active is False and member.ended_at is not None
    assert [e.event_type for e in events] == [
        "admin.care_journal_created",
        "admin.care_member_added",
        "admin.care_member_revoked",
    ]
    assert {e.environment for e in events} == {FAMILY}


def test_a_holder_of_only_another_scope_cannot_be_added(ws, operate):
    with ws.db.owner.begin() as db:
        manage.provision(db, "fam-house", "Synthetic", SYNTHETIC_PASSWORD, {"household_shared"})
    journal_id = operate("create-journal", "--timezone", "UTC").split("journal ")[1].split()[0]
    with pytest.raises(ValueError, match="parents_child"):
        operate("add-member", "--journal-id", journal_id, "--slug", "fam-house")
    with ws.db.owner() as db:
        assert db.scalar(text("SELECT count(*) FROM care_journal_members")) == 0


@pytest.mark.parametrize("argv", [["create-journal", "--timezone", "UTC"], ["list"]])
def test_the_restricted_runtime_role_cannot_run_the_command(ws, operate, argv):
    with pytest.raises(ValueError, match="table-owning"):
        operate(*argv, maker=ws.db.runtime)
    assert journal_count(ws) == 0


@pytest.mark.parametrize("argv", [["create-journal", "--timezone", "UTC"], ["list"]])
def test_a_privileged_connection_that_does_not_own_the_users_table_is_refused(ws, operate, argv):
    with disposable_login_role(ws) as probe, pytest.raises(ValueError, match="table-owning"):
        operate(*argv, maker=probe)
    assert journal_count(ws) == 0


def test_a_database_name_that_is_not_the_connected_one_is_refused(ws, operate, monkeypatch):
    with pytest.raises(SystemExit):
        operate("create-journal", "--timezone", "UTC", database="butler_test_other")
    with pytest.raises(SystemExit):
        operate("create-journal", "--timezone", "UTC", database=None)
    # Configured and named agree, but the connection reaches a different database.
    monkeypatch.setattr(settings, "postgres_db", "butler_test_elsewhere")
    with pytest.raises(ValueError, match="dedicated database"):
        operate("create-journal", "--timezone", "UTC", database="butler_test_elsewhere")
    assert journal_count(ws) == 0


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_stay_refused(ws, operate, environment):
    with pytest.raises(SystemExit):
        operate("create-journal", "--timezone", "UTC", environment=environment)
    assert journal_count(ws) == 0


def test_an_unknown_journal_and_an_unknown_timezone_are_refused(ws, operate, parent):
    with pytest.raises(ValueError, match="Journal not found"):
        operate("add-member", "--journal-id", str(uuid.uuid4()), "--slug", "fam-parent")
    with pytest.raises(ValueError, match="timezone"):
        operate("create-journal", "--timezone", "Mars/Olympus")
    with ws.db.owner() as db:
        assert db.scalar(select(CareJournal.id)) is None
