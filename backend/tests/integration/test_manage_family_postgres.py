"""Spec 118 on a disposable PostgreSQL: local account provisioning for the dedicated family installation.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database ``ws``
fixture: audit rows can never be deleted, so none may reach the shared migrated database, whose later
downgrade tests would then refuse. A disposable login role stands in for a privileged non-owner; it is
dropped (with its grants) in ``finally``. Passwords are synthetic and test-only.
"""

import sys
from contextlib import contextmanager
from uuid import uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD, client_for
from psycopg import sql
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app import manage
from app.config import settings
from app.models import AuditEvent, AuthSession, User

pytestmark = pytest.mark.integration

FAMILY = "family_alpha"
NEW_PASSWORD = "synthetic-replacement-password-0123456789"


@pytest.fixture
def provision(ws, monkeypatch):
    """Run `app.manage` as the family installation against the fresh database; the connection is chosen per call."""
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "postgres_db", ws.db.name)

    def run(
        *argv, maker=None, password=SYNTHETIC_PASSWORD, database=ws.db.name, environment=FAMILY
    ):
        monkeypatch.setattr(manage, "SessionLocal", maker or ws.db.owner)
        monkeypatch.setattr(manage, "read_password", lambda: password)
        monkeypatch.setattr(sys, "argv", ["manage", "--environment", environment, *argv])
        if database is not None:
            monkeypatch.setattr(sys, "argv", [*sys.argv, "--database", database])
        manage.main()

    return run


def user_row(ws, slug):
    with ws.db.owner() as db:
        return db.scalar(select(User).where(User.slug == slug))


def events(ws, user_id):
    with ws.db.owner() as db:
        return list(
            db.scalars(
                select(AuditEvent)
                .where(AuditEvent.entity_id == str(user_id))
                .order_by(AuditEvent.occurred_at, AuditEvent.id)
            )
        )


def login(ws, slug, password):
    with client_for(ws.db.runtime) as client:
        return client.post("/api/v1/auth/login", json={"slug": slug, "password": password})


@contextmanager
def disposable_login_role(ws):
    """A real PostgreSQL login role with write access but without owning any table."""
    name = "butler_probe_" + uuid4().hex[:10]
    password = "synthetic-probe-password-" + uuid4().hex
    try:
        with ws.db.owner_engine.begin() as connection:
            raw = connection.connection.driver_connection
            connection.exec_driver_sql(
                sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}")
                .format(sql.Identifier(name), sql.Literal(password))
                .as_string(raw)
            )
            connection.exec_driver_sql(
                sql.SQL("GRANT ALL ON ALL TABLES IN SCHEMA public TO {}")
                .format(sql.Identifier(name))
                .as_string(raw)
            )
        engine = create_engine(
            ws.db.owner_engine.url.set(username=name, password=password), pool_size=2
        )
        try:
            yield sessionmaker(bind=engine, expire_on_commit=False)
        finally:
            engine.dispose()
    finally:
        with ws.db.owner_engine.begin() as connection:
            raw = connection.connection.driver_connection
            connection.exec_driver_sql(
                sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)).as_string(raw)
            )
        with ws.db.owner_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql(
                sql.SQL("DROP ROLE IF EXISTS {}")
                .format(sql.Identifier(name))
                .as_string(c.connection.driver_connection)
            )


def test_the_table_owning_connection_provisions_an_operator_and_an_owner_that_can_sign_in(
    ws, provision
):
    provision(
        "create-user",
        "--slug",
        "fam-operator",
        "--display-name",
        "Synthetic operator",
        "--scope",
        "technical_admin",
    )
    provision(
        "create-user",
        "--slug",
        "fam-owner",
        "--display-name",
        "Synthetic owner",
        "--scope",
        "household_shared",
    )
    operator, owner = user_row(ws, "fam-operator"), user_row(ws, "fam-owner")
    assert operator.is_active and owner.is_active
    # The accounts work through the real restricted login path.
    assert login(ws, "fam-operator", SYNTHETIC_PASSWORD).status_code == 200
    assert login(ws, "fam-owner", SYNTHETIC_PASSWORD).status_code == 200
    assert login(ws, "fam-owner", "synthetic-wrong-password-0123456789").status_code != 200
    created = [e for e in events(ws, operator.id) if e.event_type == "admin.user_created"]
    assert len(created) == 1
    assert created[0].environment == FAMILY
    assert created[0].initiator_type == "local_admin" and created[0].scope_key == "technical_admin"
    assert created[0].after_json == {"scopes": ["technical_admin"]}
    assert SYNTHETIC_PASSWORD not in repr(
        [(e.before_json, e.after_json, e.metadata_json) for e in created]
    )


def test_a_second_account_with_the_same_slug_is_refused(ws, provision):
    provision(
        "create-user",
        "--slug",
        "fam-dup",
        "--display-name",
        "Synthetic",
        "--scope",
        "household_shared",
    )
    with pytest.raises(ValueError, match="already exists"):
        provision(
            "create-user",
            "--slug",
            "fam-dup",
            "--display-name",
            "Other",
            "--scope",
            "technical_admin",
        )
    with ws.db.owner() as db:
        assert db.scalar(text("SELECT count(*) FROM users WHERE slug='fam-dup'")) == 1


