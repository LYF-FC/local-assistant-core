"""Spec 093: delegation of open shared manual tasks. Synthetic members only."""

from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_approvals import signin
from test_manual_tasks import call, create, query
from test_task_reminders import schedule

from app import identity
from app.main import app
from app.manage import provision, set_scope
from app.models import AuditEvent, ManualTask, TaskReminderEvent, User


@contextmanager
def member(slug):
    with TestClient(
        app, base_url="https://localhost:8443", headers={"Origin": "https://localhost:8443"}
    ) as client:
        yield client, signin(client, slug)


def delegate(client, headers, row, assignee, **changes):
    body = {"scope": row["scope"], "assignee_id": assignee, **changes}
    return client.post(f"/api/v1/tasks/{row['id']}/delegate", headers=headers, json=body)


@pytest.fixture
def people(auth_store):
    with auth_store.begin() as db:
        users = {u.slug: u for u in db.scalars(select(User))}
        set_scope(db, users["bob"], "household_shared", True)
        carol = provision(db, "carol", "Synthetic Carol", SYNTHETIC_PASSWORD, {"household_shared"})
        dave = provision(db, "dave", "Synthetic Dave", SYNTHETIC_PASSWORD, {"member_b_private"})
        return {
            "alice": str(users["alice"].id),
            "bob": str(users["bob"].id),
            "carol": str(carol.id),
            "dave": str(dave.id),
        }


def delegation_events(auth_store, row):
    with auth_store() as db:
        return [
            (e.initiator_id, e.metadata_json["recipient_id"], e.result_status)
            for e in db.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == row["id"], AuditEvent.event_type == "tasks.delegate"
                )
            )
        ]


@pytest.mark.parametrize(
    ("status", "operation"), [("done", "completed"), ("cancelled", "cancelled")]
)
def test_assignee_closes_delegated_task(auth_client, auth_store, people, status, operation):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    scheduled = identity.now_utc() + timedelta(hours=1)
    assert schedule(auth_client, h, row, scheduled).status_code == 200
    row = delegate(auth_client, h, row, people["bob"]).json()
    assert row["assignee_id"] == people["bob"] and row["revision"] == 2 and row["can_edit"]
    with member("bob") as (bob, bh):
        seen = query(bob, bh).json()["items"][0]
        assert seen["assignee_id"] == people["bob"] and not seen["can_edit"]
        for name in ["correct", "forget", "history"]:
            assert call(bob, bh, row, name).status_code == 403
        assert delegate(bob, bh, row, people["bob"]).status_code == 403
        closed = call(bob, bh, row, "transition", status=status)
        assert closed.status_code == 200 and closed.json()["status"] == status
        # Reopening is the owner's decision.
        assert call(bob, bh, closed.json(), "transition", status="open").status_code == 403
    history = call(auth_client, h, row, "history").json()["items"]
    assert [(x["operation"], x["actor_id"]) for x in history] == [
        ("created", people["alice"]),
        ("delegated", people["alice"]),
        (operation, people["bob"]),
    ]
    assert delegation_events(auth_store, row) == [(people["alice"], people["bob"], "success")]
    with auth_store() as db:
        last = db.scalar(select(TaskReminderEvent).where(TaskReminderEvent.revision == 2))
        assert last.operation == "cancelled" and last.actor_id is None
        audit = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "reminders.cancelled"))
        assert audit.initiator_type == "human" and audit.initiator_id == people["bob"]


def test_owner_keeps_authority_redelegation_and_unassign(auth_client, auth_store, people):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    row = delegate(auth_client, h, row, people["bob"]).json()
    row = delegate(auth_client, h, row, people["carol"]).json()
    assert row["assignee_id"] == people["carol"] and row["revision"] == 3
    assert delegate(auth_client, h, row, people["carol"]).json()["revision"] == 3
    with member("bob") as (bob, bh):
        assert call(bob, bh, row, "transition", status="done").status_code == 403
    # A correction that cannot name the delegate leaves the delegation in place.
    row = call(auth_client, h, row, "correct", title="Synthetic retitled").json()
    assert row["assignee_id"] == people["carol"]
    row = delegate(auth_client, h, row, people["alice"]).json()
    assert row["assignee_id"] is None and row["revision"] == 5
    assert delegate(auth_client, h, row, people["alice"]).json()["revision"] == 5
    recipients = [e[1] for e in delegation_events(auth_store, row)]
    assert len(recipients) == 5 and recipients.count(None) == 2
    assert call(auth_client, h, row, "transition", status="done").status_code == 200


def test_owner_may_still_close_a_delegated_task(auth_client, people):
    h = signin(auth_client)
    row = delegate(auth_client, h, create(auth_client, h).json(), people["bob"]).json()
    closed = call(auth_client, h, row, "transition", status="done").json()
    assert closed["status"] == "done" and closed["assignee_id"] == people["bob"]


