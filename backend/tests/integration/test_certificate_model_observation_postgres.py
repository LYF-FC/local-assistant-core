"""Spec 109 on PostgreSQL: restricted-role writes, database constraints, clock and audit.

Each test runs in its own fresh database (``work_status_support``), never the shared migrated one:
the runtime role cannot delete what these tests write.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from work_status_support import signed_in

from app import certificate_observations, model_observations

pytestmark = pytest.mark.integration

TABLES = ("certificate_observations", "model_availability_observations")
CERT = "/api/v1/operations/certificate-status"
MODEL = "/api/v1/operations/model-status"
FAR = datetime.now(UTC) + timedelta(days=90)


def post(ws, url):
    return ws.client.post(url, headers=ws.headers, json={"scope": "technical_admin"})


def states(ws, url, name):
    response = post(ws, url)
    assert response.status_code == 200, response.text
    return {row["key"]: row["state"] for row in response.json()[name]}


def scalar(engine, statement):
    with engine.connect() as connection:
        return connection.scalar(text(statement))


def execute(engine, statement):
    with engine.begin() as connection:
        connection.execute(text(statement))


def write_all(ws):
    for key in certificate_observations.KEYS:
        assert certificate_observations.record(key, FAR, ws.db.runtime)
    for key in model_observations.KEYS:
        assert model_observations.record(key, "available", ws.db.runtime)


def test_runtime_role_keeps_one_row_per_key_and_cannot_delete(ws):
    assert set(states(ws, CERT, "certificates").values()) == {"not_observed"}
    assert set(states(ws, MODEL, "models").values()) == {"not_observed"}
    write_all(ws)
    write_all(ws)
    for table in TABLES:
        assert scalar(ws.db.owner_engine, f"SELECT count(*) FROM public.{table}") == 2
        for statement in (f"DELETE FROM public.{table}", f"TRUNCATE public.{table}"):
            with pytest.raises(DBAPIError, match="permission denied"):
                execute(ws.db.runtime_engine, statement)
    engine = create_engine(ws.db.runtime_engine.url)
    try:
        assert scalar(engine, f"SELECT count(*) FROM public.{TABLES[0]}") == 2
    finally:
        engine.dispose()
    assert set(states(ws, CERT, "certificates").values()) == {"observed"}
    assert set(states(ws, MODEL, "models").values()) == {"observed"}


def test_grants_are_exactly_select_insert_update_and_nothing_for_public(ws):
    for table in TABLES:
        for privilege, expected in (
            ("SELECT", True),
            ("INSERT", True),
            ("UPDATE", True),
            ("DELETE", False),
            ("TRUNCATE", False),
            ("REFERENCES", False),
            ("TRIGGER", False),
        ):
            granted = scalar(
                ws.db.owner_engine,
                f"SELECT has_table_privilege('butler_runtime','public.{table}','{privilege}')",
            )
            assert granted is expected, (table, privilege)
        public = scalar(
            ws.db.owner_engine,
            "SELECT count(*) FROM information_schema.role_table_grants "
            f"WHERE table_name='{table}' AND grantee='PUBLIC'",
        )
        assert public == 0


@pytest.mark.parametrize(
    "statement,constraint",
    [
        (
            (
                "INSERT INTO public.certificate_observations (certificate, expires_at) "
                "VALUES ('other', now() + interval '1 day')"
            ),
            "ck_certificate_observation_key",
        ),
        (
            (
                "INSERT INTO public.certificate_observations (certificate, expires_at) "
                "VALUES ('local_https', '2101-01-01')"
            ),
            "ck_certificate_observation_expiry",
        ),
        (
            (
                "INSERT INTO public.certificate_observations (certificate, expires_at) "
                "VALUES ('local_https', '1999-12-31')"
            ),
            "ck_certificate_observation_expiry",
        ),
        (
            (
                "INSERT INTO public.model_availability_observations (model, availability) "
                "VALUES ('other', 'available')"
            ),
            "ck_model_observation_key",
        ),
        (
            (
                "INSERT INTO public.model_availability_observations (model, availability) "
                "VALUES ('embedding_model', 'healthy')"
            ),
            "ck_model_observation_availability",
        ),
    ],
)
def test_database_refuses_values_outside_the_contract(ws, statement, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        execute(ws.db.runtime_engine, statement)


def test_runtime_role_cannot_choose_the_recorded_time(ws):
    """The database sets the time on every insert and update, whatever the statement says."""
    tables = (
        ("certificate_observations", "certificate", "local_https", "expires_at", "now()"),
        (
            "model_availability_observations",
            "model",
            "embedding_model",
            "availability",
            "'available'",
        ),
    )
    for table, key, name, column, value in tables:
        execute(
            ws.db.runtime_engine,
            f"INSERT INTO public.{table} ({key}, recorded_at, {column}) "
            f"VALUES ('{name}', now() + interval '100 years', {value}) "
            f"ON CONFLICT ({key}) DO UPDATE SET recorded_at = EXCLUDED.recorded_at",
        )
        future = f"SELECT recorded_at > now() + interval '1 day' FROM public.{table}"
        assert scalar(ws.db.owner_engine, future) is False
        execute(ws.db.runtime_engine, f"UPDATE public.{table} SET recorded_at = '2000-01-01'")
        backdated = f"SELECT recorded_at < now() - interval '1 day' FROM public.{table}"
        assert scalar(ws.db.owner_engine, backdated) is False
    assert states(ws, CERT, "certificates")["local_https"] == "observed"
    assert states(ws, MODEL, "models")["embedding_model"] == "observed"


def test_old_records_are_stale_until_recorded_again(ws):
    # Only the table owner can age a row, by switching the clock trigger off for the fixture.
    for table, key, name, column, value, trigger in (
        (
            "certificate_observations",
            "certificate",
            "local_https",
            "expires_at",
            "now() + interval '90 days'",
            "butler_certificate_observations_clock",
        ),
        (
            "model_availability_observations",
            "model",
            "embedding_model",
            "availability",
            "'available'",
            "butler_model_observations_clock",
        ),
    ):
        clock = f"ALTER TABLE public.{table} {{}} TRIGGER {trigger}"
        execute(ws.db.owner_engine, clock.format("DISABLE"))
        execute(
            ws.db.owner_engine,
            f"INSERT INTO public.{table} ({key}, recorded_at, {column}) "
            f"VALUES ('{name}', now() - interval '2 days', {value})",
        )
        execute(ws.db.owner_engine, clock.format("ENABLE"))
    assert states(ws, CERT, "certificates")["local_https"] == "stale"
    assert states(ws, MODEL, "models")["embedding_model"] == "stale"
    assert certificate_observations.record("local_https", FAR, ws.db.runtime)
    assert model_observations.record("embedding_model", "unavailable", ws.db.runtime)
    assert states(ws, CERT, "certificates")["local_https"] == "observed"
    assert states(ws, MODEL, "models")["embedding_model"] == "observed"


def test_other_administrator_sees_the_same_rows_and_own_audit_only(ws):
    assert certificate_observations.record("remote_access", FAR, ws.db.runtime)
    assert model_observations.record("local_answer_model", "unavailable", ws.db.runtime)
    first = post(ws, CERT).json()
    with signed_in(ws.db) as other:
        second = post(other, CERT).json()
        assert second["actor_id"] == str(other.uid) != first["actor_id"] == str(ws.uid)
        assert [r["validity"] for r in second["certificates"]] == [None, "valid"]
        assert first["actor_id"] not in str(second)
        assert post(other, MODEL).json()["models"][0]["availability"] == "unavailable"
    for event, count in (("certificate_status", 2), ("model_status", 1)):
        rows = scalar(
            ws.db.owner_engine,
            f"SELECT count(*) FROM audit_events WHERE event_type='operations.{event}' "
            "AND metadata_json::text = '{}'",
        )
        assert rows == count


@pytest.mark.parametrize("url", [CERT, MODEL])
def test_member_without_the_grant_is_denied(ws, url):
    with signed_in(ws.db, scopes=("household_shared",)) as member:
        response = post(member, url)
        assert response.status_code == 403
        assert "local_https" not in response.text and "embedding_model" not in response.text


@pytest.mark.parametrize("url", [CERT, MODEL])
def test_audit_write_failure_withholds_the_response(ws, url):
    execute(ws.db.owner_engine, "REVOKE INSERT ON public.audit_events FROM butler_runtime")
    response = post(ws, url)
    assert response.status_code == 503
    assert "local_https" not in response.text and "embedding_model" not in response.text
