"""Spec 110 on PostgreSQL: restricted-role writes, target custody, identity, clock and audit.

Each test runs in its own fresh database (``work_status_support``), never the shared migrated one:
the runtime role cannot delete what these tests write, and the owner-approved target rows a test
creates must not outlive it.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from work_status_support import signed_in

from app import asset_version_observations

pytestmark = pytest.mark.integration

TABLES = ("asset_version_targets", "asset_version_observations")
URL = "/api/v1/operations/asset-version-status"
KEYS = asset_version_observations.KEYS


def post(ws):
    return ws.client.post(URL, headers=ws.headers, json={"scope": "technical_admin"})


def rows(ws):
    response = post(ws)
    assert response.status_code == 200, response.text
    return {row["key"]: row for row in response.json()["assets"]}


def scalar(engine, statement):
    with engine.connect() as connection:
        return connection.scalar(text(statement))


def execute(engine, statement):
    with engine.begin() as connection:
        connection.execute(text(statement))


def approve_all(ws, version="2.0"):
    """Targets are administrative custody: only the table owner writes them."""
    for key in KEYS:
        execute(
            ws.db.owner_engine,
            f"INSERT INTO public.asset_version_targets (asset, target_version) "
            f"VALUES ('{key}', '{version}')",
        )


def test_runtime_role_keeps_one_row_per_asset_and_cannot_delete(ws):
    approve_all(ws)
    assert {r["state"] for r in rows(ws).values()} == {"not_observed"}
    for version in ("1.0", "1.1"):
        for key in KEYS:
            assert asset_version_observations.record(key, "reported", version, ws.db.runtime)
    for table in TABLES:
        assert scalar(ws.db.owner_engine, f"SELECT count(*) FROM public.{table}") == 4
        for statement in (f"DELETE FROM public.{table}", f"TRUNCATE public.{table}"):
            with pytest.raises(DBAPIError, match="permission denied"):
                execute(ws.db.runtime_engine, statement)
    assert {r["observed_version"] for r in rows(ws).values()} == {"1.1"}
    assert {r["state"] for r in rows(ws).values()} == {"observed"}


def test_grants_are_exactly_as_decided_and_nothing_for_public(ws):
    expected = {
        "asset_version_observations": {"SELECT": True, "INSERT": True, "UPDATE": True},
        "asset_version_targets": {"SELECT": True, "INSERT": False, "UPDATE": False},
    }
    for table, privileges in expected.items():
        for privilege, granted in {
            **privileges,
            "DELETE": False,
            "TRUNCATE": False,
            "REFERENCES": False,
            "TRIGGER": False,
        }.items():
            actual = scalar(
                ws.db.owner_engine,
                f"SELECT has_table_privilege('butler_runtime','public.{table}','{privilege}')",
            )
            assert actual is granted, (table, privilege)
        assert (
            scalar(
                ws.db.owner_engine,
                "SELECT count(*) FROM information_schema.role_table_grants "
                f"WHERE table_name='{table}' AND grantee='PUBLIC'",
            )
            == 0
        )
        # No column-level grant either: a column grant would hide behind the table-level answer.
        assert (
            scalar(
                ws.db.owner_engine,
                "SELECT count(*) FROM information_schema.column_privileges "
                f"WHERE table_name='{table}' AND grantee='butler_runtime' "
                "AND privilege_type NOT IN ('SELECT','INSERT','UPDATE')",
            )
            == 0
        )


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO public.asset_version_targets (asset, target_version) VALUES ('database_engine','9')",
        "UPDATE public.asset_version_targets SET target_version = '9'",
        "UPDATE public.asset_version_targets SET asset = 'application_backend'",
        "DELETE FROM public.asset_version_targets",
        "TRUNCATE public.asset_version_targets",
    ],
)
def test_runtime_role_cannot_write_an_approved_target(ws, statement):
    approve_all(ws)
    with pytest.raises(DBAPIError, match="permission denied"):
        execute(ws.db.runtime_engine, statement)
    assert scalar(ws.db.owner_engine, "SELECT count(*) FROM public.asset_version_targets") == 4
    assert (
        scalar(
            ws.db.owner_engine,
            "SELECT count(*) FROM public.asset_version_targets WHERE target_version='2.0'",
        )
        == 4
    )


def test_runtime_role_cannot_upsert_a_target(ws):
    approve_all(ws)
    # An upsert aimed at the targets table is a write and is refused before it can conflict.
    with pytest.raises(DBAPIError, match="permission denied"):
        execute(
            ws.db.runtime_engine,
            "INSERT INTO public.asset_version_targets (asset, target_version) "
            "VALUES ('database_engine','9') ON CONFLICT (asset) DO UPDATE "
            "SET target_version = EXCLUDED.target_version",
        )
    assert rows(ws)["database_engine"]["target_version"] == "2.0"


def test_duplicate_observations_never_change_or_remove_a_target(ws):
    approve_all(ws)
    for version in ("1.0", "3.0", "2.0"):
        assert asset_version_observations.record(
            "database_engine", "reported", version, ws.db.runtime
        )
        execute(
            ws.db.runtime_engine,
            "INSERT INTO public.asset_version_observations (asset, status, observed_version) "
            "VALUES ('database_engine','reported','7') ON CONFLICT (asset) DO UPDATE "
            "SET observed_version = EXCLUDED.observed_version",
        )
    assert scalar(ws.db.owner_engine, "SELECT count(*) FROM public.asset_version_observations") == 1
    assert scalar(ws.db.owner_engine, "SELECT count(*) FROM public.asset_version_targets") == 4
    assert rows(ws)["database_engine"]["target_version"] == "2.0"


def test_observation_needs_an_approved_target_for_the_same_asset(ws, capsys):
    execute(
        ws.db.owner_engine,
        "INSERT INTO public.asset_version_targets (asset, target_version) "
        "VALUES ('database_engine','16.4')",
    )
    assert (
        asset_version_observations.record("application_backend", "reported", "1.0", ws.db.runtime)
        is False
    )
    assert capsys.readouterr().out == "Asset version observation not recorded\n"
    with pytest.raises(IntegrityError, match="fk_asset_version_observation_target"):
        execute(
            ws.db.runtime_engine,
            "INSERT INTO public.asset_version_observations (asset, status, observed_version) "
            "VALUES ('application_backend','reported','1.0')",
        )
    assert asset_version_observations.record("database_engine", "reported", "16.3", ws.db.runtime)
    assert rows(ws)["application_backend"]["status"] is None


def test_an_observation_is_associated_with_its_own_target_only(ws):
    for key, version in zip(KEYS, ("1.0", "2.0", "3.0", "4.0")):
        execute(
            ws.db.owner_engine,
            f"INSERT INTO public.asset_version_targets (asset, target_version) "
            f"VALUES ('{key}', '{version}')",
        )
    assert asset_version_observations.record(
        "application_frontend", "reported", "2.0", ws.db.runtime
    )
    assert asset_version_observations.record("local_answer_model", "reported", "3.0", ws.db.runtime)
    assert asset_version_observations.record("database_engine", "absent", None, ws.db.runtime)
    result = rows(ws)
    assert [(k, r["target_version"], r["relation"]) for k, r in result.items()] == [
        ("application_backend", "1.0", "not_comparable"),
        ("application_frontend", "2.0", "matches_target"),
        ("database_engine", "3.0", "not_comparable"),
        ("local_answer_model", "4.0", "differs_from_target"),
    ]


def test_asset_identity_is_fixed_and_a_pointed_at_target_cannot_disappear(ws):
    # Only one target, so renaming it cannot collide with another primary key first.
    execute(
        ws.db.owner_engine,
        "INSERT INTO public.asset_version_targets (asset, target_version) "
        "VALUES ('database_engine','2.0')",
    )
    assert asset_version_observations.record("database_engine", "reported", "1.0", ws.db.runtime)
    with pytest.raises(IntegrityError, match="asset identity is fixed"):
        execute(
            ws.db.runtime_engine,
            "UPDATE public.asset_version_observations SET asset = 'local_answer_model'",
        )
    # Even the table owner cannot orphan an observation or remove its target.
    for statement in (
        "DELETE FROM public.asset_version_targets WHERE asset='database_engine'",
        (
            "UPDATE public.asset_version_targets SET asset='local_answer_model' "
            "WHERE asset='database_engine'"
        ),
    ):
        with pytest.raises(IntegrityError, match="fk_asset_version_observation_target"):
            execute(ws.db.owner_engine, statement)
    assert (
        scalar(
            ws.db.owner_engine,
            "SELECT asset FROM public.asset_version_observations",
        )
        == "database_engine"
    )


@pytest.mark.parametrize(
    "statement,constraint",
    [
        (
            "INSERT INTO public.asset_version_targets (asset, target_version) VALUES ('other','1')",
            "ck_asset_version_target_key",
        ),
        (
            (
                "INSERT INTO public.asset_version_targets (asset, target_version) "
                "VALUES ('database_engine','1 0')"
            ),
            "ck_asset_version_target_version",
        ),
        (
            (
                "INSERT INTO public.asset_version_targets (asset, target_version) "
                "VALUES ('database_engine','')"
            ),
            "ck_asset_version_target_version",
        ),
        (
            (
                "INSERT INTO public.asset_version_targets (asset, target_version) "
                "VALUES ('database_engine','1234567890123456789012345678901234')"
            ),
            "ck_asset_version_target_version",
        ),
    ],
)
def test_database_refuses_targets_outside_the_contract(ws, statement, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        execute(ws.db.owner_engine, statement)


@pytest.mark.parametrize(
    "values,constraint",
    [
        ("'other','reported','1.0'", "ck_asset_version_observation_key"),
        # PostgreSQL reports the first failing check by name, and the shape check also rejects an
        # unknown status, so either name proves the row was refused.
        ("'database_engine','healthy',NULL", "ck_asset_version_observation_(shape|status)"),
        ("'database_engine','approved','1.0'", "ck_asset_version_observation_(shape|status)"),
        ("'database_engine','reported','../etc'", "ck_asset_version_observation_version"),
        ("'database_engine','reported','1 0'", "ck_asset_version_observation_version"),
        ("'database_engine','reported',NULL", "ck_asset_version_observation_shape"),
        ("'database_engine','absent','1.0'", "ck_asset_version_observation_shape"),
        ("'database_engine','unreadable','1.0'", "ck_asset_version_observation_shape"),
    ],
)
def test_database_refuses_observations_outside_the_contract(ws, values, constraint):
    approve_all(ws)
    with pytest.raises(IntegrityError, match=constraint):
        execute(
            ws.db.runtime_engine,
            "INSERT INTO public.asset_version_observations (asset, status, observed_version) "
            f"VALUES ({values})",
        )


def test_runtime_role_cannot_choose_the_recorded_time(ws):
    """The database sets the time on every insert and update, whatever the statement says."""
    approve_all(ws)
    execute(
        ws.db.runtime_engine,
        "INSERT INTO public.asset_version_observations (asset, recorded_at, status, observed_version) "
        "VALUES ('database_engine', now() + interval '100 years', 'reported', '1.0') "
        "ON CONFLICT (asset) DO UPDATE SET recorded_at = EXCLUDED.recorded_at",
    )
    future = "SELECT recorded_at > now() + interval '1 day' FROM public.asset_version_observations"
    assert scalar(ws.db.owner_engine, future) is False
    execute(
        ws.db.runtime_engine,
        "UPDATE public.asset_version_observations SET recorded_at = '2000-01-01'",
    )
    past = "SELECT recorded_at < now() - interval '1 day' FROM public.asset_version_observations"
    assert scalar(ws.db.owner_engine, past) is False
    execute(
        ws.db.owner_engine, "UPDATE public.asset_version_targets SET approved_at = '2000-01-01'"
    )
    stamp = "SELECT count(*) FROM public.asset_version_targets WHERE approved_at < now() - interval '1 day'"
    assert scalar(ws.db.owner_engine, stamp) == 0
    assert rows(ws)["database_engine"]["state"] == "observed"


def test_old_observations_are_stale_until_recorded_again(ws):
    approve_all(ws)
    # Only the table owner can age a row, by switching the guard trigger off for the fixture.
    guard = "ALTER TABLE public.asset_version_observations {} TRIGGER butler_asset_version_observations_guard"
    execute(ws.db.owner_engine, guard.format("DISABLE"))
    execute(
        ws.db.owner_engine,
        "INSERT INTO public.asset_version_observations (asset, recorded_at, status, observed_version) "
        "VALUES ('database_engine', now() - interval '2 days', 'reported', '1.0')",
    )
    execute(ws.db.owner_engine, guard.format("ENABLE"))
    assert rows(ws)["database_engine"]["state"] == "stale"
    assert asset_version_observations.record("database_engine", "unreadable", None, ws.db.runtime)
    row = rows(ws)["database_engine"]
    assert (row["state"], row["status"], row["observed_version"]) == (
        "observed",
        "unreadable",
        None,
    )


def test_other_administrator_sees_the_same_rows_and_own_audit_only(ws):
    approve_all(ws)
    assert asset_version_observations.record("local_answer_model", "reported", "2.0", ws.db.runtime)
    first = post(ws).json()
    with signed_in(ws.db) as other:
        second = post(other).json()
        assert second["actor_id"] == str(other.uid) != first["actor_id"] == str(ws.uid)

        # Ages differ between two reads, so compare the recorded content only.
        def content(body):
            return [
                (r["key"], r["state"], r["status"], r["observed_version"], r["target_version"])
                for r in body["assets"]
            ]

        assert content(second) == content(first)
        assert first["actor_id"] not in str(second)
    audit = (
        "SELECT count(*) FROM audit_events WHERE event_type='operations.asset_version_status' "
        "AND metadata_json::text = '{}'"
    )
    assert scalar(ws.db.owner_engine, audit) == 2


def test_member_without_the_grant_is_denied(ws):
    approve_all(ws)
    with signed_in(ws.db, scopes=("household_shared",)) as member:
        response = post(member)
        assert response.status_code == 403
        assert "database_engine" not in response.text


def test_audit_write_failure_withholds_the_response(ws):
    execute(ws.db.owner_engine, "REVOKE INSERT ON public.audit_events FROM butler_runtime")
    response = post(ws)
    assert response.status_code == 503
    assert "database_engine" not in response.text
