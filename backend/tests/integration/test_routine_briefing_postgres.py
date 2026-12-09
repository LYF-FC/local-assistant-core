"""Routine briefing items under the restricted PostgreSQL role (spec 092)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD, client_for
from sqlalchemy import event, select
from sqlalchemy.orm import sessionmaker
from test_routines import BASE, call, create
from test_routines_postgres import clock, quiesce_owned_intent

from app import routine_worker
from app.manage import provision
from app.models import AuditEvent

pytestmark = pytest.mark.integration
__all__ = ["clock", "quiesce_owned_intent"]  # re-exported autouse fixtures


def test_runtime_briefing_reads_own_recorded_occurrence(scenario, runtime_engine, clock):
    client, h, _, _, _ = scenario
    row = create(client, h, local_time="09:01").json()
    clock[0] = BASE + timedelta(minutes=2)
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    assert routine_worker.run_once(maker)["generated"] == 1
    query = {
        "scope": row["scope"],
        "day": "2026-11-09",
        "timezone": "Europe/Paris",
        "horizon_days": 1,
    }
    response = client.post("/api/v1/calendars/briefing", headers=h, json=query)
    assert response.status_code == 200, response.text
    own = [i for i in response.json()["routines"] if i["routine_id"] == row["id"]]
    assert [(i["origin"], i["outcome"], i["task_status"]) for i in own] == [
        ("routine", "created", "open")
    ]
    row = call(client, h, row, "read").json()
    assert call(client, h, row, "action", action="forget").status_code == 200
    body = client.post("/api/v1/calendars/briefing", headers=h, json=query).json()
    assert not [i for i in body["routines"] if i["routine_id"] == row["id"]]


def test_runtime_briefing_locks_routines_first_audits_and_hides_them_from_a_member(
    scenario, runtime_engine, clock
):
    client, h, _, admin, uid = scenario
    row = create(client, h, local_time="09:01").json()
    clock[0] = BASE + timedelta(minutes=2)
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    assert routine_worker.run_once(maker)["generated"] == 1
    query = {
        "scope": row["scope"],
        "day": "2026-11-09",
        "timezone": "Europe/Paris",
        "horizon_days": 1,
    }
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FOR SHARE" in statement:
            statements.append(statement)

    event.listen(runtime_engine, "before_cursor_execute", capture)
    try:
        response = client.post("/api/v1/calendars/briefing", headers=h, json=query)
    finally:
        event.remove(runtime_engine, "before_cursor_execute", capture)
    assert response.status_code == 200, response.text
    first = {
        name: next(i for i, s in enumerate(statements) if f"FROM {name} " in s)
        for name in ("routines", "manual_tasks")
    }
    # Routine rows are locked before any task row, like every routine mutation.
    assert first["routines"] < first["manual_tasks"]
    item = next(i for i in response.json()["routines"] if i["routine_id"] == row["id"])
    with admin() as db:
        audit = db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.event_type == "calendar.briefing", AuditEvent.initiator_id == str(uid)
            )
            .order_by(AuditEvent.occurred_at.desc())
        ).first()
        assert audit.metadata_json["routines"][0]["id"] == row["id"]
        assert {r["id"] for r in audit.metadata_json["routine_tasks"]} == {item["task_id"]}
        slug = "synthetic-" + uuid4().hex
        provision(db, slug, "Synthetic second member", SYNTHETIC_PASSWORD, {"household_shared"})
        db.commit()
    with client_for(maker) as other:
        login = other.post(
            "/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD}
        )
        assert login.status_code == 200
        body = other.post(
            "/api/v1/calendars/briefing",
            headers={"X-CSRF-Token": login.json()["csrf_token"]},
            json=query,
        ).json()
    # A member of the same scope never sees the creator's receipts.
    assert body["routines"] == [] and body["limits"]["unreadable_routine_items"] == 0
