"""Routine briefing items under the restricted PostgreSQL role (spec 092)."""

from datetime import timedelta

import pytest
from sqlalchemy.orm import sessionmaker
from test_routines import BASE, call, create
from test_routines_postgres import clock, quiesce_owned_intent

from app import routine_worker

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
