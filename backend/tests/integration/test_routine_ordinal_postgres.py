"""Spec 098 on PostgreSQL: an ordinal rule stored as JSONB, a holiday skip and a created task.

Written for the disposable PostgreSQL suite; it was not run where it was written.
"""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker
from test_routine_ordinal import TUESDAY, ordinal
from test_routine_yearly import holiday
from test_routines import BASE, create

from app import identity, routine_worker
from app.models import Routine, RoutineOccurrence

pytestmark = pytest.mark.integration


def test_ordinal_plan_skips_a_holiday_and_generates_under_the_runtime_role(
    scenario, runtime_engine, postgres_engine, monkeypatch
):
    client, h, _, admin, _ = scenario
    clock = [BASE]
    monkeypatch.setattr(identity, "now_utc", lambda: clock[0])
    response = create(client, h, **ordinal(2, TUESDAY, ends_on="2026-12-31"))
    assert response.status_code == 201
    row = response.json()
    assert [p["day"] for p in row["data"]["plan"]] == ["2026-11-10", "2026-12-08"]
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    try:
        assert holiday(client, h, "add", "2026-11-10", row["scope"]).status_code == 201
        clock[0] = BASE + timedelta(days=1, hours=1)
        assert routine_worker.run_once(runtime)["advanced"] >= 1
        clock[0] = BASE + timedelta(days=29, hours=1)
        assert routine_worker.run_once(runtime)["generated"] >= 1
        with admin() as db:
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
    finally:
        with postgres_engine.begin() as connection:
            connection.execute(text("DELETE FROM public.routine_holidays"))
