"""Spec 096 on PostgreSQL: restricted-role writes, database constraints, clock and audit.

Each test runs in its own fresh database (``work_status_support``).
"""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from work_status_support import signed_in

from app import capacity_observations

pytestmark = pytest.mark.integration

COUNT = "SELECT count(*) FROM public.capacity_observations"


def post(ws):
    return ws.client.post(
        "/api/v1/operations/capacity-status",
        headers=ws.headers,
        json={"scope": "technical_admin"},
    )


def states(ws):
    response = post(ws)
    assert response.status_code == 200, response.text
    return {row["key"]: row["state"] for row in response.json()["categories"]}


def scalar(engine, statement):
    with engine.connect() as connection:
        return connection.scalar(text(statement))


def execute(engine, statement):
    with engine.begin() as connection:
        connection.execute(text(statement))


def test_runtime_role_keeps_one_row_per_category_and_cannot_delete(ws):
    assert set(states(ws).values()) == {"not_observed"}
    for value in (3, 2):
        for category in capacity_observations.CATEGORIES:
            assert capacity_observations.record(category, value, ws.db.runtime)
    assert scalar(ws.db.owner_engine, COUNT) == 2
    for statement in (
        "DELETE FROM public.capacity_observations",
        "TRUNCATE public.capacity_observations",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            execute(ws.db.runtime_engine, statement)
    # A new connection still sees the committed rows.
    engine = create_engine(ws.db.runtime_engine.url)
    try:
        assert scalar(engine, COUNT) == 2
    finally:
        engine.dispose()
    assert set(states(ws).values()) == {"observed"}


@pytest.mark.parametrize(
    "values,constraint",
    [
        ("('nas_headroom', 1)", "ck_capacity_observation_category"),
        ("('disk_headroom', -1)", "ck_capacity_observation_value"),
        ("('disk_headroom', 9007199254740992)", "ck_capacity_observation_value"),
    ],
)
def test_database_refuses_values_outside_the_contract(ws, values, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        execute(
            ws.db.runtime_engine,
            f"INSERT INTO public.capacity_observations (category, value_bytes) VALUES {values}",
        )


def test_runtime_role_cannot_choose_the_recorded_time(ws):
    """The database sets the time on every insert and update, whatever the statement says."""
    insert = (
        "INSERT INTO public.capacity_observations (category, recorded_at, value_bytes) "
        "VALUES ('disk_headroom', now() + interval '100 years', 1) "
        "ON CONFLICT (category) DO UPDATE SET recorded_at = EXCLUDED.recorded_at"
    )
    execute(ws.db.runtime_engine, insert)
    future = "SELECT recorded_at > now() + interval '1 day' FROM public.capacity_observations"
    assert scalar(ws.db.owner_engine, future) is False
    execute(
        ws.db.runtime_engine,
        "UPDATE public.capacity_observations SET recorded_at = '2000-01-01', value_bytes = 5",
    )
    backdated = "SELECT recorded_at < now() - interval '1 day' FROM public.capacity_observations"
    assert scalar(ws.db.owner_engine, backdated) is False
    assert scalar(ws.db.owner_engine, "SELECT value_bytes FROM public.capacity_observations") == 5
    assert states(ws)["disk_headroom"] == "observed"


def test_old_sample_is_stale_until_recorded_again(ws):
    # Only the table owner can age a row, by switching the clock trigger off for the fixture.
    clock = "ALTER TABLE public.capacity_observations {} TRIGGER butler_capacity_observations_clock"
    execute(ws.db.owner_engine, clock.format("DISABLE"))
    execute(
        ws.db.owner_engine,
        "INSERT INTO public.capacity_observations (category, recorded_at, value_bytes) "
        "VALUES ('disk_headroom', now() - interval '2 days', 1)",
    )
    execute(ws.db.owner_engine, clock.format("ENABLE"))
    assert states(ws) == {"database_storage": "not_observed", "disk_headroom": "stale"}
    assert capacity_observations.record("disk_headroom", 2, ws.db.runtime)
    assert states(ws)["disk_headroom"] == "observed"


def test_other_administrator_sees_the_same_rows_and_own_audit_only(ws):
    assert capacity_observations.record("database_storage", 11, ws.db.runtime)
    first = post(ws).json()
    with signed_in(ws.db) as other:
        second = post(other).json()
        assert second["actor_id"] == str(other.uid) != first["actor_id"] == str(ws.uid)
        assert [r["value_bytes"] for r in second["categories"]] == [11, None]
        assert first["actor_id"] not in str(second)
    rows = scalar(
        ws.db.owner_engine,
        "SELECT count(*) FROM audit_events WHERE event_type='operations.capacity_status' "
        "AND metadata_json::text = '{}'",
    )
    assert rows == 2


def test_member_without_the_grant_is_denied(ws):
    with signed_in(ws.db, scopes=("household_shared",)) as member:
        response = post(member)
        assert response.status_code == 403 and "disk_headroom" not in response.text


def test_audit_write_failure_withholds_the_response(ws):
    execute(ws.db.owner_engine, "REVOKE INSERT ON public.audit_events FROM butler_runtime")
    response = post(ws)
    assert response.status_code == 503 and "disk_headroom" not in response.text
