"""Spec 110: asset/version catalogue, states, relation, authority and audit (synthetic SQLite)."""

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
from app import asset_version_observations, identity, operations
from app.manage import set_scope
from app.models import AssetVersionObservation, AssetVersionTarget, AuditEvent, User

URL = "/api/v1/operations/asset-version-status"
KEYS = ("application_backend", "application_frontend", "database_engine", "local_answer_model")
S = timedelta(seconds=1)
US = timedelta(microseconds=1)
BOUND = 86400 * S
ROW = {
    "state": "not_observed",
    "status": None,
    "observed_version": None,
    "recorded_at": None,
    "age_seconds": None,
    "target_version": None,
    "relation": "not_comparable",
}


def post(client, headers, **body):
    return client.post(URL, headers=headers, json={"scope": "technical_admin", **body})


def put_target(store, key, version):
    with store.begin() as db:
        db.merge(AssetVersionTarget(asset=key, target_version=version))


def put_observation(store, key, recorded, status="reported", version="1.0"):
    with store.begin() as db:
        db.merge(
            AssetVersionObservation(
                asset=key, recorded_at=recorded, status=status, observed_version=version
            )
        )


def assets(store, checked):
    with store() as db:
        return {row["key"]: row for row in operations.observe_assets(db, checked)}


def count(store, model):
    with store() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_empty_tables_are_not_observed_with_exact_keys_and_one_audit(auth_client, auth_store):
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
        "assets",
    }
    assert (body["fresh_within_seconds"], body["clock_skew_seconds"]) == (86400, 5)
    assert body["assets"] == [{"key": key, **ROW} for key in KEYS]
    with auth_store() as db:
        rows = db.query(AuditEvent).filter(
            AuditEvent.event_type == "operations.asset_version_status"
        )
        assert [(e.result_status, e.metadata_json) for e in rows] == [("success", {})]


def test_target_without_observation_is_shown_but_not_comparable(auth_client, auth_store):
    put_target(auth_store, "database_engine", "16.4")
    row = post(auth_client, admin_headers(auth_client, auth_store)).json()["assets"][2]
    assert row == {"key": "database_engine", **ROW, "target_version": "16.4"}


def test_relation_to_the_target_is_information_only(auth_client, auth_store):
    now = identity.now_utc()
    for key, target in zip(KEYS, ("2.0", "2.0", "16.4", "9")):
        put_target(auth_store, key, target)
    put_observation(auth_store, "application_backend", now - 60 * S, "reported", "2.0")
    put_observation(auth_store, "application_frontend", now - 60 * S, "reported", "1.9")
    put_observation(auth_store, "database_engine", now - 60 * S, "absent", None)
    put_observation(auth_store, "local_answer_model", now - 2 * BOUND, "unreadable", None)
    rows = post(auth_client, admin_headers(auth_client, auth_store)).json()["assets"]
    assert [(r["state"], r["status"], r["relation"]) for r in rows] == [
        ("observed", "reported", "matches_target"),
        ("observed", "reported", "differs_from_target"),
        ("observed", "absent", "not_comparable"),
        ("stale", "unreadable", "not_comparable"),
    ]
    assert rows[1]["observed_version"] == "1.9" and rows[1]["target_version"] == "2.0"
    assert rows[2]["observed_version"] is None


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
    put_target(auth_store, "database_engine", "1.0")
    put_observation(auth_store, "database_engine", checked - ago)
    row = assets(auth_store, checked)["database_engine"]
    assert (row["state"], row["age_seconds"]) == (state, age)


def test_repeated_records_never_exceed_the_catalogue(auth_store):
    for key in KEYS:
        put_target(auth_store, key, "9.9")
    for version in ("1.0", "1.1", "1.2"):
        for key in asset_version_observations.KEYS:
            assert asset_version_observations.record(key, "reported", version, auth_store)
    assert asset_version_observations.record("database_engine", "absent", None, auth_store)
    assert count(auth_store, AssetVersionObservation) == 4
    assert count(auth_store, AssetVersionTarget) == 4
    result = assets(auth_store, identity.now_utc())
    assert tuple(result) == KEYS
    assert result["database_engine"]["status"] == "absent"
    assert result["database_engine"]["observed_version"] is None
    assert result["application_backend"]["observed_version"] == "1.2"


