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
    return render("upgrade", "0056_background_ocr_jobs:r122_oidc_pairing")


@pytest.fixture(scope="module")
def downgrade_sql():
    return render("downgrade", "r122_oidc_pairing:0056_background_ocr_jobs")


def test_the_migration_sits_on_the_ocr_migration_with_the_provisional_label(upgrade_sql):
    assert "UPDATE alembic_version SET version_num='r122_oidc_pairing'" in upgrade_sql
    assert "WHERE alembic_version.version_num = '0056_background_ocr_jobs'" in upgrade_sql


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
        "CREATE TRIGGER butler_seal_oidc_session BEFORE INSERT ON public.oidc_sessions"
        in upgrade_sql
    )
    assert "b.last_signin_at + interval '180 days' > pg_catalog.now()" in upgrade_sql


def test_the_sql_and_the_application_agree_on_180_days():
    from app import oidc_pairing

    assert oidc_pairing.BROWSER_LIFETIME.days == 180 and oidc_pairing.BROWSER_LIFETIME.seconds == 0
    source = (BACKEND / "alembic" / "versions" / "r122_oidc_pairing.py").read_text()
    assert set(re.findall(r"interval '(\d+) days'", source)) == {"180"}
