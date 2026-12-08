"""Spec 095: worker heartbeat recording, states, authority and audit on synthetic SQLite rows."""

from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_installation import admin_headers

from alembic import command
from app import (
    calendar_worker,
    filing_worker,
    identity,
    notification_worker,
    operations,
    reminder_worker,
    routine_worker,
    worker_heartbeats,
)
from app.config import settings
from app.manage import set_scope
from app.models import AuditEvent, User, WorkerHeartbeat

URL = "/api/v1/operations/worker-status"
S = timedelta(seconds=1)
US = timedelta(microseconds=1)
BOUND = 360 * S


def post(client, headers, **body):
    return client.post(URL, headers=headers, json={"scope": "technical_admin", **body})


def record(store, worker, at):
    with store.begin() as db:
        db.merge(WorkerHeartbeat(worker=worker, last_heartbeat_at=at))


def observe(store, checked):
    with store() as db:
        return {row["key"]: row for row in operations.observe_workers(db, checked)}


def count(store):
    with store() as db:
        return db.scalar(select(func.count()).select_from(WorkerHeartbeat))


def test_journey_two_alive_one_stale_two_never_with_one_audit(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    now = identity.now_utc()
    record(auth_store, "routine_worker", now - 10 * S)
    record(auth_store, "notification_worker", now - 20 * S)
    record(auth_store, "reminder_worker", now - 3600 * S)
    response = post(auth_client, h)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "schema_version",
        "scope",
        "actor_id",
        "checked_at",
        "valid_until",
        "alive_within_seconds",
        "clock_skew_seconds",
        "workers",
        "not_observed",
    }
    assert (body["alive_within_seconds"], body["clock_skew_seconds"]) == (360, 5)
    assert [(row["key"], row["state"]) for row in body["workers"]] == [
        ("routine_worker", "alive"),
        ("reminder_worker", "stale"),
        ("notification_worker", "alive"),
        ("filing_worker", "never_observed"),
        ("calendar_worker", "never_observed"),
    ]
    assert body["workers"][3] == {
        "key": "filing_worker",
        "state": "never_observed",
        "last_heartbeat_at": None,
        "age_seconds": None,
    }
    assert body["not_observed"] == list(worker_heartbeats.NOT_OBSERVED)
    with auth_store() as db:
        events = db.query(AuditEvent).filter(AuditEvent.event_type == "operations.worker_status")
        assert [(e.result_status, e.metadata_json) for e in events] == [("success", {})]


@pytest.mark.parametrize(
    "ago,state,age",
    [
        (BOUND - US, "alive", 359),
        (BOUND, "alive", 360),
        (BOUND + US, "stale", 360),
        (-5 * S, "alive", 0),
        (-5 * S - US, "stale", None),
    ],
)
def test_threshold_and_clock_skew_boundaries(auth_store, ago, state, age):
    checked = identity.now_utc()
    record(auth_store, "routine_worker", checked - ago)
    row = observe(auth_store, checked)["routine_worker"]
    assert (row["state"], row["age_seconds"]) == (state, age)
    assert row["last_heartbeat_at"] is not None


def test_beat_keeps_one_row_per_worker_and_survives_a_new_session(auth_store):
    record(auth_store, "routine_worker", identity.now_utc() - 3600 * S)
    for _ in range(3):
        assert worker_heartbeats.beat("routine_worker", auth_store)
        assert worker_heartbeats.beat("filing_worker", auth_store)
    assert count(auth_store) == 2
    rows = observe(auth_store, identity.now_utc())
    assert rows["routine_worker"]["state"] == rows["filing_worker"]["state"] == "alive"


def test_unregistered_name_is_refused_and_catalogues_are_disjoint(auth_store):
    with pytest.raises(ValueError):
        worker_heartbeats.beat("work_notes_worker", auth_store)
    assert count(auth_store) == 0
    assert not set(worker_heartbeats.OBSERVED) & set(worker_heartbeats.NOT_OBSERVED)
    assert "worker_heartbeat" not in operations.RECOVERY_NOT_OBSERVED


class Broken:
    def begin(self):
        raise SQLAlchemyError("synthetic private connection detail")


def test_write_failure_is_reported_without_detail(capsys):
    assert worker_heartbeats.beat("routine_worker", Broken()) is False
    assert capsys.readouterr().out == "Worker heartbeat not recorded\n"


