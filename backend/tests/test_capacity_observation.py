"""Spec 096: capacity recording, states, authority and audit on synthetic SQLite rows."""

from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from test_approvals import signin
from test_installation import admin_headers

from alembic import command
from app import capacity_observations, identity, operations
from app.manage import set_scope
from app.models import AuditEvent, CapacityObservation, User

URL = "/api/v1/operations/capacity-status"
S = timedelta(seconds=1)
US = timedelta(microseconds=1)
BOUND = 86400 * S


def post(client, headers, **body):
    return client.post(URL, headers=headers, json={"scope": "technical_admin", **body})


def put(store, category, at, value=1):
    with store.begin() as db:
        db.merge(CapacityObservation(category=category, recorded_at=at, value_bytes=value))


def observe(store, checked):
    with store() as db:
        return {row["key"]: row for row in operations.observe_capacity(db, checked)}


def stored(store):
    with store() as db:
        table = CapacityObservation
        return dict(db.execute(select(table.category, table.value_bytes)).all())


def test_empty_table_is_not_observed_with_exact_keys_and_one_audit(auth_client, auth_store):
    response = post(auth_client, admin_headers(auth_client, auth_store))
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "schema_version",
        "scope",
        "actor_id",
        "checked_at",
        "valid_until",
        "fresh_within_seconds",
        "clock_skew_seconds",
        "categories",
    }
    assert (body["fresh_within_seconds"], body["clock_skew_seconds"]) == (86400, 5)
    assert body["categories"] == [
        {
            "key": key,
            "state": "not_observed",
            "recorded_at": None,
            "value_bytes": None,
            "age_seconds": None,
        }
        for key in ("database_storage", "disk_headroom")
    ]
    with auth_store() as db:
        events = db.query(AuditEvent).filter(AuditEvent.event_type == "operations.capacity_status")
        assert [(e.result_status, e.metadata_json) for e in events] == [("success", {})]


