"""Spec 095 on PostgreSQL: restricted-role writes, database clock, restart survival and audit.

Each test runs in its own fresh database (``work_status_support``).
"""

import os
import subprocess
import sys
import time

import pytest
from conftest import RUNTIME_PASSWORD
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from work_status_support import BACKEND, signed_in

from app import worker_heartbeats

pytestmark = pytest.mark.integration


def post(ws):
    return ws.client.post(
        "/api/v1/operations/worker-status",
        headers=ws.headers,
        json={"scope": "technical_admin"},
    )


def states(ws):
    response = post(ws)
    assert response.status_code == 200, response.text
    return {row["key"]: row["state"] for row in response.json()["workers"]}


def scalar(engine, statement):
    with engine.connect() as connection:
        return connection.scalar(text(statement))


def execute(engine, statement):
    with engine.begin() as connection:
        connection.execute(text(statement))


def age(ws, worker, seconds):
    execute(
        ws.db.owner_engine,
        f"INSERT INTO public.worker_heartbeats (worker, last_heartbeat_at) "
        f"VALUES ('{worker}', now() - interval '{seconds} seconds')",
    )


def test_runtime_role_records_one_row_per_worker_and_cannot_delete(ws):
    assert set(states(ws).values()) == {"never_observed"}
    for _ in range(3):
        assert worker_heartbeats.beat("routine_worker", ws.db.runtime)
    assert scalar(ws.db.owner_engine, "SELECT count(*) FROM public.worker_heartbeats") == 1
    for statement in (
        "DELETE FROM public.worker_heartbeats",
        "TRUNCATE public.worker_heartbeats",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            execute(ws.db.runtime_engine, statement)


def test_catalogue_is_closed_in_the_database(ws):
    with pytest.raises(IntegrityError, match="ck_worker_heartbeat_worker"):
        execute(
            ws.db.runtime_engine,
            "INSERT INTO public.worker_heartbeats (worker) VALUES ('work_notes_worker')",
        )


def test_fresh_stale_and_never_observed(ws):
    assert worker_heartbeats.beat("routine_worker", ws.db.runtime)
    assert worker_heartbeats.beat("notification_worker", ws.db.runtime)
    age(ws, "reminder_worker", 3600)
    assert states(ws) == {
        "routine_worker": "alive",
        "reminder_worker": "stale",
        "notification_worker": "alive",
        "filing_worker": "never_observed",
        "calendar_worker": "never_observed",
    }
    # The next beat replaces the old time.
    assert worker_heartbeats.beat("reminder_worker", ws.db.runtime)
    assert states(ws)["reminder_worker"] == "alive"


def test_a_time_ahead_of_the_clock_is_never_alive(ws):
    age(ws, "filing_worker", -3600)
    row = post(ws).json()["workers"][3]
    assert (row["key"], row["state"], row["age_seconds"]) == ("filing_worker", "stale", None)


def test_real_loop_process_beat_survives_the_process_and_a_new_connection(ws):
    env = {
        **os.environ,
        "BUTLER_ENV": "test",
        "BUTLER_POSTGRES_DB": ws.db.name,
        "BUTLER_POSTGRES_USER": "butler_runtime",
        "BUTLER_POSTGRES_PASSWORD": RUNTIME_PASSWORD,
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "app.notification_worker", "--loop"],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    count = "SELECT count(*) FROM public.worker_heartbeats WHERE worker='notification_worker'"
    try:
        deadline = time.monotonic() + 60
        while not scalar(ws.db.owner_engine, count):
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.2)
    finally:
        process.kill()
        process.wait(timeout=30)
    engine = create_engine(ws.db.runtime_engine.url)
    try:
        assert scalar(engine, count) == 1
    finally:
        engine.dispose()
    assert states(ws)["notification_worker"] == "alive"


def test_other_administrator_sees_the_same_states_and_own_audit_only(ws):
    assert worker_heartbeats.beat("calendar_worker", ws.db.runtime)
    first = post(ws).json()
    with signed_in(ws.db) as other:
        second = post(other).json()
        assert second["actor_id"] == str(other.uid) != first["actor_id"] == str(ws.uid)
        assert [r["state"] for r in second["workers"]] == [r["state"] for r in first["workers"]]
        assert first["actor_id"] not in str(second)
    rows = scalar(
        ws.db.owner_engine,
        "SELECT count(*) FROM audit_events WHERE event_type='operations.worker_status' "
        "AND metadata_json::text = '{}'",
    )
    assert rows == 2


def test_member_without_the_grant_is_denied(ws):
    with signed_in(ws.db, scopes=("household_shared",)) as member:
        response = post(member)
        assert response.status_code == 403 and "routine_worker" not in response.text


def test_audit_write_failure_withholds_the_response(ws):
    execute(ws.db.owner_engine, "REVOKE INSERT ON public.audit_events FROM butler_runtime")
    response = post(ws)
    assert response.status_code == 503 and "routine_worker" not in response.text
