"""Spec 109: certificate and model observations, states, authority and audit (synthetic SQLite)."""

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
from app import certificate_observations, identity, model_observations, operations
from app.manage import set_scope
from app.models import (
    AuditEvent,
    CertificateObservation,
    ModelAvailabilityObservation,
    User,
)

CERT_URL = "/api/v1/operations/certificate-status"
MODEL_URL = "/api/v1/operations/model-status"
S = timedelta(seconds=1)
US = timedelta(microseconds=1)
BOUND = 86400 * S
SOON = 30 * 86400 * S


def post(client, url, headers, **body):
    return client.post(url, headers=headers, json={"scope": "technical_admin", **body})


def put_cert(store, key, recorded, expires):
    with store.begin() as db:
        db.merge(CertificateObservation(certificate=key, recorded_at=recorded, expires_at=expires))


def put_model(store, key, recorded, availability="available"):
    with store.begin() as db:
        db.merge(
            ModelAvailabilityObservation(model=key, recorded_at=recorded, availability=availability)
        )


def certs(store, checked):
    with store() as db:
        return {row["key"]: row for row in operations.observe_certificates(db, checked)}


def models(store, checked):
    with store() as db:
        return {row["key"]: row for row in operations.observe_models(db, checked)}


def test_empty_tables_are_not_observed_with_exact_keys_and_one_audit_each(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    envelope = {
        "schema_version",
        "scope",
        "actor_id",
        "checked_at",
        "valid_until",
        "fresh_within_seconds",
        "clock_skew_seconds",
    }
    cert = post(auth_client, CERT_URL, h)
    assert cert.status_code == 200
    body = cert.json()
    assert set(body) == envelope | {"expiring_within_seconds", "certificates"}
    assert (body["fresh_within_seconds"], body["clock_skew_seconds"]) == (86400, 5)
    assert body["expiring_within_seconds"] == 2592000
    assert body["certificates"] == [
        {
            "key": key,
            "state": "not_observed",
            "recorded_at": None,
            "expires_at": None,
            "validity": None,
            "age_seconds": None,
        }
        for key in ("local_https", "remote_access")
    ]
    model = post(auth_client, MODEL_URL, h)
    assert model.status_code == 200
    body = model.json()
    assert set(body) == envelope | {"models"}
    assert body["models"] == [
        {
            "key": key,
            "state": "not_observed",
            "recorded_at": None,
            "availability": None,
            "age_seconds": None,
        }
        for key in ("local_answer_model", "embedding_model")
    ]
    with auth_store() as db:
        for event in ("operations.certificate_status", "operations.model_status"):
            rows = db.query(AuditEvent).filter(AuditEvent.event_type == event)
            assert [(e.result_status, e.metadata_json) for e in rows] == [("success", {})]


def test_synthetic_records_are_reported(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    now = identity.now_utc()
    put_cert(auth_store, "local_https", now - 60 * S, now + 90 * 86400 * S)
    put_cert(auth_store, "remote_access", now - 2 * BOUND, now - 1 * S)
    put_model(auth_store, "local_answer_model", now - 60 * S, "available")
    put_model(auth_store, "embedding_model", now - 2 * BOUND, "unavailable")
    first, second = post(auth_client, CERT_URL, h).json()["certificates"]
    assert (first["state"], first["validity"]) == ("observed", "valid")
    assert (second["state"], second["validity"]) == ("stale", "expired")
    first, second = post(auth_client, MODEL_URL, h).json()["models"]
    assert (first["state"], first["availability"]) == ("observed", "available")
    assert (second["state"], second["availability"]) == ("stale", "unavailable")


@pytest.mark.parametrize(
    "ahead,validity",
    [
        (-1 * S, "expired"),
        (0 * S, "expired"),
        (US, "expiring"),
        (SOON, "expiring"),
        (SOON + US, "valid"),
    ],
)
def test_validity_boundaries(auth_store, ahead, validity):
    checked = identity.now_utc()
    put_cert(auth_store, "local_https", checked, checked + ahead)
    assert certs(auth_store, checked)["local_https"]["validity"] == validity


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
def test_freshness_and_clock_skew_boundaries(auth_store, ago, state, age):
    checked = identity.now_utc()
    put_cert(auth_store, "local_https", checked - ago, checked + 90 * 86400 * S)
    put_model(auth_store, "embedding_model", checked - ago)
    for row in (
        certs(auth_store, checked)["local_https"],
        models(auth_store, checked)["embedding_model"],
    ):
        assert (row["state"], row["age_seconds"]) == (state, age)


def test_repeated_records_never_exceed_the_catalogues(auth_store):
    future = identity.now_utc() + 90 * 86400 * S
    for expires in (future, future + 1 * S, future + 2 * S):
        for key in certificate_observations.KEYS:
            assert certificate_observations.record(key, expires, auth_store)
    for availability in ("unavailable", "available"):
        for key in model_observations.KEYS:
            assert model_observations.record(key, availability, auth_store)
    with auth_store() as db:
        assert db.scalar(select(func.count()).select_from(CertificateObservation)) == 2
        assert db.scalar(select(func.count()).select_from(ModelAvailabilityObservation)) == 2
    assert {r["state"] for r in certs(auth_store, identity.now_utc()).values()} == {"observed"}
    assert {r["availability"] for r in models(auth_store, identity.now_utc()).values()} == {
        "available"
    }


def test_record_refuses_unknown_key_or_value(auth_store):
    future = identity.now_utc() + 90 * 86400 * S
    naive = future.replace(tzinfo=None)
    for key, expires in (
        ("other", future),
        ("local_https", naive),
        ("local_https", "2030-01-01"),
        ("local_https", certificate_observations.EARLIEST - 1 * S),
        ("local_https", certificate_observations.LATEST + 1 * S),
        ("local_https", None),
    ):
        with pytest.raises(ValueError):
            certificate_observations.record(key, expires, auth_store)
    for key, availability in (
        ("other", "available"),
        ("embedding_model", "healthy"),
        ("embedding_model", None),
    ):
        with pytest.raises(ValueError):
            model_observations.record(key, availability, auth_store)
    with auth_store() as db:
        assert db.scalar(select(func.count()).select_from(CertificateObservation)) == 0
        assert db.scalar(select(func.count()).select_from(ModelAvailabilityObservation)) == 0


def test_model_constraints_refuse_unknown_values(auth_store):
    now = identity.now_utc()
    with pytest.raises(IntegrityError):
        put_cert(auth_store, "other", now, now + 1 * S)
    # The expiry range is checked on PostgreSQL only: SQLite compares the bounds as text.
    with pytest.raises(IntegrityError):
        put_model(auth_store, "other", now)
    with pytest.raises(IntegrityError):
        put_model(auth_store, "embedding_model", now, "healthy")


class Broken:
    def begin(self):
        raise SQLAlchemyError("synthetic private connection detail")


def test_write_failure_is_reported_without_detail(capsys):
    future = identity.now_utc() + 90 * 86400 * S
    assert certificate_observations.record("local_https", future, Broken()) is False
    assert model_observations.record("embedding_model", "available", Broken()) is False
    assert capsys.readouterr().out == (
        "Certificate observation not recorded\nModel observation not recorded\n"
    )


@pytest.mark.parametrize("url", [CERT_URL, MODEL_URL])
@pytest.mark.parametrize(
    "body", [{"extra": True}, {"window": "24h"}, {"scope": "finance_private"}, {"scope": None}]
)
def test_strict_request(auth_client, auth_store, url, body):
    response = post(auth_client, url, admin_headers(auth_client, auth_store), **body)
    assert response.status_code == 422
    assert "finance_private" not in response.text and "local_https" not in response.text


@pytest.mark.parametrize("url", [CERT_URL, MODEL_URL])
def test_session_csrf_origin_and_current_grant_are_required(auth_client, auth_store, url):
    h = admin_headers(auth_client, auth_store)
    for headers in (
        {},
        {"X-CSRF-Token": "synthetic-wrong-token"},
        {**h, "Origin": "https://invalid.example"},
    ):
        response = post(auth_client, url, headers)
        assert response.status_code == 403 and "embedding_model" not in response.text
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "technical_admin", False)
    response = post(auth_client, url, h)
    assert response.status_code == 403 and "local_https" not in response.text
    auth_client.cookies.clear()
    response = post(auth_client, url, h)
    assert response.status_code == 401 and "local_https" not in response.text


@pytest.mark.parametrize("url", [CERT_URL, MODEL_URL])
def test_member_without_the_grant_is_denied(auth_client, url):
    response = post(auth_client, url, signin(auth_client))
    assert response.status_code == 403
    assert "local_https" not in response.text and "embedding_model" not in response.text


@pytest.mark.parametrize(
    "url,observer", [(CERT_URL, "observe_certificates"), (MODEL_URL, "observe_models")]
)
def test_stale_receipt_is_denied(auth_client, auth_store, monkeypatch, url, observer):
    h = admin_headers(auth_client, auth_store)
    real_observe, real_now = getattr(operations, observer), identity.now_utc

    def slow(db, checked):
        monkeypatch.setattr(identity, "now_utc", lambda: real_now() + 61 * S)
        return real_observe(db, checked)

    monkeypatch.setattr(operations, observer, slow)
    response = post(auth_client, url, h)
    assert response.status_code == 401 and "local_https" not in response.text


@pytest.mark.parametrize(
    "url,event",
    [(CERT_URL, "operations.certificate_status"), (MODEL_URL, "operations.model_status")],
)
def test_audit_failure_withholds_the_response(auth_client, auth_store, monkeypatch, url, event):
    h = admin_headers(auth_client, auth_store)
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == event:
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = post(auth_client, url, h)
    assert response.status_code >= 500
    assert "local_https" not in response.text and "embedding_model" not in response.text


def test_migration_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        config = Config(str(backend / "alembic.ini"), output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0049_connector_policy", "0050_cert_model_observations"
    up = render("upgrade", f"{older}:{newer}")
    assert "CREATE TABLE public.certificate_observations" in up
    assert "CREATE TABLE public.model_availability_observations" in up
    for name in (
        "ck_certificate_observation_key",
        "ck_certificate_observation_expiry",
        "ck_model_observation_key",
        "ck_model_observation_availability",
        "butler_certificate_observations_clock",
        "butler_model_observations_clock",
    ):
        assert name in up
    assert "'operations.certificate_status'" in up and "'operations.model_status'" in up
    for earlier in ("recovery", "worker", "capacity"):
        assert f"'operations.{earlier}_status'" in up
    assert "GRANT" not in up and "DELETE" not in up.replace("DELETE_", "")
    assert all(f"'{k}'" in up for k in certificate_observations.KEYS + model_observations.KEYS)
    down = render("downgrade", f"{newer}:{older}")
    assert "DROP TABLE public.certificate_observations" in down
    assert "DROP TABLE public.model_availability_observations" in down
    assert "'operations.certificate_status'" not in down and "'operations.model_status'" not in down
    for earlier in ("recovery", "worker", "capacity"):
        assert f"'operations.{earlier}_status'" in down
    assert "DROP FUNCTION public.butler_certificate_observations_clock()" in down
    assert "DROP FUNCTION public.butler_model_observations_clock()" in down


def test_no_application_code_calls_the_recorders():
    """Nothing in the application records an observation; keep that true."""
    app = Path(__file__).resolve().parents[1] / "app"
    own = {"certificate_observations.py", "model_observations.py"}
    callers = [
        path.name
        for path in app.glob("*.py")
        if path.name not in own
        and any(
            f"{module}.record" in path.read_text()
            for module in ("certificate_observations", "model_observations")
        )
    ]
    assert callers == []


def test_runtime_grant_is_select_insert_update_only():
    source = (Path(__file__).resolve().parents[1] / "app" / "runtime_role.py").read_text()
    grants = [line for line in source.split("cursor.execute") if "certificate_observations" in line]
    assert len(grants) == 1
    assert "GRANT SELECT, INSERT, UPDATE ON" in grants[0]
    assert "model_availability_observations" in grants[0]
    assert "DELETE" not in grants[0] and "TRUNCATE" not in grants[0] and "PUBLIC" not in grants[0]
