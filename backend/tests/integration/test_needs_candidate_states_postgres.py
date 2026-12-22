"""Spec 099 on PostgreSQL: runtime grants, database constraints and concurrent choices.

Runs in the disposable PostgreSQL suite.
"""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import AuditEvent, NeedsCandidateState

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
        ({"state": "undone"}, "ck_needs_candidate_choice"),
        ({"until": "2030-01-01T00:00:00Z"}, "ck_needs_candidate_choice"),
        (
            {"state": "confirmed", "until": "2030-01-01T00:00:00Z"},
            "ck_needs_candidate_choice",
        ),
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


# Spec 111. A neutral row cannot be deleted by the runtime role and it blocks the downgrade of a
# migrated database, so these tests run in the fresh-database ``ws`` fixture and never in the
# shared migrated database.


def test_only_the_neutral_pair_is_new_and_the_runtime_role_cannot_delete_it(ws):
    runtime, owner = ws.db.runtime_engine, ws.db.owner_engine
    values = {
        "owner": ws.uid,
        "scope": "household_shared",
        "rule": "task_overdue",
        "kind": "manual_task",
        "state": None,
        "until": None,
    }
    with runtime.begin() as connection:
        connection.execute(text(INSERT), values)
        connection.execute(text(INSERT), {**values, "rule": "document_review", "kind": "document"})
    for change in (
        {"state": "snoozed"},
        {"state": "undone"},
        {"state": "confirmed", "until": "2030-01-01T00:00:00Z"},
        {"state": "dismissed", "until": "2030-01-01T00:00:00Z"},
    ):
        with (
            pytest.raises(IntegrityError, match="ck_needs_candidate_choice"),
            runtime.begin() as connection,
        ):
            connection.execute(text(INSERT), {**values, "rule": "task_due", **change})
    # A snooze with a time is still valid.
    with runtime.begin() as connection:
        connection.execute(
            text(INSERT), {**values, "rule": "task_due", "until": "2030-01-01T00:00:00Z"}
        )
    with owner.connect() as connection:
        neutral = connection.scalar(
            text(
                "SELECT count(*) FROM needs_candidate_states "
                "WHERE state IS NULL AND snoozed_until IS NULL"
            )
        )
        assert neutral == 2
    # Undo is an UPDATE of the existing row; the runtime role still cannot delete it.
    with runtime.begin() as connection:
        connection.execute(
            text(
                "UPDATE needs_candidate_states SET state = 'dismissed' WHERE rule = 'document_review'"
            )
        )
        connection.execute(
            text("UPDATE needs_candidate_states SET state = NULL WHERE rule = 'document_review'")
        )
    for statement in (
        "DELETE FROM public.needs_candidate_states WHERE state IS NULL",
        "TRUNCATE public.needs_candidate_states",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), runtime.begin() as connection:
            connection.execute(text(statement))


def test_competing_undo_requests_leave_one_neutral_row_and_one_success_event(ws):
    body = {"scope": "household_shared", "payload": {"note": "synthetic-only"}}
    record = ws.client.post("/api/v1/approvals", headers=ws.headers, json=body).json()
    target = {"scope": "household_shared", "rule": "approval_pending", "source_id": record["id"]}
    dismissed = ws.client.post("/api/v1/needs/dismiss", headers=ws.headers, json=target)
    assert dismissed.status_code == 200

    def undo(_):
        response = ws.client.post("/api/v1/needs/undo", headers=ws.headers, json=target)
        return response.status_code, response.json().get("changed")

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(undo, range(6)))
    assert [status for status, _ in results] == [200] * 6
    assert sorted(changed for _, changed in results) == [False] * 5 + [True]
    with ws.db.owner() as db:
        (row,) = db.scalars(
            select(NeedsCandidateState).where(NeedsCandidateState.owner_id == ws.uid)
        ).all()
        assert (row.state, row.snoozed_until) == (None, None)
        assert row.source_id == UUID(record["id"])
        written = db.scalars(
            select(AuditEvent).where(
                AuditEvent.event_type == "needs.undone", AuditEvent.entity_id == record["id"]
            )
        ).all()
        assert len(written) == 1 and written[0].result_status == "success"
    # A later choice replaces the neutral row rather than adding one.
    assert (
        ws.client.post("/api/v1/needs/confirm", headers=ws.headers, json=target).status_code == 200
    )
    with ws.db.owner() as db:
        (row,) = db.scalars(
            select(NeedsCandidateState).where(NeedsCandidateState.owner_id == ws.uid)
        ).all()
        assert row.state == "confirmed"


BACKEND = Path(__file__).resolve().parents[2]
FROM_DISMISSED = '{"from": "dismissed"}'


