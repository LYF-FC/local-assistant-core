"""Spec 093 on the restricted runtime role, history seals and the 0042 round trip."""

import subprocess
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD, client_for
from sqlalchemy import event, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from test_manual_tasks import call, create
from test_task_delegation import delegate
from test_task_reminders import schedule

from app import identity
from app.manage import provision
from app.manual_tasks import document
from app.models import AuditEvent, ManualTask, ManualTaskRevision, TaskReminderEvent

pytestmark = pytest.mark.integration


def add_member(admin, scopes):
    with admin.begin() as db:
        user = provision(
            db,
            "synthetic-delegate-" + uuid4().hex,
            "Synthetic delegate",
            SYNTHETIC_PASSWORD,
            scopes,
        )
        return user.slug, str(user.id)


def login(client, slug):
    response = client.post(
        "/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD}
    )
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def test_runtime_delegation_completion_and_visibility(scenario, runtime_engine):
    client, h, _, admin, uid = scenario
    slug, other = add_member(admin, {"household_shared"})
    outsider_slug, outsider = add_member(admin, {"member_b_private"})
    row = create(client, h).json()
    assert schedule(client, h, row, identity.now_utc() + timedelta(hours=1)).status_code == 200
    assert delegate(client, h, row, outsider).status_code == 409
    row = delegate(client, h, row, other).json()
    assert row["assignee_id"] == other and row["revision"] == 2
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with client_for(runtime) as recipient:
        rh = login(recipient, slug)
        assert call(recipient, rh, row, "history").status_code == 403
        closed = call(recipient, rh, row, "transition", status="done")
        assert closed.status_code == 200 and closed.json()["status"] == "done"
    with client_for(runtime) as third:
        assert call(third, login(third, outsider_slug), row, "read").status_code == 403
    with client_for(runtime) as owner_view:
        # The fixture client's cookie is untouched by the other members' separate clients.
        assert owner_view.cookies.get(identity.COOKIE) is None
    items = call(client, h, row, "history").json()["items"]
    assert [(x["operation"], x["actor_id"]) for x in items] == [
        ("created", str(uid)),
        ("delegated", str(uid)),
        ("completed", other),
    ]
    with admin() as db:
        event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity_id == row["id"], AuditEvent.event_type == "tasks.delegate"
            )
        )
        assert event.initiator_id == str(uid) and event.metadata_json["recipient_id"] == other
        reminder = db.scalar(
            select(TaskReminderEvent).where(
                TaskReminderEvent.owner_id == uid, TaskReminderEvent.operation == "cancelled"
            )
        )
        assert reminder.actor_id is None


@pytest.mark.parametrize(
    ("operation", "status"),
    [("corrected", "open"), ("delegated", "open"), ("completed", "done")],
)
def test_history_rejects_unassigned_non_owner_actor(scenario, runtime_engine, operation, status):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = create(client, h).json()
    # The task is not assigned to this member, so none of these histories may name them.
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with pytest.raises(DBAPIError, match="Manual task history"), maker.begin() as db:
        task = db.get(ManualTask, UUID(row["id"]))
        task.revision += 1
        task.updated_at = identity.now_utc()
        if status == "done":
            task.status, task.completed_at = "done", task.updated_at
        else:
            task.title = "Synthetic forged"
        db.flush()
        db.add(
            ManualTaskRevision(
                task_id=task.id,
                revision=task.revision,
                actor_id=UUID(other),
                operation=operation,
                snapshot=document(task),
                created_at=task.updated_at,
            )
        )
    assert call(client, h, row, "read").json()["revision"] == 1


