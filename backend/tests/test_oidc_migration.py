"""Spec 122 (provisional number): the provisional migration renders as SQL and matches the models.

Offline only: Alembic writes the statements and no database is contacted. This is syntax and shape evidence,
not an execution; the actual disposable PostgreSQL proof is in ``integration/test_oidc_postgres.py`` (not run
where this was authored).
"""

import io
import re
from pathlib import Path

import pytest
from alembic.config import Config

from alembic import command
from app.db import Base

BACKEND = Path(__file__).resolve().parents[1]
TABLES = ("oidc_links", "oidc_enrollments", "oidc_browsers", "oidc_transactions", "oidc_sessions")


def render(direction: str, span: str) -> str:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.output_buffer = io.StringIO()
    getattr(command, direction)(config, span, sql=True)
    return config.output_buffer.getvalue()


@pytest.fixture(scope="module")
def upgrade_sql():
    return render("upgrade", "0057_care_journal:0058_oidc_pairing")


@pytest.fixture(scope="module")
def downgrade_sql():
    return render("downgrade", "0058_oidc_pairing:0057_care_journal")


def test_the_migration_sits_on_the_care_journal_migration(upgrade_sql):
    assert "UPDATE alembic_version SET version_num='0058_oidc_pairing'" in upgrade_sql
    assert "WHERE alembic_version.version_num = '0057_care_journal'" in upgrade_sql


def test_every_table_check_and_index_of_the_models_is_in_the_sql(upgrade_sql):
    for name in TABLES:
        assert f"CREATE TABLE {name}" in upgrade_sql
        table = Base.metadata.tables[name]
        for constraint in table.constraints:
            if constraint.name:
                assert constraint.name in upgrade_sql, constraint.name
        for index in table.indexes:
            assert index.name in upgrade_sql, index.name
    assert re.search(
        r"CREATE UNIQUE INDEX uq_oidc_link_subject .* WHERE revoked_at IS NULL", upgrade_sql
    )
    assert re.search(
        r"CREATE UNIQUE INDEX uq_oidc_link_user .* WHERE revoked_at IS NULL", upgrade_sql
    )


def test_the_seals_and_the_public_revocation_are_in_the_sql(upgrade_sql):
    for name in ("link", "enrollment", "browser"):
        assert f"CREATE TRIGGER butler_seal_oidc_{name} " in upgrade_sql
        assert f"CREATE TRIGGER butler_seal_oidc_{name}_truncate " in upgrade_sql
    assert "CREATE TRIGGER butler_seal_oidc_transaction BEFORE UPDATE" in upgrade_sql
    for name in TABLES:
        assert f"REVOKE ALL ON TABLE public.{name} FROM PUBLIC" in upgrade_sql
    # No grant to the runtime role is made by the migration; role configuration owns that.
    assert "butler_runtime" not in upgrade_sql
    assert "DROP TABLE" not in upgrade_sql and "DELETE FROM" not in upgrade_sql


def test_the_downgrade_refuses_identity_data_first_then_drops_in_dependency_order(downgrade_sql):
    refuse = downgrade_sql.index("Refusing to downgrade")
    positions = [
        downgrade_sql.index(f"DROP TABLE {name}")
        for name in (
            "oidc_sessions",
            "oidc_transactions",
            "oidc_browsers",
            "oidc_enrollments",
            "oidc_links",
        )
    ]
    assert positions == sorted(positions) and refuse < positions[0]
    for name in ("link", "enrollment", "browser", "transaction", "session"):
        assert f"DROP FUNCTION public.butler_seal_oidc_{name}()" in downgrade_sql
    for guarded in ("oidc_links", "oidc_enrollments", "oidc_browsers", "oidc_sessions"):
        assert f"FROM public.{guarded}" in downgrade_sql[: positions[0]]


