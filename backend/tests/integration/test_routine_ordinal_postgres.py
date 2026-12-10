"""Spec 098 on PostgreSQL: an ordinal rule stored as JSONB, a holiday skip and a created task.

Runs in the disposable PostgreSQL suite.
"""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select
from test_routine_ordinal import TUESDAY, ordinal
from test_routine_yearly import holiday
from test_routines import BASE, create

from app import identity, routine_worker
from app.models import Routine, RoutineOccurrence

pytestmark = pytest.mark.integration


def test_ordinal_plan_skips_a_holiday_and_generates_under_the_runtime_role(ws, monkeypatch):
    """Runs in its own fresh database: the sealed holiday receipt cannot be deleted, and it would
    block the downgrade round trips of other tests that share the migrated database."""
    client, h = ws.client, ws.headers
    clock = [BASE]
    monkeypatch.setattr(identity, "now_utc", lambda: clock[0])
    response = create(client, h, **ordinal(2, TUESDAY, ends_on="2026-12-31"))
    assert response.status_code == 201
    row = response.json()
    assert [p["day"] for p in row["data"]["plan"]] == ["2026-11-10", "2026-12-08"]
    assert holiday(client, h, "add", "2026-11-10", row["scope"]).status_code == 201
    clock[0] = BASE + timedelta(days=1, hours=1)
    assert routine_worker.run_once(ws.db.runtime)["advanced"] >= 1
    clock[0] = BASE + timedelta(days=29, hours=1)
    assert routine_worker.run_once(ws.db.runtime)["generated"] >= 1
    with ws.db.owner() as db:
        outcomes = [
            (r.local_date, r.outcome)
            for r in db.scalars(
                select(RoutineOccurrence)
                .where(RoutineOccurrence.routine_id == UUID(row["id"]))
                .order_by(RoutineOccurrence.local_date)
            )
        ]
        assert outcomes == [("2026-11-10", "holiday"), ("2026-12-08", "created")]
        stored = db.get(Routine, UUID(row["id"])).data["values"]
        assert (stored["nth"], stored["weekday"]) == (2, TUESDAY)