def test_0052_upgrade_downgrade_and_audit_survival(ws):
    """0052 only widens a constraint; its downgrade refuses while a neutral row exists.

    Runs in the fresh-database ``ws`` fixture, whose teardown drops the whole database. The sealed
    audit row and the neutral rows below must never reach the shared migrated database: nobody can
    delete the first, and the runtime role cannot delete the others.
    """
    owner = ws.db.owner_engine

    def alembic(*args):
        return subprocess.run(
            ["alembic", *args],
            cwd=BACKEND,
            env={**os.environ, "BUTLER_POSTGRES_DB": ws.db.name},
            capture_output=True,
            text=True,
            check=False,
        )

    def migrate(*args):
        result = alembic(*args)
        assert result.returncode == 0, result.stdout + result.stderr

    def version():
        with owner.connect() as connection:
            return connection.scalar(text("SELECT version_num FROM alembic_version"))

    insert = text(
        "INSERT INTO needs_candidate_states (id, owner_id, scope_key, rule, source_type, "
        "source_id, state, snoozed_until, created_at, updated_at) VALUES (gen_random_uuid(), "
        ":owner, 'household_shared', :rule, :kind, gen_random_uuid(), :state, "
        "CAST(:until AS timestamptz), now(), now())"
    )
    neutral = {
        "owner": ws.uid,
        "rule": "document_review",
        "kind": "document",
        "state": None,
        "until": None,
    }
    old_rows = (
        ("task_overdue", "manual_task", "dismissed", None),
        ("task_due", "manual_task", "confirmed", None),
        ("approval_pending", "approval", None, "2999-01-01T00:00:00Z"),
    )
    # Specs 112 and 114 added 0053 and 0054 on top; this test is about 0052, so step down to it first
    # (no large row and no consented filing exists).
    assert version() == "g121_care_journal_provisional"
    migrate("downgrade", "0052_needs_choice_undo")
    assert version() == "0052_needs_choice_undo"
    with owner.begin() as connection:
        for rule, kind, state, until in old_rows:
            connection.execute(
                insert,
                {"owner": ws.uid, "rule": rule, "kind": kind, "state": state, "until": until},
            )
        connection.execute(insert, neutral)
        connection.execute(
            text(
                "INSERT INTO audit_events (id, occurred_at, environment, initiator_type, "
                "initiator_id, scope_key, event_type, entity_type, entity_id, source_context, "
                "result_status, metadata_json) VALUES (gen_random_uuid(), now(), 'test', 'human', "
                ":owner, 'household_shared', 'needs.undone', 'document', 'synthetic-0052', '{}', "
                "'success', CAST(:metadata AS jsonb))"
            ),
            {"owner": str(ws.uid), "metadata": FROM_DISMISSED},
        )
    state = text(
        "SELECT rule, state, snoozed_until IS NOT NULL FROM needs_candidate_states "
        "WHERE owner_id = :owner ORDER BY rule"
    )
    audit = text("SELECT count(*) FROM audit_events WHERE event_type = 'needs.undone'")
    with owner.connect() as connection:
        before = connection.execute(state, {"owner": ws.uid}).all()
        audit_before = connection.scalar(audit)
    assert len(before) == 4 and audit_before == 1
    # The downgrade refuses, changing nothing, while a neutral row exists.
    refused = alembic("downgrade", "0051_asset_version_catalogue")
    assert refused.returncode != 0
    assert "Refusing to downgrade" in refused.stdout + refused.stderr
    assert version() == "0052_needs_choice_undo"
    with owner.connect() as connection:
        assert connection.execute(state, {"owner": ws.uid}).all() == before
        assert connection.scalar(audit) == audit_before
    # With the neutral row gone it restores the earlier constraint and keeps every other row.
    with owner.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM needs_candidate_states "
                "WHERE owner_id = :owner AND state IS NULL AND snoozed_until IS NULL"
            ),
            {"owner": ws.uid},
        )
    migrate("downgrade", "0051_asset_version_catalogue")
    assert version() == "0051_asset_version_catalogue"
    with owner.connect() as connection:
        kept = connection.execute(state, {"owner": ws.uid}).all()
        assert kept == [row for row in before if row[0] != "document_review"]
        assert connection.scalar(audit) == audit_before
    with pytest.raises(IntegrityError, match="ck_needs_candidate_choice"), owner.begin() as c:
        c.execute(insert, neutral)
    # Upgrading again keeps the rows and the audit history, and accepts a neutral row again.
    migrate("upgrade", "head")
    migrate("check")
    assert version() == "g121_care_journal_provisional"
    with owner.begin() as connection:
        assert connection.execute(state, {"owner": ws.uid}).all() == kept
        assert connection.scalar(audit) == audit_before
        connection.execute(insert, neutral)