def test_0042_downgrade_clears_delegation_and_reupgrades(scenario, postgres_engine):
    client, h, _, admin, uid = scenario
    _, other = add_member(admin, {"household_shared"})
    mine = create(client, h, assignment="me").json()
    row = delegate(client, h, create(client, h).json(), other).json()
    backend = Path(__file__).resolve().parents[2]

    def migrate(*args):
        result = subprocess.run(
            ["alembic", *args], cwd=backend, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr

    try:
        migrate("downgrade", "0041_recovery_observations")
        with admin() as db:
            assert db.get(ManualTask, UUID(row["id"])).assignee_id is None
            assert db.get(ManualTask, UUID(mine["id"])).assignee_id == uid
            assert list(
                db.scalars(
                    select(ManualTaskRevision.operation)
                    .where(ManualTaskRevision.task_id == UUID(row["id"]))
                    .order_by(ManualTaskRevision.revision)
                )
            ) == ["created", "corrected"]
        with pytest.raises(DBAPIError), postgres_engine.begin() as db:
            db.execute(
                text("UPDATE manual_tasks SET assignee_id=:other,revision=revision+1 WHERE id=:id"),
                {"other": UUID(other), "id": UUID(row["id"])},
            )
    finally:
        migrate("upgrade", "head")
    migrate("check")
    assert delegate(client, h, row, other).status_code == 200


@pytest.mark.parametrize("operation", ["corrected", "delegated", "reopened"])
def test_history_rejects_the_assignee_for_anything_but_closing(scenario, runtime_engine, operation):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = delegate(client, h, create(client, h).json(), other).json()
    maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with pytest.raises(DBAPIError, match="Manual task history"), maker.begin() as db:
        task = db.get(ManualTask, UUID(row["id"]))
        task.revision += 1
        task.updated_at = identity.now_utc()
        task.title = "Synthetic forged"
        db.flush()
        db.add(
            ManualTaskRevision(
                task_id=task.id,
                revision=task.revision,
                actor_id=UUID(other),
                operation=operation,
                snapshot=document(task),
                created_at=task.updated_at,
            )
        )
    assert call(client, h, row, "read").json()["revision"] == row["revision"]


def test_assignee_may_cancel_and_history_names_them(scenario, runtime_engine):
    client, h, _, admin, _uid = scenario
    slug, other = add_member(admin, {"household_shared"})
    row = delegate(client, h, create(client, h).json(), other).json()
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    with client_for(runtime) as recipient:
        done = call(recipient, login(recipient, slug), row, "transition", status="cancelled")
        assert done.status_code == 200, done.text
    items = call(client, h, row, "history").json()["items"]
    assert [(x["operation"], x["actor_id"]) for x in items][-1] == ("cancelled", other)


def test_database_refuses_a_foreign_assignee_on_a_private_task(scenario):
    _, _, _, admin, uid = scenario
    _, other = add_member(admin, {"household_shared"})
    now = identity.now_utc()
    with pytest.raises(DBAPIError, match="ck_manual_task_assignee"), admin.begin() as db:
        db.add(
            ManualTask(
                owner_id=uid,
                scope_key="member_a_private",
                state="active",
                status="open",
                revision=1,
                title="Synthetic private",
                details="Synthetic",
                source_reference="Synthetic source",
                assignee_id=UUID(other),
                created_at=now,
                updated_at=now,
            )
        )


def test_delegation_locks_the_recipient_before_the_task_row(scenario, runtime_engine):
    client, h, _, admin, _ = scenario
    _, other = add_member(admin, {"household_shared"})
    row = create(client, h).json()
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FOR SHARE" in statement or "FOR UPDATE" in statement:
            statements.append(statement)

    event.listen(runtime_engine, "before_cursor_execute", capture)
    try:
        assert delegate(client, h, row, other).status_code == 200
    finally:
        event.remove(runtime_engine, "before_cursor_execute", capture)
    users = [i for i, s in enumerate(statements) if "FROM users" in s]
    tasks = next(
        i for i, s in enumerate(statements) if "FROM manual_tasks" in s and "FOR UPDATE" in s
    )
    # The actor's own user row comes first; the recipient's is read before the task is locked.
    assert len([i for i in users if i < tasks]) >= 2