def test_a_duplicate_observation_cannot_remove_or_change_a_target(auth_store):
    put_target(auth_store, "database_engine", "16.4")
    for version in ("1.0", "2.0"):
        assert asset_version_observations.record("database_engine", "reported", version, auth_store)
    with auth_store() as db:
        targets = db.execute(select(AssetVersionTarget.asset, AssetVersionTarget.target_version))
        assert [tuple(r) for r in targets] == [("database_engine", "16.4")]


def test_record_refuses_unknown_asset_status_or_version(auth_store):
    for key, status, version in (
        ("other", "reported", "1.0"),
        ("database_engine", "healthy", None),
        ("database_engine", "reported", None),
        ("database_engine", "reported", ""),
        ("database_engine", "reported", "1 0"),
        ("database_engine", "reported", "../etc"),
        ("database_engine", "reported", "-1"),
        ("database_engine", "reported", "1" * 33),
        ("database_engine", "reported", b"1.0"),
        ("database_engine", "absent", "1.0"),
        ("database_engine", "unreadable", "1.0"),
    ):
        with pytest.raises(ValueError):
            asset_version_observations.record(key, status, version, auth_store)
    assert count(auth_store, AssetVersionObservation) == 0
    assert asset_version_observations.valid_version("1" * 32)


def test_model_constraints_refuse_unknown_values(auth_store):
    now = identity.now_utc()
    with pytest.raises(IntegrityError):
        put_target(auth_store, "other", "1.0")
    with pytest.raises(IntegrityError):
        put_target(auth_store, "database_engine", "")
    put_target(auth_store, "database_engine", "1.0")
    with pytest.raises(IntegrityError):
        put_observation(auth_store, "other", now)
    with pytest.raises(IntegrityError):
        put_observation(auth_store, "database_engine", now, "healthy", None)
    # A reported statement needs a version; an absent or unreadable one must not carry one.
    with pytest.raises(IntegrityError):
        put_observation(auth_store, "database_engine", now, "reported", None)
    with pytest.raises(IntegrityError):
        put_observation(auth_store, "database_engine", now, "absent", "1.0")


class Broken:
    def begin(self):
        raise SQLAlchemyError("synthetic private connection detail")


def test_write_failure_is_reported_without_detail(capsys):
    assert (
        asset_version_observations.record("database_engine", "reported", "1.0", Broken()) is False
    )
    assert capsys.readouterr().out == "Asset version observation not recorded\n"


@pytest.mark.parametrize(
    "body", [{"extra": True}, {"window": "24h"}, {"scope": "finance_private"}, {"scope": None}]
)
def test_strict_request(auth_client, auth_store, body):
    response = post(auth_client, admin_headers(auth_client, auth_store), **body)
    assert response.status_code == 422
    assert "finance_private" not in response.text and "database_engine" not in response.text


def test_session_csrf_origin_and_current_grant_are_required(auth_client, auth_store):
    h = admin_headers(auth_client, auth_store)
    for headers in (
        {},
        {"X-CSRF-Token": "synthetic-wrong-token"},
        {**h, "Origin": "https://invalid.example"},
    ):
        response = post(auth_client, headers)
        assert response.status_code == 403 and "database_engine" not in response.text
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "technical_admin", False)
    response = post(auth_client, h)
    assert response.status_code == 403 and "database_engine" not in response.text
    auth_client.cookies.clear()
    response = post(auth_client, h)
    assert response.status_code == 401 and "database_engine" not in response.text


def test_member_without_the_grant_is_denied(auth_client):
    response = post(auth_client, signin(auth_client))
    assert response.status_code == 403
    assert "database_engine" not in response.text