def test_recovery_and_role_changes_are_audited_and_revoke_sessions(ws, provision):
    provision(
        "create-user",
        "--slug",
        "fam-member",
        "--display-name",
        "Synthetic",
        "--scope",
        "household_shared",
    )
    member = user_row(ws, "fam-member")
    with client_for(ws.db.runtime) as client:
        assert (
            client.post(
                "/api/v1/auth/login", json={"slug": "fam-member", "password": SYNTHETIC_PASSWORD}
            ).status_code
            == 200
        )
        provision("set-password", "--slug", "fam-member", password=NEW_PASSWORD)
        with ws.db.owner() as db:
            sessions = list(db.scalars(select(AuthSession).where(AuthSession.user_id == member.id)))
            assert sessions and all(s.revoked_at is not None for s in sessions)
    assert login(ws, "fam-member", SYNTHETIC_PASSWORD).status_code != 200
    assert login(ws, "fam-member", NEW_PASSWORD).status_code == 200
    provision("grant-scope", "--slug", "fam-member", "--scope", "technical_admin")
    provision("revoke-scope", "--slug", "fam-member", "--scope", "technical_admin")
    provision("disable-user", "--slug", "fam-member")
    assert login(ws, "fam-member", NEW_PASSWORD).status_code != 200
    provision("enable-user", "--slug", "fam-member")
    assert login(ws, "fam-member", NEW_PASSWORD).status_code == 200
    recorded = events(ws, member.id)
    assert [e.event_type for e in recorded if e.event_type.startswith("admin.")] == [
        "admin.user_created",
        "admin.password_changed",
        "admin.scope_changed",
        "admin.scope_changed",
        "admin.user_status_changed",
        "admin.user_status_changed",
    ]
    assert {e.environment for e in recorded if e.event_type.startswith("admin.")} == {FAMILY}
    granted = next(e for e in recorded if e.event_type == "admin.scope_changed")
    assert sorted(granted.after_json["scopes"]) == ["household_shared", "technical_admin"]


def test_the_restricted_runtime_role_cannot_provision(ws, provision):
    with pytest.raises(ValueError, match="table-owning"):
        provision(
            "create-user",
            "--slug",
            "fam-runtime",
            "--display-name",
            "Synthetic",
            "--scope",
            "household_shared",
            maker=ws.db.runtime,
        )
    assert user_row(ws, "fam-runtime") is None


def test_a_privileged_connection_that_does_not_own_the_users_table_is_refused(ws, provision):
    with disposable_login_role(ws) as probe:
        with pytest.raises(ValueError, match="table-owning"):
            provision(
                "create-user",
                "--slug",
                "fam-probe",
                "--display-name",
                "Synthetic",
                "--scope",
                "technical_admin",
                maker=probe,
            )
        with pytest.raises(ValueError, match="table-owning"):
            provision("grant-scope", "--slug", ws.slug, "--scope", "household_shared", maker=probe)
    assert user_row(ws, "fam-probe") is None


def test_a_database_name_that_is_not_the_connected_dedicated_database_is_refused(ws, provision):
    with pytest.raises(SystemExit):
        provision(
            "create-user",
            "--slug",
            "fam-name",
            "--display-name",
            "Synthetic",
            "--scope",
            "household_shared",
            database="butler_test_other",
        )
    with pytest.raises(SystemExit):
        provision(
            "create-user",
            "--slug",
            "fam-name",
            "--display-name",
            "Synthetic",
            "--scope",
            "household_shared",
            database=None,
        )
    assert user_row(ws, "fam-name") is None


def test_a_connection_to_another_database_than_the_named_one_is_refused(ws, provision, monkeypatch):
    # The configured and named database agree, but the connection reaches a different one.
    monkeypatch.setattr(settings, "postgres_db", "butler_test_elsewhere")
    with pytest.raises(ValueError, match="dedicated database"):
        provision(
            "create-user",
            "--slug",
            "fam-elsewhere",
            "--display-name",
            "Synthetic",
            "--scope",
            "household_shared",
            database="butler_test_elsewhere",
        )
    assert user_row(ws, "fam-elsewhere") is None


def test_the_parent_scope_is_accepted_on_the_family_installation(ws, provision):
    # Spec 121 C6: a journal member must hold parents_child, so the family command may grant it.
    provision(
        "create-user",
        "--slug",
        "fam-parent",
        "--display-name",
        "Synthetic parent",
        "--scope",
        "parents_child",
    )
    provision("grant-scope", "--slug", "fam-parent", "--scope", "household_shared")
    with ws.db.owner() as db:
        scopes = db.scalars(
            text(
                "SELECT s.key FROM user_scopes us JOIN scopes s ON s.id = us.scope_id "
                "JOIN users u ON u.id = us.user_id WHERE u.slug = 'fam-parent'"
            )
        ).all()
    assert sorted(scopes) == ["household_shared", "parents_child"]


@pytest.mark.parametrize("scope", ["finance_private", "member_a_private"])
def test_scopes_beyond_the_family_set_are_refused_and_leave_no_account(ws, provision, scope):
    with pytest.raises(SystemExit):
        provision(
            "create-user", "--slug", "fam-wide", "--display-name", "Synthetic", "--scope", scope
        )
    assert user_row(ws, "fam-wide") is None


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_stay_refused(ws, provision, environment):
    with pytest.raises(SystemExit):
        provision(
            "create-user",
            "--slug",
            "fam-prod",
            "--display-name",
            "Synthetic",
            "--scope",
            "household_shared",
            environment=environment,
        )
    assert user_row(ws, "fam-prod") is None


def test_development_and_test_still_provision_without_a_database_flag(ws, provision, monkeypatch):
    monkeypatch.setattr(settings, "env", "test")
    provision(
        "create-user",
        "--slug",
        "fam-dev",
        "--display-name",
        "Synthetic",
        "--scope",
        "finance_private",
        environment="test",
        database=None,
    )
    user = user_row(ws, "fam-dev")
    assert user is not None
    assert {e.environment for e in events(ws, user.id)} == {"test"}
