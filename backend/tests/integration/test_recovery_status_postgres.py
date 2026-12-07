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


def insert(engine, kind="backup_recorded", outcome="recorded"):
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
        "UPDATE public.recovery_observations SET outcome='recorded'",
        "DELETE FROM public.recovery_observations",
        "TRUNCATE public.recovery_observations",
    ):
        for engine, refusal in (
            (ws.db.runtime_engine, "permission denied"),
            (ws.db.owner_engine, "append-only"),
        ):
            with pytest.raises(DBAPIError, match=refusal), engine.begin() as connection:
                connection.execute(text(statement))


@pytest.mark.parametrize("kind,outcome", [("other", "recorded"), ("backup_recorded", "ok")])
def test_catalogue_is_closed(ws, kind, outcome):
    with pytest.raises(IntegrityError):
        insert(ws.db.owner_engine, kind, outcome)


def test_audit_write_failure_withholds_the_response(ws):
    with ws.db.owner_engine.begin() as connection:
        connection.execute(text("REVOKE INSERT ON public.audit_events FROM butler_runtime"))
    response = post(ws)
    assert response.status_code >= 500 and "backup_age" not in response.text