def test_stale_receipt_is_denied(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real_observe, real_now = operations.observe_assets, identity.now_utc

    def slow(db, checked):
        monkeypatch.setattr(identity, "now_utc", lambda: real_now() + 61 * S)
        return real_observe(db, checked)

    monkeypatch.setattr(operations, "observe_assets", slow)
    response = post(auth_client, h)
    assert response.status_code == 401 and "database_engine" not in response.text


def test_audit_failure_withholds_the_response(auth_client, auth_store, monkeypatch):
    h = admin_headers(auth_client, auth_store)
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == "operations.asset_version_status":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = post(auth_client, h)
    assert response.status_code >= 500
    assert "database_engine" not in response.text


def test_migration_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        # No ini filename: env.py only calls logging.config.fileConfig when a
        # config file is set, and that would disable the app loggers that
        # later tests in this pytest process assert on.
        config = Config(output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0050_cert_model_observations", "0051_asset_version_catalogue"
    up = render("upgrade", f"{older}:{newer}")
    assert "CREATE TABLE public.asset_version_targets" in up
    assert "CREATE TABLE public.asset_version_observations" in up
    for name in (
        "ck_asset_version_target_key",
        "ck_asset_version_target_version",
        "ck_asset_version_observation_key",
        "ck_asset_version_observation_status",
        "ck_asset_version_observation_version",
        "ck_asset_version_observation_shape",
        "fk_asset_version_observation_target",
        "butler_asset_version_targets_clock",
        "butler_asset_version_observations_guard",
    ):
        assert name in up
    assert "ON UPDATE RESTRICT ON DELETE RESTRICT" in up
    assert "'operations.asset_version_status'" in up
    for earlier in ("recovery", "worker", "capacity", "certificate", "model"):
        assert f"'operations.{earlier}_status'" in up
    assert "GRANT" not in up and "DELETE" not in up.replace("DELETE_", "").replace(
        "ON DELETE RESTRICT", ""
    )
    assert all(f"'{k}'" in up for k in asset_version_observations.KEYS)
    assert all(f"'{s}'" in up for s in asset_version_observations.STATUSES)
    down = render("downgrade", f"{newer}:{older}")
    assert down.index("DROP TABLE public.asset_version_observations") < down.index(
        "DROP TABLE public.asset_version_targets"
    )
    assert "'operations.asset_version_status'" not in down
    for earlier in ("recovery", "worker", "capacity", "certificate", "model"):
        assert f"'operations.{earlier}_status'" in down
    assert "DROP FUNCTION public.butler_asset_version_observations_guard()" in down
    assert "DROP FUNCTION public.butler_asset_version_targets_clock()" in down


def test_no_application_code_calls_the_recorder():
    """Nothing in the application records an observation or writes a target; keep that true."""
    app = Path(__file__).resolve().parents[1] / "app"
    callers = [
        path.name
        for path in app.glob("*.py")
        if path.name not in {"asset_version_observations.py"}
        and "asset_version_observations.record" in path.read_text()
    ]
    assert callers == []
    writers = [
        path.name
        for path in app.glob("*.py")
        if "AssetVersionTarget(" in path.read_text() and path.name != "models.py"
    ]
    assert writers == []


def test_runtime_grants_observations_select_insert_update_and_targets_select_only():
    source = (Path(__file__).resolve().parents[1] / "app" / "runtime_role.py").read_text()
    grants = [part for part in source.split("cursor.execute") if "asset_version_" in part]
    assert len(grants) == 2
    observations = next(g for g in grants if "asset_version_observations" in g)
    targets = next(g for g in grants if "asset_version_targets" in g)
    assert "GRANT SELECT, INSERT, UPDATE ON public.asset_version_observations" in observations
    assert "GRANT SELECT ON public.asset_version_targets" in targets
    for grant in grants:
        assert "DELETE" not in grant and "TRUNCATE" not in grant and "PUBLIC" not in grant
    assert "INSERT" not in targets and "UPDATE" not in targets