def test_the_runtime_grants_are_configured_by_the_role_module_not_the_migration():
    source = (BACKEND / "app" / "runtime_role.py").read_text()
    block = source[source.index("Spec 122 (provisional number)") : source.index("Spec 095")]
    grants = re.findall(r'"(GRANT [^"]+)"', block)
    assert len(grants) == 6
    for grant in grants:
        assert not re.search(r"DELETE|TRUNCATE|REFERENCES|TRIGGER|ALL", grant), grant
    assert not any(re.search(r"(INSERT|UPDATE)[^(]* ON public.oidc_links", g) for g in grants)
    # The one column the role may change on a browser is the renewal time (owner decision O7).
    browser_updates = [g for g in grants if "UPDATE" in g and "oidc_browsers" in g]
    assert browser_updates == ["GRANT UPDATE (last_signin_at) ON public.oidc_browsers TO {}"]
    assert "oidc_enrollments" in block and "oidc_transactions" in block


def test_the_expiry_column_constraint_and_triggers_are_in_the_sql(upgrade_sql):
    assert "last_signin_at TIMESTAMP WITH TIME ZONE" in upgrade_sql
    assert "AND last_signin_at >= approved_at" in upgrade_sql
    assert "label IS NULL AND last_signin_at IS NULL" in upgrade_sql
    assert "OLD.last_signin_at + interval '180 days' <= pg_catalog.now()" in upgrade_sql
    assert "NEW.last_signin_at > pg_catalog.now() + interval '5 minutes'" in upgrade_sql
    assert (
        "CREATE TRIGGER butler_seal_oidc_session BEFORE INSERT OR UPDATE ON public.oidc_sessions"
        in upgrade_sql
    )
    assert "b.last_signin_at + interval '180 days' > pg_catalog.now()" in upgrade_sql


def test_a_pairing_is_confirmed_only_with_a_time_and_its_own_active_link(upgrade_sql):
    """Gap (a): the runtime role writes ``state`` but not ``confirmed_at``, and cannot insert a link."""
    assert "IF NEW.state = 'confirmed' THEN" in upgrade_sql
    assert "NEW.confirmed_at IS NULL OR NOT EXISTS" in upgrade_sql
    assert (
        "l.user_id = NEW.user_id AND l.issuer = NEW.pending_issuer" in upgrade_sql
        and "AND l.subject = NEW.pending_subject AND l.revoked_at IS NULL" in upgrade_sql
    )
    assert "An OIDC pairing is confirmed only together with its link" in upgrade_sql
    assert "Only a confirmed OIDC pairing has a confirmation time" in upgrade_sql
    assert "IF NEW.state <> 'open' OR NEW.confirmed_at IS NOT NULL THEN" in upgrade_sql
    source = (BACKEND / "app" / "runtime_role.py").read_text()
    block = source[source.index("Spec 122 (provisional number)") : source.index("Spec 095")]
    assert "confirmed_at" not in block


def test_a_session_label_needs_a_live_link_one_account_and_locks_what_it_checked(upgrade_sql):
    """Gap (b): ownership and revocation are checked by the database, under share locks, and labels are fixed."""
    function = upgrade_sql[upgrade_sql.index("FUNCTION public.butler_seal_oidc_session()") :]
    function = function[: function.index("CREATE TRIGGER butler_seal_oidc_session")]
    assert "SECURITY DEFINER SET search_path=pg_catalog" in function
    assert function.count("FOR SHARE") == 2
    assert "WHERE l.id = NEW.link_id AND l.revoked_at IS NULL" in function
    assert "browser_user IS DISTINCT FROM link_user" in function
    assert "session_user_id IS DISTINCT FROM link_user" in function
    assert "A session needs a link that has not been revoked" in function
    assert "A session, its link and its browser must belong to one account" in function
    assert "A revoked session cannot be labelled" in function
    assert "An OIDC session label is immutable" in function
    # Every table the definer function reads is schema-qualified.
    for table in ("oidc_browsers", "oidc_links", "auth_sessions"):
        assert f"public.{table}" in function
    assert not re.search(r"\b(?<!DISTINCT )(FROM|JOIN)\s+(?!public\.)\w+", function)


def test_the_sql_and_the_application_agree_on_180_days():
    from app import oidc_pairing

    assert oidc_pairing.BROWSER_LIFETIME.days == 180 and oidc_pairing.BROWSER_LIFETIME.seconds == 0
    source = (BACKEND / "alembic" / "versions" / "0058_oidc_pairing.py").read_text()
    assert set(re.findall(r"interval '(\d+) days'", source)) == {"180"}
