"""Spec 084: recovery observation categories, authority and audit on synthetic SQLite rows."""

from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_installation import admin_headers

from alembic import command
from app import identity, operations
from app.manage import set_scope
from app.models import AuditEvent, RecoveryObservation, User

URL = "/api/v1/operations/recovery-status"
NONE = {"state": "none_observed", "outcome": None, "age": None}
H = timedelta(hours=1)
US = timedelta(microseconds=1)


def post(client, headers, **body):
    return client.post(URL, headers=headers, json={"scope": "technical_admin", **body})


def record(store, kind, outcome="succeeded", at=None):
    with store.begin() as db:
        db.add(
            RecoveryObservation(kind=kind, outcome=outcome, recorded_at=at or identity.now_utc())
        )


def observe(store, checked):
    with store() as db:
        return operations.observe_recovery(db, checked)


def test_empty_table_is_none_observed_with_exact_keys_and_one_audit(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    response = post(auth_client, h)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "schema_version",
        "scope",
        "actor_id",
        "checked_at",
        "valid_until",
        "backup_age",
        "last_restore",
        "not_observed",
    }
    assert body["backup_age"] == "none_observed" and body["last_restore"] == NONE
    assert body["not_observed"] == list(operations.RECOVERY_NOT_OBSERVED)
    with auth_store() as db:
        events = db.query(AuditEvent).filter(AuditEvent.event_type == "operations.recovery_status")
        assert [(e.result_status, e.metadata_json) for e in events] == [("success", {})]


@pytest.mark.parametrize(
    "age,expected",
    [(H, "fresh"), (48 * H, "fresh"), (48 * H + US, "stale"), (400 * 24 * H, "stale")],
)
def test_backup_age_boundary(auth_store, age, expected):
    checked = identity.now_utc()
    record(auth_store, "backup_recorded", at=checked - age)
    assert observe(auth_store, checked) == (expected, NONE)


@pytest.mark.parametrize("outcome", ["failed", "quarantined"])
def test_unsuccessful_backup_never_counts(auth_store, outcome):
    checked = identity.now_utc()
    record(auth_store, "backup_recorded", outcome, checked - H)
    assert observe(auth_store, checked)[0] == "none_observed"
    record(auth_store, "backup_recorded", at=checked - 72 * H)
    assert observe(auth_store, checked)[0] == "stale"


@pytest.mark.parametrize("outcome", ["succeeded", "failed", "quarantined"])
@pytest.mark.parametrize(
    "age,bucket",
    [
        (48 * H, "within_48h"),
        (48 * H + US, "within_30d"),
        (720 * H, "within_30d"),
        (720 * H + US, "older"),
    ],
)
def test_last_restore_outcome_and_age_bucket(auth_store, outcome, age, bucket):
    checked = identity.now_utc()
    record(auth_store, "restore_recorded", outcome, checked - age)
    assert observe(auth_store, checked) == (
        "none_observed",
        {"state": "recorded", "outcome": outcome, "age": bucket},
    )


def test_latest_restore_wins_and_future_rows_are_ignored(auth_store):
    checked = identity.now_utc()
    record(auth_store, "restore_recorded", "succeeded", checked - 100 * H)
    record(auth_store, "restore_recorded", "failed", checked - H)
    record(auth_store, "restore_recorded", "quarantined", checked + H)
    record(auth_store, "backup_recorded", at=checked + H)
    assert observe(auth_store, checked) == (
        "none_observed",
        {"state": "recorded", "outcome": "failed", "age": "within_48h"},
    )


def test_rows_up_to_five_seconds_ahead_count_and_later_ones_do_not(auth_store):
    checked = identity.now_utc()
    record(auth_store, "backup_recorded", at=checked + timedelta(seconds=5) + US)
    record(auth_store, "restore_recorded", at=checked + timedelta(seconds=5) + US)
    assert observe(auth_store, checked) == ("none_observed", NONE)
    record(auth_store, "backup_recorded", at=checked + timedelta(seconds=5))
    record(auth_store, "restore_recorded", "failed", checked + timedelta(seconds=5))
    assert observe(auth_store, checked) == (
        "fresh",
        {"state": "recorded", "outcome": "failed", "age": "within_48h"},
    )


def test_response_discloses_no_row_identity_or_time(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    at = identity.now_utc() - 3 * H
    record(auth_store, "backup_recorded", at=at)
    record(auth_store, "restore_recorded", "quarantined", at)
    response = post(auth_client, h)
    body = response.json()
    assert body["backup_age"] == "fresh"
    assert body["last_restore"] == {
        "state": "recorded",
        "outcome": "quarantined",
        "age": "within_48h",
    }
    with auth_store() as db:
        ids = [str(i) for i in db.scalars(select(RecoveryObservation.id))]
    assert not any(i in response.text for i in ids)
    assert at.strftime("%Y-%m-%dT%H:%M") not in response.text
    for word in ("path", "payload", "key_material", "password", "token"):
        assert word not in response.text


@pytest.mark.parametrize(
    "body", [{"extra": True}, {"window": "24h"}, {"scope": "finance_private"}, {"scope": None}]
)
def test_strict_request(auth_client, auth_store, body):
    h = admin_headers(auth_client, auth_store)
    response = post(auth_client, h, **body)
    assert response.status_code == 422
    assert "backup_age" not in response.text and "finance_private" not in response.text


def test_session_csrf_origin_and_current_grant_are_required(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    for headers in (
        {},
        {"X-CSRF-Token": "synthetic-wrong-token"},
        {**h, "Origin": "https://invalid.example"},
    ):
        response = post(auth_client, headers)
        assert response.status_code == 403 and "backup_age" not in response.text
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "technical_admin", False)
    response = post(auth_client, h)
    assert response.status_code == 403 and "backup_age" not in response.text
    auth_client.cookies.clear()
    response = post(auth_client, h)
    assert response.status_code == 401 and "backup_age" not in response.text


def test_member_without_the_grant_is_denied(auth_client):
    response = post(auth_client, signin(auth_client))
    assert response.status_code == 403 and "backup_age" not in response.text


def test_audit_failure_withholds_the_response(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    record(auth_store, "backup_recorded")
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == "operations.recovery_status":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = post(auth_client, h)
    assert response.status_code >= 500
    assert "backup_age" not in response.text and "fresh" not in response.text


def test_migration_0041_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        config = Config(str(backend / "alembic.ini"), output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0040_filing_folder_authority", "0041_recovery_observations"
    up = render("upgrade", f"{older}:{newer}")
    assert (
        "CREATE TABLE public.recovery_observations" in up and "'operations.recovery_status'" in up
    )
    down = render("downgrade", f"{newer}:{older}")
    assert "DROP TABLE public.recovery_observations" in down
    assert "'operations.work_status'" in down and "'operations.recovery_status'" not in down
