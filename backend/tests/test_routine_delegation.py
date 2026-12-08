"""Spec 094: routine-level delegation and the recipient directory. Synthetic members only."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from test_approvals import signin
from test_manual_tasks import call as task_call
from test_manual_tasks import query
from test_routines import BASE, call, clock, create, read  # noqa: F401
from test_task_delegation import member, people  # noqa: F401

from app import routine_worker
from app.manage import set_scope
from app.models import AuditEvent, ManualTask, Routine, TaskReminder, User


def delegate(client, headers, row, target, **changes):
    body = {"scope": row["scope"], "delegate_id": target, **changes}
    return client.post(f"/api/v1/routines/{row['id']}/delegate", headers=headers, json=body)


def events(auth_store, row):
    with auth_store() as db:
        return [
            (e.initiator_id, e.metadata_json["recipient_id"], e.result_status)
            for e in db.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == row["id"], AuditEvent.event_type == "routines.delegate"
                )
            )
        ]


def generate(auth_store, clock, days=0):  # noqa: F811
    clock[0] = BASE + timedelta(days=days, hours=1, minutes=1)
    assert routine_worker.run_once(auth_store)["generated"] == 1


def test_generated_tasks_follow_the_delegate(auth_client, auth_store, people, clock):  # noqa: F811
    h = signin(auth_client)
    row = create(auth_client, h).json()
    assert row["delegate_id"] is None
    row = delegate(auth_client, h, row, people["bob"]).json()
    assert (row["delegate_id"], row["revision"], row["changes"]) == (people["bob"], 2, 1)
    generate(auth_store, clock)
    with member("bob") as (bob, bh):
        task = query(bob, bh).json()["items"][0]
        assert task["assignee_id"] == people["bob"] and task["owner_id"] == people["alice"]
        # Delegation of the work gives no authority over the routine itself.
        assert delegate(bob, bh, row, people["carol"]).status_code == 403
        assert task_call(bob, bh, task, "transition", status="done").status_code == 200
    with auth_store() as db:
        # The reminder stays private to the routine owner.
        assert str(db.scalar(select(TaskReminder)).owner_id) == people["alice"]
    h = signin(auth_client)
    row = delegate(auth_client, h, read(auth_client, h, row), people["alice"]).json()
    assert row["delegate_id"] is None
    generate(auth_store, clock, days=1)
    with auth_store() as db:
        assignees = [str(t.assignee_id) for t in db.scalars(select(ManualTask))]
    assert sorted(assignees) == sorted([people["bob"], people["alice"]])
    assert sorted(events(auth_store, row), key=str) == sorted(
        [
            (people["alice"], people["bob"], "success"),
            (people["alice"], None, "success"),
        ],
        key=str,
    )


def test_history_repeat_correction_and_forget(auth_client, auth_store, people, clock):  # noqa: F811
    h = signin(auth_client)
    row = create(auth_client, h).json()
    row = delegate(auth_client, h, row, people["bob"]).json()
    assert delegate(auth_client, h, row, people["bob"]).json()["revision"] == 2
    assert len(events(auth_store, row)) == 2
    history = call(auth_client, h, row, "history").json()["items"]
    assert [x["snapshot"]["delegate_id"] for x in history] == [None, people["bob"]]
    row = call(auth_client, h, row, "correct", title="Synthetic retitled").json()
    assert row["delegate_id"] == people["bob"]
    row = call(auth_client, h, row, "action", action="forget").json()
    assert row["delegate_id"] is None
    assert delegate(auth_client, h, row, people["bob"]).status_code == 410


def test_deactivated_delegate_stays_until_unassigned(
    auth_client,
    auth_store,
    people,  # noqa: F811
    clock,  # noqa: F811
):
    h = signin(auth_client)
    row = delegate(auth_client, h, create(auth_client, h).json(), people["bob"]).json()
    assert row["delegate_id"] == people["bob"]
    with auth_store.begin() as db:
        db.get(User, UUID(people["bob"])).is_active = False
    generate(auth_store, clock)
    with auth_store() as db:
        assert str(db.scalar(select(ManualTask)).assignee_id) == people["bob"]


@pytest.mark.parametrize("recipient", ["dave", "inactive", "unknown"])
def test_ineligible_recipient_is_refused(
    auth_client,
    auth_store,
    people,  # noqa: F811
    clock,  # noqa: F811
    recipient,
):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    if recipient == "inactive":
        with auth_store.begin() as db:
            db.get(User, UUID(people["bob"])).is_active = False
    target = {"dave": people["dave"], "inactive": people["bob"], "unknown": str(uuid4())}[recipient]
    response = delegate(auth_client, h, row, target)
    assert response.status_code == 409 and response.json() == {"detail": "Access denied"}
    assert read(auth_client, h, row)["revision"] == 1 and events(auth_store, row) == []


def test_private_paused_strict_and_limited(auth_client, auth_store, people, clock):  # noqa: F811
    with auth_store.begin() as db:
        for slug in ["alice", "bob"]:
            set_scope(db, db.get(User, UUID(people[slug])), "member_a_private", True)
    h = signin(auth_client)
    private = create(auth_client, h, scope="member_a_private").json()
    assert delegate(auth_client, h, private, people["bob"]).status_code == 409
    assert delegate(auth_client, h, private, people["alice"]).status_code == 200
    row = create(auth_client, h).json()
    assert delegate(auth_client, {}, row, people["bob"]).status_code == 403
    assert delegate(auth_client, h, row, None).status_code == 422
    assert delegate(auth_client, h, row, people["bob"], expected_revision=1).status_code == 422
    paused = call(auth_client, h, row, "action", action="pause").json()
    assert delegate(auth_client, h, paused, people["bob"]).status_code == 409
    with auth_store() as db:
        assert db.get(Routine, UUID(row["id"])).delegate_id is None


def test_recipient_directory_is_shared_scope_only(auth_client, auth_store, people):  # noqa: F811
    h = signin(auth_client)

    def recipients(scope, headers=h):
        return auth_client.post("/api/v1/tasks/recipients", headers=headers, json={"scope": scope})

    items = recipients("household_shared").json()["items"]
    assert {x["id"] for x in items} == {people["bob"], people["carol"]}
    assert all(set(x) == {"id", "display_name"} for x in items)
    assert recipients("household_shared", {}).status_code == 403
    assert recipients("member_b_private").status_code == 403
    with auth_store.begin() as db:
        set_scope(db, db.get(User, UUID(people["alice"])), "member_a_private", True)
        db.get(User, UUID(people["carol"])).is_active = False
    assert recipients("member_a_private").json()["items"] == []
    assert [x["id"] for x in recipients("household_shared").json()["items"]] == [people["bob"]]
    with member("dave") as (dave, dh):
        denied = dave.post(
            "/api/v1/tasks/recipients", headers=dh, json={"scope": "household_shared"}
        )
        assert denied.status_code == 403