def test_synthetic_samples_are_reported_with_value_and_age(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    now = identity.now_utc()
    put(auth_store, "database_storage", now - 60 * S, 0)
    put(auth_store, "disk_headroom", now - 2 * BOUND, capacity_observations.MAX_BYTES)
    first, second = post(auth_client, h).json()["categories"]
    assert (first["state"], first["value_bytes"]) == ("observed", 0)
    assert 60 <= first["age_seconds"] < 120
    assert (second["state"], second["value_bytes"]) == ("stale", capacity_observations.MAX_BYTES)


@pytest.mark.parametrize(
    "ago,state,age",
    [
        (BOUND - US, "observed", 86399),
        (BOUND, "observed", 86400),
        (BOUND + US, "stale", 86400),
        (-5 * S, "observed", 0),
        (-5 * S - US, "stale", None),
    ],
)
def test_threshold_and_clock_skew_boundaries(auth_store, ago, state, age):
    checked = identity.now_utc()
    put(auth_store, "disk_headroom", checked - ago)
    row = observe(auth_store, checked)["disk_headroom"]
    assert (row["state"], row["age_seconds"]) == (state, age)


def test_repeated_records_never_exceed_the_catalogue(auth_store):
    put(auth_store, "disk_headroom", identity.now_utc() - 2 * BOUND, 9)
    for value in (3, 2, 1):
        for category in capacity_observations.CATEGORIES:
            assert capacity_observations.record(category, value, auth_store)
    with auth_store() as db:
        assert db.scalar(select(func.count()).select_from(CapacityObservation)) == 2
    assert stored(auth_store) == {"database_storage": 1, "disk_headroom": 1}
    rows = observe(auth_store, identity.now_utc())
    assert {row["state"] for row in rows.values()} == {"observed"}


@pytest.mark.parametrize(
    "category,value",
    [
        ("nas_headroom", 1),
        ("disk_headroom", -1),
        ("disk_headroom", capacity_observations.MAX_BYTES + 1),
        ("disk_headroom", 1.5),
        ("disk_headroom", True),
        ("disk_headroom", None),
    ],
)
def test_record_refuses_unknown_category_or_value(auth_store, category, value):
    with pytest.raises(ValueError):
        capacity_observations.record(category, value, auth_store)
    assert stored(auth_store) == {}


@pytest.mark.parametrize("category,value", [("nas_headroom", 1), ("disk_headroom", -1)])
def test_model_constraints_refuse_unknown_category_or_negative_value(auth_store, category, value):
    with pytest.raises(IntegrityError):
        put(auth_store, category, identity.now_utc(), value)


def failing_probe():
    raise OSError("synthetic /private/path detail")


@pytest.mark.parametrize("probe", [failing_probe, lambda: -1, lambda: "12"])
def test_bad_probe_keeps_the_previous_sample_and_prints_no_detail(auth_store, capsys, probe):
    assert capacity_observations.record("disk_headroom", 7, auth_store)
    result = capacity_observations.sample(
        {"disk_headroom": probe, "database_storage": lambda: 5}, auth_store
    )
    assert result == {"disk_headroom": False, "database_storage": True}
    assert stored(auth_store) == {"disk_headroom": 7, "database_storage": 5}
    assert capsys.readouterr().out == "Capacity sample not recorded\n"


def test_unknown_probe_category_runs_nothing(auth_store):
    calls = []
    with pytest.raises(ValueError):
        capacity_observations.sample(
            {"disk_headroom": lambda: calls.append(1), "nas_headroom": lambda: 1}, auth_store
        )
    assert not calls


class Broken:
    def begin(self):
        raise SQLAlchemyError("synthetic private connection detail")


def test_write_failure_is_reported_without_detail(capsys):
    assert capacity_observations.record("disk_headroom", 1, Broken()) is False
    assert capsys.readouterr().out == "Capacity sample not recorded\n"


@pytest.mark.parametrize(
    "body", [{"extra": True}, {"window": "24h"}, {"scope": "finance_private"}, {"scope": None}]
)
def test_strict_request(auth_client, auth_store, body):
    response = post(auth_client, admin_headers(auth_client, auth_store), **body)
    assert response.status_code == 422
    assert "categories" not in response.text and "finance_private" not in response.text


def test_session_csrf_origin_and_current_grant_are_required(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    for headers in (
        {},
        {"X-CSRF-Token": "synthetic-wrong-token"},
        {**h, "Origin": "https://invalid.example"},
    ):
        response = post(auth_client, headers)
        assert response.status_code == 403 and "disk_headroom" not in response.text
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "technical_admin", False)
    response = post(auth_client, h)
    assert response.status_code == 403 and "disk_headroom" not in response.text
    auth_client.cookies.clear()
    response = post(auth_client, h)
    assert response.status_code == 401 and "disk_headroom" not in response.text


def test_member_without_the_grant_is_denied(auth_client):
    response = post(auth_client, signin(auth_client))
    assert response.status_code == 403 and "disk_headroom" not in response.text


def test_stale_receipt_is_denied(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real_observe, real_now = operations.observe_capacity, identity.now_utc

    def slow(db, checked):
        monkeypatch.setattr(identity, "now_utc", lambda: real_now() + 61 * S)
        return real_observe(db, checked)

    monkeypatch.setattr(operations, "observe_capacity", slow)
    response = post(auth_client, h)
    assert response.status_code == 401 and "disk_headroom" not in response.text


def test_audit_failure_withholds_the_response(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == "operations.capacity_status":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = post(auth_client, h)
    assert response.status_code >= 500 and "disk_headroom" not in response.text


def test_migration_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        config = Config(str(backend / "alembic.ini"), output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0044_worker_heartbeats", "0045_capacity_observations"
    up = render("upgrade", f"{older}:{newer}")
    assert "CREATE TABLE public.capacity_observations" in up
    assert "'operations.capacity_status'" in up
    assert "'operations.worker_status'" in up and "'operations.recovery_status'" in up
    assert "butler_capacity_observations_clock" in up
    assert all(f"'{name}'" in up for name in capacity_observations.CATEGORIES)
    down = render("downgrade", f"{newer}:{older}")
    assert "DROP TABLE public.capacity_observations" in down
    assert "'operations.recovery_status'" in down and "'operations.capacity_status'" not in down
    # Restoring the older mapping must keep the heartbeat view classified as a read.
    assert "'operations.worker_status'" in down
    assert "DROP FUNCTION public.butler_capacity_observations_clock()" in down


def test_no_application_code_calls_the_recorder():
    """The spec says nothing in the application calls record or sample; keep that true."""
    app = Path(__file__).resolve().parents[1] / "app"
    callers = [
        path.name
        for path in app.glob("*.py")
        if path.name != "capacity_observations.py"
        and any(
            f"capacity_observations.{name}" in path.read_text() for name in ("record", "sample")
        )
    ]
    assert callers == []