class Stop(Exception):
    pass


WORKERS = [
    (routine_worker, "routine_worker", "run_once"),
    (reminder_worker, "reminder_worker", "run_once"),
    (notification_worker, "notification_worker", "run_once"),
    (filing_worker, "filing_worker", "run_once"),
    (calendar_worker, "calendar_worker", "calendar_sync"),
]


def run_main(monkeypatch, module, target, mode):
    """Run the real ``main`` with the pass and the pause replaced; returns the pass count."""
    passes = []

    def one_pass(*args, **kwargs):
        passes.append(1)
        return {}

    def stop(_seconds):
        raise Stop

    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "postgres_user", "butler_runtime")
    monkeypatch.setattr(settings, "calendar_synthetic_directory", "/synthetic")
    if target == "calendar_sync":
        monkeypatch.setattr(module.calendar_sync, "run_pass", one_pass)
    else:
        monkeypatch.setattr(module, target, one_pass)
    monkeypatch.setattr("time.sleep", stop)
    monkeypatch.setattr("sys.argv", ["worker", mode])
    if mode == "--loop":
        with pytest.raises(Stop):
            module.main()
    else:
        module.main()
    return len(passes)


@pytest.mark.parametrize("module,name,target", WORKERS)
def test_each_resident_loop_beats_and_one_shot_does_not(
    auth_store, monkeypatch, module, name, target
):
    monkeypatch.setattr(worker_heartbeats, "SessionLocal", auth_store)
    assert run_main(monkeypatch, module, target, "--once") == 1
    assert count(auth_store) == 0
    assert run_main(monkeypatch, module, target, "--loop") == 1
    with auth_store() as db:
        assert list(db.scalars(select(WorkerHeartbeat.worker))) == [name]


@pytest.mark.parametrize("module,name,target", WORKERS)
def test_a_failed_beat_does_not_stop_the_pass(monkeypatch, module, name, target):
    monkeypatch.setattr(worker_heartbeats, "SessionLocal", Broken())
    assert run_main(monkeypatch, module, target, "--loop") == 1


@pytest.mark.parametrize(
    "body", [{"extra": True}, {"window": "24h"}, {"scope": "finance_private"}, {"scope": None}]
)
def test_strict_request(auth_client, auth_store, body):
    h = admin_headers(auth_client, auth_store)
    response = post(auth_client, h, **body)
    assert response.status_code == 422
    assert "workers" not in response.text and "finance_private" not in response.text


def test_session_csrf_origin_and_current_grant_are_required(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    for headers in (
        {},
        {"X-CSRF-Token": "synthetic-wrong-token"},
        {**h, "Origin": "https://invalid.example"},
    ):
        response = post(auth_client, headers)
        assert response.status_code == 403 and "routine_worker" not in response.text
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "technical_admin", False)
    response = post(auth_client, h)
    assert response.status_code == 403 and "routine_worker" not in response.text
    auth_client.cookies.clear()
    response = post(auth_client, h)
    assert response.status_code == 401 and "routine_worker" not in response.text


def test_member_without_the_grant_is_denied(auth_client):
    response = post(auth_client, signin(auth_client))
    assert response.status_code == 403 and "routine_worker" not in response.text


def test_stale_receipt_is_denied(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real_observe, real_now = operations.observe_workers, identity.now_utc

    def slow(db, checked):
        monkeypatch.setattr(identity, "now_utc", lambda: real_now() + 61 * S)
        return real_observe(db, checked)

    monkeypatch.setattr(operations, "observe_workers", slow)
    response = post(auth_client, h)
    assert response.status_code == 401 and "routine_worker" not in response.text


def test_audit_failure_withholds_the_response(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == "operations.worker_status":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = post(auth_client, h)
    assert response.status_code >= 500 and "routine_worker" not in response.text


def test_migration_0042_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        config = Config(str(backend / "alembic.ini"), output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0041_recovery_observations", "0042_worker_heartbeats"
    up = render("upgrade", f"{older}:{newer}")
    assert "CREATE TABLE public.worker_heartbeats" in up and "'operations.worker_status'" in up
    assert all(f"'{name}'" in up for name in worker_heartbeats.OBSERVED)
    down = render("downgrade", f"{newer}:{older}")
    assert "DROP TABLE public.worker_heartbeats" in down
    assert "'operations.recovery_status'" in down and "'operations.worker_status'" not in down
