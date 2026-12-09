"""Spec 094 on the restricted runtime role, the actual worker and the 0043 round trip."""

import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from conftest import client_for
from sqlalchemy import event, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from test_manual_tasks import call as task_call
from test_routine_delegation import delegate
from test_routines import create
from test_task_delegation_postgres import add_member, login

from app import identity, routine_worker
from app.manage import set_scope
from app.models import AuditEvent, ManualTask, Routine, RoutineOccurrence, RoutineRevision, User
from app.routines import document

pytestmark = pytest.mark.integration


def make_routine(client, h, **changes):
    today = identity.now_utc().date()
    response = create(
        client,
        h,
        **changes,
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


def write_delegate(runtime_engine, row, other, *, counted, snapshot_delegate):
    """One transaction as the runtime role: set the delegate, bump the revision, add its history."""
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with maker.begin() as db:
        stored = db.get(Routine, UUID(row["id"]))
        stored.delegate_id = UUID(other)
        stored.revision += 1
        stored.changes += 1 if counted else 0
        stored.updated_at = identity.now_utc()
        db.flush()
        snapshot = document(stored)
        snapshot["delegate_id"] = snapshot_delegate
        db.add(
            RoutineRevision(
                routine_id=stored.id,
                revision=stored.revision,
                actor_id=stored.owner_id,
                snapshot=snapshot,
                created_at=stored.updated_at,
            )
        )


def test_database_treats_a_delegate_change_as_a_counted_change(scenario, runtime_engine):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = make_routine(client, h)
    with pytest.raises(DBAPIError, match="Routine identity or progression is sealed"):
        write_delegate(runtime_engine, row, other, counted=False, snapshot_delegate=other)
    with pytest.raises(DBAPIError, match="Routine snapshot differs from parent"):
        write_delegate(runtime_engine, row, other, counted=True, snapshot_delegate=None)
    with admin() as db:
        assert db.get(Routine, UUID(row["id"])).delegate_id is None
    # The same write with a counted change and a matching snapshot commits.
    write_delegate(runtime_engine, row, other, counted=True, snapshot_delegate=other)
    with admin() as db:
        assert str(db.get(Routine, UUID(row["id"])).delegate_id) == other


def test_database_refuses_a_delegate_on_a_private_or_forgotten_routine(scenario, runtime_engine):
    client, h, _, admin, uid = scenario
    _, other = add_member(admin, {"household_shared"})
    with admin.begin() as db:
        set_scope(db, db.get(User, uid), "member_a_private", True)
    private = make_routine(client, h, scope="member_a_private")
    with pytest.raises(DBAPIError, match="ck_routine_delegate_scope"):
        write_delegate(runtime_engine, private, other, counted=True, snapshot_delegate=other)
    shared = make_routine(client, h)
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with pytest.raises(DBAPIError, match="ck_routine_delegate_state"), maker.begin() as db:
        stored = db.get(Routine, UUID(shared["id"]))
        stored.delegate_id = UUID(other)
        stored.state, stored.data, stored.next_at = "forgotten", None, None
        stored.revision += 1
        stored.changes += 1
        stored.updated_at = identity.now_utc()


def test_recipient_directory_on_the_runtime_role(scenario, runtime_engine):
    client, h, _, admin, _ = scenario
    slug, other = add_member(admin, {"household_shared"})
    outsider_slug, outsider = add_member(admin, {"member_b_private"})
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)

    def listing(caller, headers, scope="household_shared"):
        return caller.post("/api/v1/tasks/recipients", headers=headers, json={"scope": scope})

    items = listing(client, h).json()["items"]
    assert other in {x["id"] for x in items} and outsider not in {x["id"] for x in items}
    assert all(set(x) == {"id", "display_name"} for x in items)
    assert listing(client, {}).status_code == 403
    with client_for(runtime) as member_client:
        mh = login(member_client, slug)
        assert listing(member_client, mh).status_code == 200
        assert listing(member_client, mh, "member_b_private").status_code == 403
    with client_for(runtime) as outside:
        # A member without the shared scope cannot read the directory or learn who holds it.
        assert listing(outside, login(outside, outsider_slug)).status_code == 403


def test_delegation_locks_the_recipient_before_the_routine_row(scenario, runtime_engine):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = make_routine(client, h)
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FOR SHARE" in statement or "FOR UPDATE" in statement:
            statements.append(statement)

    event.listen(runtime_engine, "before_cursor_execute", capture)
    try:
        assert delegate(client, h, row, other).status_code == 200
    finally:
        event.remove(runtime_engine, "before_cursor_execute", capture)
    routine = next(
        i for i, s in enumerate(statements) if "FROM routines" in s and "FOR UPDATE" in s
    )
    users = [i for i, s in enumerate(statements) if "FROM users" in s]
    # The actor's user row, then the recipient's, then the routine.
    assert len([i for i in users if i < routine]) >= 2


@pytest.mark.parametrize("loss", ["deactivated", "scope_revoked"])
def test_worker_assigns_to_the_creator_when_the_delegate_is_unavailable(
    scenario, runtime_engine, monkeypatch, loss
):
    client, h, _, admin, uid = scenario
    _, other = add_member(admin, {"household_shared"})
    row = delegate(client, h, make_routine(client, h), other).json()
    with admin.begin() as db:
        member = db.get(User, UUID(other))
        if loss == "deactivated":
            member.is_active = False
        else:
            set_scope(db, member, "household_shared", False)
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    due = datetime.fromisoformat(row["next_at"]) + timedelta(minutes=1)
    with monkeypatch.context() as patched:
        patched.setattr(identity, "now_utc", lambda: due)
        assert routine_worker.run_once(runtime)["generated"] >= 1
    with admin() as db:
        task = db.scalar(select(ManualTask).where(ManualTask.owner_id == uid))
        assert task.assignee_id == uid
        assert task.source_reference.endswith("delegate unavailable, assigned to creator")
        assert str(db.get(Routine, UUID(row["id"])).delegate_id) == other
