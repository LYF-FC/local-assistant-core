"""Spec 099 on PostgreSQL: runtime grants, database constraints and concurrent choices.

Runs in the disposable PostgreSQL suite.
"""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import NeedsCandidateState

pytestmark = pytest.mark.integration

INSERT = (
    "INSERT INTO public.needs_candidate_states (id, owner_id, scope_key, rule, source_type, "
    "source_id, state, snoozed_until, created_at, updated_at) VALUES (gen_random_uuid(), :owner, "
    ":scope, :rule, :kind, gen_random_uuid(), :state, :until, now(), now())"
)


def test_runtime_role_can_select_insert_update_but_not_delete_or_truncate(
    postgres_engine, runtime_engine
):
    # The runtime_engine fixture creates the restricted role this test asks about.
    with postgres_engine.connect() as connection:
        for privilege, expected in [
            ("SELECT", True),
            ("INSERT", True),
            ("UPDATE", True),
            ("DELETE", False),
            ("TRUNCATE", False),
        ]:
            assert (
                connection.scalar(
                    text(
                        "SELECT has_table_privilege("
                        "'butler_runtime','public.needs_candidate_states',:p)"
                    ),
                    {"p": privilege},
                )
                is expected
            )
    for statement in (
        "DELETE FROM public.needs_candidate_states",
        "TRUNCATE public.needs_candidate_states",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), runtime_engine.begin() as c:
            c.execute(text(statement))


@pytest.mark.parametrize(
    "change,constraint",
    [
        ({"scope": "finance_private"}, "ck_needs_candidate_scope"),
        ({"rule": "inferred_need"}, "ck_needs_candidate_rule"),
        ({"kind": "approval"}, "ck_needs_candidate_rule"),
        ({"state": "snoozed"}, "ck_needs_candidate_choice"),
        ({"state": None}, "ck_needs_candidate_choice"),
        ({"until": "2030-01-01T00:00:00Z"}, "ck_needs_candidate_choice"),
    ],
)
def test_database_refuses_rows_outside_the_contract(scenario, runtime_engine, change, constraint):
    _, _, _, _, uid = scenario
    values = {
        "owner": uid,
        "scope": "household_shared",
        "rule": "task_overdue",
        "kind": "manual_task",
        "state": "dismissed",
        "until": None,
        **change,
    }
    with pytest.raises(IntegrityError, match=constraint), runtime_engine.begin() as connection:
        connection.execute(text(INSERT), values)


def test_runtime_role_stores_a_calendar_rule_choice_and_nothing_mismatched(
    scenario, runtime_engine
):
    _, _, _, _, uid = scenario
    values = {
        "owner": uid,
        "scope": "household_shared",
        "rule": "calendar_overload_day",
        "kind": "calendar_source",
        "state": "dismissed",
        "until": None,
    }
    with runtime_engine.begin() as connection:
        connection.execute(text(INSERT), values)
    mismatched = {**values, "kind": "manual_task"}
    refused = pytest.raises(IntegrityError, match="ck_needs_candidate_rule")
    with refused, runtime_engine.begin() as connection:
        connection.execute(text(INSERT), mismatched)


def test_concurrent_choices_on_one_candidate_keep_one_row(scenario):
    client, h, record, admin, uid = scenario
    # The scenario's pending approval is itself a candidate.
    body = {"scope": "household_shared", "rule": "approval_pending", "source_id": record["id"]}

    def choose(action):
        return client.post(f"/api/v1/needs/{action}", headers=h, json=body).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(choose, ["confirm", "dismiss"] * 4))
    assert results == [200] * 8
    with admin() as db:
        (row,) = db.scalars(
            select(NeedsCandidateState).where(NeedsCandidateState.owner_id == uid)
        ).all()
        assert row.source_id == UUID(record["id"]) and row.state in {"confirmed", "dismissed"}
        assert row.snoozed_until is None
    missing = client.post(
        "/api/v1/needs/dismiss", headers=h, json={**body, "source_id": str(uuid4())}
    )
    assert missing.status_code == 404
