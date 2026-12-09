"""Spec 097 on PostgreSQL: runtime grants, the 64-row cap under concurrency and a real holiday skip.

Written for the disposable PostgreSQL suite; it was not run where it was written. The rows it
commits are removed by the privileged connection at the end of each test.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker
from test_routine_delegation_postgres import make_routine
from test_routine_yearly import holiday, listed

from app import identity, routine_worker
from app.models import ManualTask, RoutineOccurrence

pytestmark = pytest.mark.integration

INSERT = (
    "INSERT INTO public.routine_holidays (id, scope_key, holiday_date, created_by, created_at) "
    "VALUES (gen_random_uuid(), :scope, :day, :user, now())"
)
SCOPE = "member_a_private"


def fill(engine, user_id, count, start=date(2040, 1, 1)):
    with engine.begin() as connection:
        for offset in range(count):
            connection.execute(
                text(INSERT),
                {"scope": SCOPE, "day": start + timedelta(days=offset), "user": user_id},
            )


def clean(postgres_engine):
    with postgres_engine.begin() as connection:
        connection.execute(text("DELETE FROM public.routine_holidays"))


def test_runtime_role_can_select_insert_delete_but_not_update_or_truncate(postgres_engine):
    with postgres_engine.connect() as connection:
        for privilege, expected in [
            ("SELECT", True),
            ("INSERT", True),
            ("DELETE", True),
            ("UPDATE", False),
            ("TRUNCATE", False),
        ]:
            assert (
                connection.scalar(
                    text(
                        "SELECT has_table_privilege('butler_runtime','public.routine_holidays',:p)"
                    ),
                    {"p": privilege},
                )
                is expected
            )


def test_database_caps_a_scope_at_64_and_refuses_bad_rows(
    scenario, runtime_engine, postgres_engine
):
    _, _, _, _, uid = scenario
    try:
        fill(runtime_engine, uid, 64)
        with pytest.raises(DBAPIError, match="Routine holiday limit reached"):
            fill(runtime_engine, uid, 1, date(2041, 1, 1))
        # Another scope has its own allowance; a duplicate and an unknown scope are refused.
        with runtime_engine.begin() as connection:
            connection.execute(
                text(INSERT), {"scope": "member_b_private", "day": date(2040, 1, 1), "user": uid}
            )
        day = date(2040, 1, 1)
        for scope, error in [
            ("member_b_private", "uq_routine_holiday|duplicate"),
            ("finance_private", "ck_routine_holiday_scope"),
        ]:
            with pytest.raises(IntegrityError, match=error), runtime_engine.begin() as connection:
                connection.execute(text(INSERT), {"scope": scope, "day": day, "user": uid})
        for statement in (
            "UPDATE public.routine_holidays SET holiday_date = holiday_date",
            "TRUNCATE public.routine_holidays",
        ):
            with pytest.raises(DBAPIError, match="permission denied"), runtime_engine.begin() as c:
                c.execute(text(statement))
    finally:
        clean(postgres_engine)


def test_concurrent_inserts_cannot_exceed_the_cap(scenario, runtime_engine, postgres_engine):
    _, _, _, _, uid = scenario
    try:
        fill(runtime_engine, uid, 63)

        def attempt(day):
            try:
                fill(runtime_engine, uid, 1, day)
                return True
            except DBAPIError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [date(2041, 1, 1), date(2041, 1, 2)]))
        assert sorted(results) == [False, True]
        with postgres_engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT count(*) FROM public.routine_holidays WHERE scope_key=:s"),
                    {"s": SCOPE},
                )
                == 64
            )
    finally:
        clean(postgres_engine)


def test_worker_records_a_holiday_receipt_under_the_runtime_role(
    scenario, runtime_engine, postgres_engine, monkeypatch
):
    client, h, _, admin, _ = scenario
    row = make_routine(client, h)
    first = row["data"]["plan"][0]["day"]
    try:
        assert holiday(client, h, "add", first).status_code == 201
        assert [i["date"] for i in listed(client, h).json()["items"]] == [first]
        runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
        due = datetime.fromisoformat(row["next_at"]) + timedelta(minutes=1)
        with monkeypatch.context() as patched:
            patched.setattr(identity, "now_utc", lambda: due)
            assert routine_worker.run_once(runtime)["advanced"] >= 1
        with admin() as db:
            receipt = db.scalar(
                select(RoutineOccurrence).where(
                    RoutineOccurrence.routine_id == UUID(row["id"]),
                    RoutineOccurrence.local_date == first,
                )
            )
            assert receipt.outcome == "holiday" and receipt.task_id is None
            assert db.scalar(select(ManualTask).where(ManualTask.due_at == receipt.due_at)) is None
        assert holiday(client, h, "remove", first).status_code == 200
        assert listed(client, h).json()["items"] == []
    finally:
        clean(postgres_engine)
