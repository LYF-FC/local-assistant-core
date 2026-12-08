"""Spec 094 on the restricted runtime role, the actual worker and the 0043 round trip."""

import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from conftest import client_for
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from test_manual_tasks import call as task_call
from test_routine_delegation import delegate
from test_routines import create
from test_task_delegation_postgres import add_member, login

from app import identity, routine_worker
from app.models import AuditEvent, ManualTask, Routine, RoutineOccurrence

pytestmark = pytest.mark.integration


def make_routine(client, h):
    today = identity.now_utc().date()
    response = create(
        client,
        h,
        timezone="UTC",
        starts_on=(today + timedelta(days=1)).isoformat(),
        ends_on=(today + timedelta(days=3)).isoformat(),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_runtime_routine_delegation_and_completion(scenario, runtime_engine, monkeypatch):
    client, h, _, admin, uid = scenario
    slug, other = add_member(admin, {"household_shared"})
    _, outsider = add_member(admin, {"member_b_private"})
    row = make_routine(client, h)
    assert delegate(client, h, row, outsider).status_code == 409
    row = delegate(client, h, row, other).json()
    assert row["delegate_id"] == other and row["revision"] == 2
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    due = datetime.fromisoformat(row["next_at"]) + timedelta(minutes=1)
    with monkeypatch.context() as patched:
        patched.setattr(identity, "now_utc", lambda: due)
        assert routine_worker.run_once(runtime)["generated"] >= 1
    with admin() as db:
        receipt = db.scalar(
            select(RoutineOccurrence).where(RoutineOccurrence.routine_id == UUID(row["id"]))
        )
        task = db.get(ManualTask, receipt.task_id)
        assert task.owner_id == uid and str(task.assignee_id) == other
        task_row = {"id": str(task.id), "scope": task.scope_key, "revision": task.revision}
    # The generated task carries the worker's future clock, and the seals refuse an earlier update.
    with monkeypatch.context() as patched, client_for(runtime) as recipient:
        patched.setattr(identity, "now_utc", lambda: due)
        rh = login(recipient, slug)
        assert delegate(recipient, rh, row, other).status_code == 403
        done = task_call(recipient, rh, task_row, "transition", status="done")
        assert done.status_code == 200 and done.json()["status"] == "done"
    with admin() as db:
        events = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == row["id"], AuditEvent.event_type == "routines.delegate"
                )
            )
        )
        assert [e.metadata_json["recipient_id"] for e in events] == [other]


def test_0043_downgrade_drops_delegation_and_reupgrades(scenario):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = delegate(client, h, make_routine(client, h), other).json()
    assert row["delegate_id"] == other
    backend = Path(__file__).resolve().parents[2]

    def migrate(*args):
        result = subprocess.run(
            ["alembic", *args], cwd=backend, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr

    try:
        migrate("downgrade", "0042_task_delegation")
    finally:
        migrate("upgrade", "head")
    migrate("check")
    with admin() as db:
        assert db.get(Routine, UUID(row["id"])).delegate_id is None
    assert delegate(client, h, row, other).status_code == 200