@pytest.mark.parametrize("recipient", ["dave", "inactive", "unknown"])
def test_ineligible_recipient_is_refused(auth_client, auth_store, people, recipient):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    if recipient == "inactive":
        with auth_store.begin() as db:
            db.get(User, UUID(people["bob"])).is_active = False
    target = {"dave": people["dave"], "inactive": people["bob"], "unknown": str(uuid4())}[recipient]
    response = delegate(auth_client, h, row, target)
    assert response.status_code == 409 and response.json() == {"detail": "Access denied"}
    assert call(auth_client, h, row, "read").json()["revision"] == 1
    assert delegation_events(auth_store, row) == []


def test_private_task_cannot_be_delegated_or_seen(auth_client, auth_store, people):
    with auth_store.begin() as db:
        for slug in ["alice", "bob"]:
            user = db.get(User, UUID(people[slug]))
            set_scope(db, user, "member_a_private", True)
    h = signin(auth_client)
    row = create(auth_client, h, scope="member_a_private").json()
    for slug in ["bob", "dave"]:
        assert delegate(auth_client, h, row, people[slug]).status_code == 409
    with member("bob") as (bob, bh):
        assert call(bob, bh, row, "read").status_code == 404
    with member("dave") as (dave, dh):
        assert call(dave, dh, row, "read").status_code == 403
    # Delegating to self is only ever an unassign, so it stays available.
    assert delegate(auth_client, h, row, people["alice"]).status_code == 200


def test_revoked_assignee_loses_completion_authority(auth_client, auth_store, people):
    h = signin(auth_client)
    row = delegate(auth_client, h, create(auth_client, h).json(), people["bob"]).json()
    with member("bob") as (bob, bh):
        with auth_store.begin() as db:
            set_scope(db, db.get(User, UUID(people["bob"])), "household_shared", False)
        assert call(bob, bh, row, "transition", status="done").status_code == 403


@pytest.mark.parametrize(("state", "code"), [("done", 409), ("cancelled", 409), ("forgotten", 410)])
def test_only_open_tasks_are_delegated(auth_client, people, state, code):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    if state == "forgotten":
        row = call(auth_client, h, row, "forget").json()
    else:
        row = call(auth_client, h, row, "transition", status=state).json()
    assert delegate(auth_client, h, row, people["bob"]).status_code == code


def test_delegate_request_is_strict_and_csrf_bound(auth_client, auth_store, people):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    assert delegate(auth_client, {}, row, people["bob"]).status_code == 403
    assert delegate(auth_client, h, row, "bob").status_code == 422
    assert delegate(auth_client, h, row, None).status_code == 422
    assert delegate(auth_client, h, row, people["bob"], expected_revision=1).status_code == 422
    with auth_store() as db:
        assert db.get(ManualTask, UUID(row["id"])).assignee_id is None


def test_assignee_closing_needs_the_current_revision(auth_client, people):
    h = signin(auth_client)
    row = delegate(auth_client, h, create(auth_client, h).json(), people["bob"]).json()
    with member("bob") as (bob, bh):
        stale = dict(row, revision=row["revision"] - 1)
        assert call(bob, bh, stale, "transition", status="done").status_code == 409
        assert call(bob, bh, row, "transition", status="done").status_code == 200


@pytest.mark.parametrize("who", ["dave", "admin"])
def test_actor_without_the_scope_grant_cannot_delegate_or_close(
    auth_client, auth_store, people, who
):
    h = signin(auth_client)
    row = delegate(auth_client, h, create(auth_client, h).json(), people["bob"]).json()
    with auth_store.begin() as db:
        provision(db, "synthetic-admin", "Synthetic admin", SYNTHETIC_PASSWORD, {"technical_admin"})
    slug = "dave" if who == "dave" else "synthetic-admin"
    with TestClient(
        app, base_url="https://localhost:8443", headers={"Origin": "https://localhost:8443"}
    ) as other:
        oh = signin(other, slug)
        assert delegate(other, oh, row, people["carol"]).status_code == 403
        assert call(other, oh, row, "transition", status="done").status_code == 403
    assert call(auth_client, h, row, "read").json()["assignee_id"] == people["bob"]


def test_body_scope_that_does_not_match_the_task_is_not_found(auth_client, auth_store, people):
    with auth_store.begin() as db:
        set_scope(db, db.get(User, UUID(people["alice"])), "member_a_private", True)
    h = signin(auth_client)
    row = create(auth_client, h).json()
    assert (
        delegate(auth_client, h, dict(row, scope="member_a_private"), people["bob"]).status_code
        == 404
    )
    assert call(auth_client, h, row, "read").json()["assignee_id"] is None
