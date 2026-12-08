"""Spec 084 on PostgreSQL: restricted-role access, database clock, guards and audit release."""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration

INSERT = "INSERT INTO public.recovery_observations (id, kind, outcome) VALUES (:id, :k, :o)"


def post(ws):
    return ws.client.post(
        "/api/v1/operations/recovery-status",
        headers=ws.headers,
        json={"scope": "technical_admin"},
    )


def insert(engine, kind="backup_recorded", outcome="succeeded"):
    with engine.begin() as connection:
        connection.execute(text(INSERT), {"id": uuid4(), "k": kind, "o": outcome})


def test_runtime_role_reads_owner_recorded_rows_and_cannot_write(ws):
    assert post(ws).json()["backup_age"] == "none_observed"
    insert(ws.db.owner_engine)  # recorded_at comes from the database default
    insert(ws.db.owner_engine, "restore_recorded", "failed")
    body = post(ws).json()
    assert body["backup_age"] == "fresh"
    assert body["last_restore"] == {"state": "recorded", "outcome": "failed", "age": "within_48h"}
    with pytest.raises(DBAPIError, match="permission denied"):
        insert(ws.db.runtime_engine)
    for statement in (
        "UPDATE public.recovery_observations SET outcome='succeeded'",
        "DELETE FROM public.recovery_observations",
        "TRUNCATE public.recovery_observations",
    ):
        for engine, refusal in (
            (ws.db.runtime_engine, "permission denied"),
            (ws.db.owner_engine, "append-only"),
        ):
            with pytest.raises(DBAPIError, match=refusal), engine.begin() as connection:
                connection.execute(text(statement))


@pytest.mark.parametrize("kind,outcome", [("other", "succeeded"), ("backup_recorded", "recorded")])
def test_catalogue_is_closed(ws, kind, outcome):
    with pytest.raises(IntegrityError):
        insert(ws.db.owner_engine, kind, outcome)


TIMED = (
    "INSERT INTO public.recovery_observations (id, kind, outcome, recorded_at) "
    "VALUES (:id, :k, :o, {at})"
)
CLOCK = "butler_recovery_observations_clock"


@pytest.mark.parametrize(
    "at", ["now() - interval '300 days'", "now() + interval '3 days'", "'infinity'"]
)
def test_the_database_refuses_a_supplied_time(ws, at):
    row = {"id": uuid4(), "k": "backup_recorded", "o": "succeeded"}
    refused = pytest.raises(DBAPIError, match="set by the database")
    with refused, ws.db.owner_engine.begin() as connection:
        connection.execute(text(TIMED.format(at=at)), row)
    assert post(ws).json()["backup_age"] == "none_observed"


def test_one_kind_cannot_have_two_rows_at_one_time(ws):
    refused = pytest.raises(IntegrityError, match="uq_recovery_observation_kind_time")
    with refused, ws.db.owner_engine.begin() as connection:
        for outcome in ("failed", "succeeded"):
            connection.execute(text(INSERT), {"id": uuid4(), "k": "restore_recorded", "o": outcome})


def aged(ws, kind, outcome, days):
    """Seed an old row: only the owner can lift the clock trigger, inside one transaction."""
    with ws.db.owner_engine.begin() as connection:
        table = "public.recovery_observations"
        connection.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER {CLOCK}"))
        connection.execute(
            text(TIMED.format(at=f"now() - interval '{days} days'")),
            {"id": uuid4(), "k": kind, "o": outcome},
        )
        connection.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER {CLOCK}"))


def test_old_rows_read_as_stale_and_by_age_bucket(ws):
    aged(ws, "backup_recorded", "succeeded", 3)
    aged(ws, "restore_recorded", "succeeded", 40)
    body = post(ws).json()
    assert body["backup_age"] == "stale"
    assert body["last_restore"] == {"state": "recorded", "outcome": "succeeded", "age": "older"}
    aged(ws, "restore_recorded", "quarantined", 10)
    assert post(ws).json()["last_restore"] == {
        "state": "recorded",
        "outcome": "quarantined",
        "age": "within_30d",
    }


def test_audit_write_failure_withholds_the_response(ws):
    count = text("SELECT count(*) FROM audit_events WHERE event_type='operations.recovery_status'")

    def audited():
        with ws.db.owner_engine.connect() as connection:
            return connection.scalar(count)

    before = audited()
    assert post(ws).status_code == 200 and audited() == before + 1
    with ws.db.owner_engine.begin() as connection:
        connection.execute(text("REVOKE INSERT ON public.audit_events FROM butler_runtime"))
    response = post(ws)
    assert response.status_code == 503 and "backup_age" not in response.text
    assert audited() == before + 1
