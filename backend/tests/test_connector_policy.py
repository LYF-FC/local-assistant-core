"""Spec 102: deny-by-default connector permissions and the external send gate.

``StubChannel`` and ``StubDestination`` stand in for external connectors. They are not subclasses
of any built-in synthetic adapter, and they record every call made to them.
"""

from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, func, select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_filing import clock, filed, plan_ready, rows
from test_notifications import delivered_reminder

from app import filing, filing_worker, identity, notification_worker, policy
from app import notifications as notes
from app.manage import provision
from app.models import (
    Approval,
    AuditEvent,
    ConnectorPolicy,
    NotificationDelivery,
    Scope,
    User,
    UserScope,
)

__all__ = ["clock"]

CLASSES = ("read", "propose", "write", "external_send")


class StubChannel:
    connector = "synthetic_stub"

    def __init__(self, outcome=notes.Outcome.ACCEPTED):
        self.calls = []
        self.outcome = outcome

    def send(self, key, recipient):
        self.calls.append(("send", key, recipient))
        return self.outcome

    def lookup(self, key):
        self.calls.append(("lookup", key))
        return notes.Lookup.DELIVERED


class StubDestination:
    connector = "synthetic_stub"

    def __init__(self):
        self.calls = []

    def put(self, key, path, sha256, size):
        self.calls.append(("put", key, path, sha256, size))
        return filing.Outcome.ACCEPTED

    def lookup(self, key):
        self.calls.append(("lookup", key))
        return filing.Lookup.FILED


def change(client, h, operation, action_class="external_send", connector="synthetic_stub"):
    return client.post(
        f"/api/v1/policy/{operation}",
        headers=h,
        json={"connector": connector, "action_class": action_class},
    )


STORE = []


@pytest.fixture(autouse=True)
def bound_store(auth_store):
    """Lets ``grant`` reach an administrator without every test passing the store."""
    STORE[:] = [auth_store]
    yield
    STORE.clear()


ADMIN_PASSWORD = "administrator-synthetic-password-0123"


def admin_login(client, store):
    """Sign in a synthetic administrator (a member of technical_admin); returns their headers."""
    with store.begin() as db:
        if db.scalar(select(User.id).where(User.slug == "root")) is None:
            provision(db, "root", "Synthetic Root", ADMIN_PASSWORD, {"technical_admin"})
    client.cookies.clear()
    login = client.post("/api/v1/auth/login", json={"slug": "root", "password": ADMIN_PASSWORD})
    assert login.status_code == 200
    return {"X-CSRF-Token": login.json()["csrf_token"]}


def as_admin(client, store, call):
    """Run ``call(headers)`` as the administrator, then give the browser session back."""
    saved = list(client.cookies.jar)
    try:
        return call(admin_login(client, store))
    finally:
        client.cookies.clear()
        for cookie in saved:
            client.cookies.jar.set_cookie(cookie)


def designate(client, store, slug="alice", connector="synthetic_stub"):
    """An administrator grants external_send to the person (the only way it can be granted)."""
    who = person(store, slug)
    response = as_admin(
        client,
        store,
        lambda a: client.post(
            "/api/v1/policy/grant",
            headers=a,
            json={
                "connector": connector,
                "action_class": "external_send",
                "person_id": str(who),
            },
        ),
    )
    assert response.status_code == 200, response.json()
    return response.json()


def grant(client, h, action_class="external_send", connector="synthetic_stub"):
    if action_class == "external_send":
        return designate(client, STORE[0], "alice", connector)
    response = change(client, h, "grant", action_class, connector)
    assert response.status_code == 200, response.json()
    return response.json()


def person(store, slug="alice"):
    with store() as db:
        return db.scalar(select(User.id).where(User.slug == slug))


def check(store, person_id, connector, action_class):
    with store.begin() as db:
        return policy.evaluate(db, person_id, connector, action_class)


def send_approvals(store):
    with store() as db:
        return list(
            db.scalars(
                select(Approval)
                .where(Approval.action_type == policy.APPROVAL_ACTION)
                .order_by(Approval.requested_at, Approval.id)
            )
        )


def decide(client, h, record, decision="approve", expect=200):
    response = client.post(
        f"/api/v1/approvals/{record.id}/decide",
        headers=h,
        json={
            "decision": decision,
            "payload_hash": record.payload_hash,
            "policy_version": record.policy_version,
        },
    )
    assert response.status_code == expect, response.json()


def events(store, name):
    with store() as db:
        return list(db.scalars(select(AuditEvent).where(AuditEvent.event_type == name)))


def policy_rows(store):
    with store() as db:
        return [
            (row.action_class, row.granted_at, row.revoked_at)
            for row in db.scalars(select(ConnectorPolicy).order_by(ConnectorPolicy.action_class))
        ]


def delivery(store):
    with store() as db:
        return db.scalar(select(NotificationDelivery))


def ready(client, store, clock):
    h = signin(client)
    delivered_reminder(client, store, clock, h)
    return h


def run(channel, store):
    return notification_worker.run_once(channel, store)


def test_an_empty_policy_denies_every_action_class_and_records_each_answer(auth_store):
    alice = person(auth_store)
    for action_class in (*CLASSES, "delete"):
        assert check(auth_store, alice, "synthetic_stub", action_class) is False
    denied = events(auth_store, "approvals.policy_deny")
    assert sorted(e.metadata_json["action_class"] for e in denied) == sorted((*CLASSES, "delete"))
    assert {e.result_status for e in denied} == {"denied"}


def test_person_connector_and_action_class_are_independent(auth_client, auth_store):
    with auth_store.begin() as db:
        provision(db, "second", "Second", "another-synthetic-password-0123", {"household_shared"})
    h = signin(auth_client)
    grant(auth_client, h, "read")
    alice, other = person(auth_store), person(auth_store, "second")
    assert check(auth_store, alice, "synthetic_stub", "read") is True
    assert check(auth_store, other, "synthetic_stub", "read") is False
    assert check(auth_store, alice, "other_stub", "read") is False
    for action_class in ("propose", "write", "external_send"):
        assert check(auth_store, alice, "synthetic_stub", action_class) is False
    assert check(auth_store, uuid4(), "synthetic_stub", "read") is False


def test_grant_and_revoke_are_audited_and_revocation_is_immediate(auth_client, auth_store):
    h = signin(auth_client)
    first = grant(auth_client, h)
    alice = person(auth_store)
    assert check(auth_store, alice, "synthetic_stub", "external_send") is True
    revoked = change(auth_client, h, "revoke")
    assert revoked.status_code == 200 and revoked.json()["revoked_at"]
    assert check(auth_store, alice, "synthetic_stub", "external_send") is False
    assert events(auth_store, "approvals.policy_not_found") == []
    assert change(auth_client, h, "revoke").status_code == 404
    (missing,) = events(auth_store, "approvals.policy_not_found")
    assert (missing.initiator_id, missing.result_status) == (str(alice), "denied")
    assert grant(auth_client, h)["id"] == first["id"]
    assert check(auth_store, alice, "synthetic_stub", "external_send") is True
    with auth_store() as db:
        assert db.scalar(select(func.count()).select_from(ConnectorPolicy)) == 1
    assert len(events(auth_store, "approvals.policy_grant")) == 2
    (event,) = events(auth_store, "approvals.policy_revoke")
    assert event.initiator_id == str(alice)
    assert event.metadata_json == {
        "connector": "synthetic_stub",
        "action_class": "external_send",
        "person_id": str(alice),
    }
    assert len(events(auth_store, "approvals.policy_allow")) == 2


def test_permissions_are_private_to_their_person(auth_client, auth_store):
    password = "another-synthetic-password-0123"
    with auth_store.begin() as db:
        provision(db, "second", "Second", password, {"household_shared"})
    grant(auth_client, signin(auth_client))
    auth_client.cookies.clear()
    login = auth_client.post("/api/v1/auth/login", json={"slug": "second", "password": password})
    h = {"X-CSRF-Token": login.json()["csrf_token"]}
    assert auth_client.post("/api/v1/policy/query", headers=h, json={}).json()["items"] == []
    assert change(auth_client, h, "revoke").status_code == 404
    assert check(auth_store, person(auth_store), "synthetic_stub", "external_send") is True


def test_the_listing_is_bounded_and_paged(auth_client):
    h = signin(auth_client)
    for number in range(policy.PAGE + 1):
        grant(auth_client, h, "read", f"stub-{number}")
    first = auth_client.post("/api/v1/policy/query", headers=h, json={}).json()
    assert len(first["items"]) == policy.PAGE and first["next_cursor"]
    rest = auth_client.post(
        "/api/v1/policy/query", headers=h, json={"after": first["next_cursor"]}
    ).json()
    assert len(rest["items"]) == 1 and rest["next_cursor"] is None


def test_a_refused_change_writes_nothing(auth_client, auth_store):
    body = {"connector": "synthetic_stub", "action_class": "external_send"}
    assert auth_client.post("/api/v1/policy/grant", json=body).status_code == 401
    h = signin(auth_client)
    for operation in ("grant", "revoke"):
        bad = change(auth_client, {"X-CSRF-Token": "wrong"}, operation)
        assert bad.status_code == 403
    for extra in (
        {**body, "action_class": "delete"},
        {**body, "connector": "Not A Name"},
        {**body, "person_id": "not-a-uuid"},
    ):
        assert auth_client.post("/api/v1/policy/grant", headers=h, json=extra).status_code == 422
    with auth_store() as db:
        assert db.scalar(select(func.count()).select_from(ConnectorPolicy)) == 0


@pytest.mark.parametrize("operation", ["query", "grant", "revoke"])
def test_every_route_refuses_a_missing_session_or_bad_csrf_token(
    auth_client, auth_store, operation
):
    h = signin(auth_client)
    grant(auth_client, h, "read")
    before = policy_rows(auth_store)
    # A grant of a new class and a revoke of the held one would each change a row if accepted.
    action_class = "read" if operation == "revoke" else "write"
    body = {"connector": "synthetic_stub", "action_class": action_class}
    if operation == "query":
        body = {}

    def post(headers):
        return auth_client.post(f"/api/v1/policy/{operation}", headers=headers, json=body)

    for headers in ({"X-CSRF-Token": "wrong"}, {}):
        refused = post(headers)
        assert refused.status_code == 403 and refused.json() == {"detail": "Access denied"}
    auth_client.cookies.clear()
    for headers in (h, {}):
        refused = post(headers)
        assert refused.status_code == 401 and refused.json() == {"detail": "Access denied"}
    assert policy_rows(auth_store) == before
    assert len(events(auth_store, "approvals.policy_grant")) == 1
    assert events(auth_store, "approvals.policy_revoke") == []
    assert events(auth_store, "approvals.policy_query") == []


@contextmanager
def audit_failing(event_type):
    """Make the insert of exactly this audit event fail, as an unavailable audit store would."""
    failed = []

    def refuse(mapper, connection, target):
        if target.event_type == event_type:
            failed.append(target)
            raise SQLAlchemyError("synthetic audit failure")

    event.listen(AuditEvent, "before_insert", refuse)
    try:
        yield failed
    finally:
        event.remove(AuditEvent, "before_insert", refuse)


def grant_as_admin(client, headers, person_id=None, action_class="external_send"):
    body = {"connector": "synthetic_stub", "action_class": action_class}
    if person_id:
        body["person_id"] = str(person_id)
    return client.post("/api/v1/policy/grant", headers=headers, json=body)


@pytest.mark.parametrize("revoked_first", [False, True])
def test_a_grant_that_cannot_be_audited_grants_nothing(auth_client, auth_store, revoked_first):
    h = signin(auth_client)
    if revoked_first:
        grant(auth_client, h)
        assert change(auth_client, h, "revoke").status_code == 200
    before = policy_rows(auth_store)
    admin = admin_login(auth_client, auth_store)
    with audit_failing("approvals.policy_grant") as failed:
        refused = grant_as_admin(auth_client, admin, person(auth_store))
    assert refused.status_code == 503 and len(failed) == 1
    assert policy_rows(auth_store) == before
    assert check(auth_store, person(auth_store), "synthetic_stub", "external_send") is False


def test_a_refusal_that_cannot_be_audited_is_still_a_refusal(auth_client, auth_store):
    h = signin(auth_client)
    with audit_failing("approvals.policy_admin_denied") as failed:
        refused = change(auth_client, h, "grant")
    assert refused.status_code == 503 and len(failed) == 1
    assert policy_rows(auth_store) == []


def test_a_revoke_or_query_that_cannot_be_audited_is_not_released(auth_client, auth_store):
    h = signin(auth_client)
    grant(auth_client, h)
    before = policy_rows(auth_store)
    with audit_failing("approvals.policy_revoke") as failed:
        assert change(auth_client, h, "revoke").status_code == 503
    assert len(failed) == 1 and policy_rows(auth_store) == before
    with audit_failing("approvals.policy_query") as failed:
        refused = auth_client.post("/api/v1/policy/query", headers=h, json={})
    assert len(failed) == 1 and refused.status_code == 503 and "items" not in refused.json()


def test_without_permission_the_stub_is_never_called(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    for action_class in ("read", "propose", "write"):
        grant(auth_client, h, action_class)
    grant(auth_client, h, "external_send", "other_stub")
    stub = StubChannel()
    assert run(stub, auth_store)["denied"] == 1
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and send_approvals(auth_store) == []
    row = delivery(auth_store)
    assert (row.state, row.attempts, row.revision) == ("pending", 0, 1)


def test_an_unnamed_adapter_is_denied_even_with_a_grant(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)

    class Unnamed(StubChannel):
        connector = None

    stub = Unnamed()
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == []


def test_permission_alone_requests_one_approval_and_sends_nothing(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    assert run(stub, auth_store)["denied"] == 1
    assert run(stub, auth_store)["denied"] == 1
    (record,) = send_approvals(auth_store)
    assert stub.calls == [] and record.status == "pending"
    assert record.request_payload["connector"] == "synthetic_stub"
    assert set(record.request_payload) == {"connector", "subject"}


def test_an_approved_send_calls_the_stub_exactly_once(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    (record,) = send_approvals(auth_store)
    decide(auth_client, h, record)
    assert run(stub, auth_store)["delivered"] == 1
    assert run(stub, auth_store)["checked"] == 0
    assert [call[0] for call in stub.calls] == ["send"]
    (used,) = send_approvals(auth_store)
    assert used.status == "consumed" and used.consumed_at
    (consumed,) = events(auth_store, "approval.consumed")
    assert consumed.initiator_type == "system" and consumed.approval_id == used.id


def test_revocation_after_approval_stops_the_send(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert change(auth_client, h, "revoke").status_code == 200
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and send_approvals(auth_store)[0].status == "approved"


def test_each_retry_needs_a_new_approval(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel(notes.Outcome.TRANSIENT)
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert run(stub, auth_store)["retried"] == 1
    clock["now"] += notes.BACKOFF[0]
    h = signin(auth_client)
    assert run(stub, auth_store)["denied"] == 1
    assert len(stub.calls) == 1
    assert sorted(r.status for r in send_approvals(auth_store)) == ["consumed", "pending"]


def test_a_rejected_request_is_not_offered_again(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0], "reject")
    clock["now"] += timedelta(hours=2)
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and len(send_approvals(auth_store)) == 1


def test_an_expired_approval_authorizes_nothing(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    clock["now"] += policy.APPROVAL_LIFETIME
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and len(send_approvals(auth_store)) == 2


def second_member(client, store):
    password = "another-synthetic-password-0123"
    with store.begin() as db:
        provision(db, "second", "Second", password, {"household_shared"})
    client.cookies.clear()
    login = client.post("/api/v1/auth/login", json={"slug": "second", "password": password})
    return {"X-CSRF-Token": login.json()["csrf_token"]}


def restore(client, saved):
    client.cookies.clear()
    for cookie in saved:
        client.cookies.jar.set_cookie(cookie)


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_another_member_can_neither_authorize_veto_nor_hold_the_send(
    auth_client, auth_store, clock, decision
):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    (pending,) = send_approvals(auth_store)
    saved = list(auth_client.cookies.jar)
    other = second_member(auth_client, auth_store)
    decide(auth_client, other, pending, decision, expect=403)
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == []
    (record,) = send_approvals(auth_store)
    assert (record.status, record.approved_by, record.resolved_at) == ("pending", None, None)
    # Nothing was held or vetoed: the sender still approves the same request, and it sends once.
    restore(auth_client, saved)
    decide(auth_client, h, record)
    assert run(stub, auth_store)["delivered"] == 1
    assert [call[0] for call in stub.calls] == ["send"]
    assert [e.result_status for e in events(auth_store, "approval.owner_denied")] == ["denied"]


def test_a_same_scope_member_cannot_consume_or_cancel_the_send_approval(
    auth_client, auth_store, clock
):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    (record,) = send_approvals(auth_store)
    other = second_member(auth_client, auth_store)
    for operation in ("consume", "cancel"):
        refused = auth_client.post(
            f"/api/v1/approvals/{record.id}/{operation}",
            headers=other,
            json={"payload_hash": record.payload_hash, "policy_version": record.policy_version},
        )
        assert refused.status_code == 403
    assert send_approvals(auth_store)[0].status == "approved"


def test_an_unrelated_person_outside_the_scope_cannot_decide_the_send(
    auth_client, auth_store, clock
):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    (record,) = send_approvals(auth_store)
    auth_client.cookies.clear()
    bob = signin(auth_client, "bob")  # no household_shared membership
    for decision in ("approve", "reject"):
        response = auth_client.post(
            f"/api/v1/approvals/{record.id}/decide",
            headers=bob,
            json={
                "decision": decision,
                "payload_hash": record.payload_hash,
                "policy_version": record.policy_version,
            },
        )
        assert response.status_code == 404
    assert send_approvals(auth_store)[0].status == "pending"


def test_an_administrator_cannot_decide_someone_elses_send(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    (record,) = send_approvals(auth_store)
    saved = list(auth_client.cookies.jar)
    admin = admin_login(auth_client, auth_store)
    with auth_store.begin() as db:  # an administrator who also shares the scope
        shared = db.scalar(select(Scope).where(Scope.key == "household_shared"))
        db.add(UserScope(user_id=person(auth_store, "root"), scope_id=shared.id))
    decide(auth_client, admin, record, expect=403)
    decide(auth_client, admin, record, "reject", expect=403)
    assert send_approvals(auth_store)[0].status == "pending" and stub.calls == []
    restore(auth_client, saved)


def test_a_rejection_by_the_sender_blocks_that_effect(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0], "reject")
    assert run(stub, auth_store)["denied"] == 1
    clock["now"] += timedelta(hours=2)
    assert run(stub, auth_store)["denied"] == 1
    (record,) = send_approvals(auth_store)
    assert stub.calls == [] and record.status == "rejected" and record.consumed_at is None
    assert (delivery(auth_store).state, delivery(auth_store).attempts) == ("pending", 0)


def test_an_approval_recorded_by_someone_else_is_not_honoured(auth_client, auth_store, clock):
    """Even a stored `approved` row whose approver is not the sender authorizes nothing."""
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    run(stub, auth_store)
    with auth_store.begin() as db:
        record = db.scalar(select(Approval).where(Approval.action_type == policy.APPROVAL_ACTION))
        record.status, record.approved_by = "approved", person(auth_store, "bob")
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and send_approvals(auth_store)[0].status == "approved"


# Administrator-only grants (revision of spec 102 after the owner decision of 11 December 2026).
def test_an_ordinary_user_cannot_grant_external_send_to_themselves_or_anyone(
    auth_client, auth_store
):
    h = signin(auth_client)
    alice, bob = person(auth_store), person(auth_store, "bob")
    for target in (None, alice, bob):
        refused = grant_as_admin(auth_client, h, target)
        assert refused.status_code == 403 and refused.json() == {"detail": "Access denied"}
    assert policy_rows(auth_store) == []
    assert len(events(auth_store, "approvals.policy_admin_denied")) == 3
    assert events(auth_store, "approvals.policy_grant") == []
    assert check(auth_store, alice, "synthetic_stub", "external_send") is False


def test_an_ordinary_user_cannot_revoke_someone_elses_send_permission(auth_client, auth_store):
    designate(auth_client, auth_store, "bob")
    h = signin(auth_client)
    bob = person(auth_store, "bob")
    body = {"connector": "synthetic_stub", "action_class": "external_send", "person_id": str(bob)}
    assert auth_client.post("/api/v1/policy/revoke", headers=h, json=body).status_code == 403
    assert check(auth_store, bob, "synthetic_stub", "external_send") is True


def test_an_administrator_grants_and_revokes_external_send_for_a_designated_sender(
    auth_client, auth_store
):
    alice = person(auth_store)
    row = designate(auth_client, auth_store)
    assert row["connector"] == "synthetic_stub" and row["revoked_at"] is None
    assert check(auth_store, alice, "synthetic_stub", "external_send") is True
    (granted,) = events(auth_store, "approvals.policy_grant")
    assert granted.initiator_id == str(person(auth_store, "root"))
    assert granted.metadata_json["person_id"] == str(alice)
    admin = admin_login(auth_client, auth_store)
    body = {"connector": "synthetic_stub", "action_class": "external_send", "person_id": str(alice)}
    assert auth_client.post("/api/v1/policy/revoke", headers=admin, json=body).status_code == 200
    assert check(auth_store, alice, "synthetic_stub", "external_send") is False
    (revoked,) = events(auth_store, "approvals.policy_revoke")
    assert revoked.initiator_id == str(person(auth_store, "root"))
    # The person sees their own rows, and can always take back their own permission.
    auth_client.cookies.clear()
    h = signin(auth_client)
    assert auth_client.post("/api/v1/policy/query", headers=h, json={}).json()["items"]


def test_an_administrator_may_designate_themselves(auth_client, auth_store):
    admin = admin_login(auth_client, auth_store)
    root = person(auth_store, "root")
    assert grant_as_admin(auth_client, admin, root).status_code == 200
    assert grant_as_admin(auth_client, admin).status_code == 200  # same person, no person_id
    assert check(auth_store, root, "synthetic_stub", "external_send") is True


def test_an_administrator_cannot_name_another_person_for_other_action_classes(
    auth_client, auth_store
):
    admin = admin_login(auth_client, auth_store)
    for action_class in ("read", "propose", "write"):
        refused = grant_as_admin(auth_client, admin, person(auth_store), action_class=action_class)
        assert refused.status_code == 403
    assert policy_rows(auth_store) == []
    # Their own, as before.
    assert grant_as_admin(auth_client, admin, action_class="read").status_code == 200


def test_the_designated_person_must_exist_and_be_active(auth_client, auth_store):
    admin = admin_login(auth_client, auth_store)
    assert grant_as_admin(auth_client, admin, uuid4()).status_code == 404
    with auth_store.begin() as db:
        db.scalar(select(User).where(User.slug == "bob")).is_active = False
    assert grant_as_admin(auth_client, admin, person(auth_store, "bob")).status_code == 404
    assert policy_rows(auth_store) == []
    assert len(events(auth_store, "approvals.policy_not_found")) == 2


def test_administrator_authority_is_current_not_remembered(auth_client, auth_store):
    admin = admin_login(auth_client, auth_store)
    with auth_store.begin() as db:  # the scope is removed while the session is still open
        root = db.scalar(select(User).where(User.slug == "root"))
        db.execute(delete(UserScope).where(UserScope.user_id == root.id))
    assert grant_as_admin(auth_client, admin, person(auth_store)).status_code == 403
    assert policy_rows(auth_store) == []
    with auth_store.begin() as db:  # an inactive administrator is not one either
        scope = db.scalar(select(Scope).where(Scope.key == "technical_admin"))
        root = db.scalar(select(User).where(User.slug == "root"))
        db.add(UserScope(user_id=root.id, scope_id=scope.id))
    assert grant_as_admin(auth_client, admin, person(auth_store)).status_code == 200


def test_the_sender_still_needs_a_fresh_approval_after_an_administrator_grant(
    auth_client, auth_store, clock
):
    h = ready(auth_client, auth_store, clock)
    designate(auth_client, auth_store)
    stub = StubChannel()
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and len(send_approvals(auth_store)) == 1
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert run(stub, auth_store)["delivered"] == 1
    assert run(stub, auth_store)["checked"] == 0
    assert [call[0] for call in stub.calls] == ["send"]
    assert send_approvals(auth_store)[0].status == "consumed"


def test_an_administrator_revoking_after_approval_stops_the_send(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    designate(auth_client, auth_store)
    stub = StubChannel()
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    admin = admin_login(auth_client, auth_store)
    body = {
        "connector": "synthetic_stub",
        "action_class": "external_send",
        "person_id": str(person(auth_store)),
    }
    assert auth_client.post("/api/v1/policy/revoke", headers=admin, json=body).status_code == 200
    assert run(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and send_approvals(auth_store)[0].status == "approved"


# The claim's audit inserts, in the order the gate writes them.
@pytest.mark.parametrize(
    "event_type,approved",
    [
        ("approvals.policy_allow", True),
        ("approval.consumed", True),
        ("approval.created", False),
    ],
)
def test_an_unaudited_send_claim_rolls_back(auth_client, auth_store, clock, event_type, approved):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel()
    if approved:
        run(stub, auth_store)
        decide(auth_client, h, send_approvals(auth_store)[0])
    else:
        # Enqueue the delivery with a denied pass, so only the claim can meet the failure.
        change(auth_client, h, "revoke")
        run(stub, auth_store)
        grant(auth_client, h)
    row = delivery(auth_store)
    before = (row.state, row.attempts, row.revision, row.attempt_started_at)
    with audit_failing(event_type) as failed:
        result = run(stub, auth_store)
    assert len(failed) == 1 and result["errors"] == 1 and result["delivered"] == 0
    assert stub.calls == []
    row = delivery(auth_store)
    assert (row.state, row.attempts, row.revision, row.attempt_started_at) == before
    records = send_approvals(auth_store)
    assert [(r.status, r.consumed_at) for r in records] == (
        [("approved", None)] if approved else []
    )
    assert events(auth_store, "approval.consumed") == []


@pytest.mark.parametrize("event_type", ["approvals.policy_allow", "approval.consumed"])
def test_an_unaudited_filing_claim_rolls_back(auth_client, auth_store, clock, event_type):
    h = signin(auth_client)
    doc, receipt, _ = plan_ready(auth_client, h)
    filed(auth_client, h, doc, receipt)
    grant(auth_client, h)
    stub = StubDestination()
    filing_worker.run_once(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    with audit_failing(event_type) as failed:
        result = filing_worker.run_once(stub, auth_store)
    assert len(failed) == 1 and result["errors"] == 1 and result["filed"] == 0
    assert stub.calls == []
    (row,) = rows(auth_store)
    assert (row.state, row.attempts, row.authorization_consumed_at) == ("pending", 0, None)
    (record,) = send_approvals(auth_store)
    assert (record.status, record.consumed_at) == ("approved", None)


def test_an_unaudited_lookup_is_not_made(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    grant(auth_client, h, "read")
    stub = StubChannel(notes.Outcome.TIMEOUT)
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert run(stub, auth_store)["unknown"] == 1
    clock["now"] += notes.RECONCILE_INTERVAL
    with audit_failing("approvals.policy_allow") as failed:
        assert run(stub, auth_store)["errors"] == 1
    assert len(failed) == 1 and [call[0] for call in stub.calls] == ["send"]


def test_an_approval_does_not_cover_a_different_effect_or_connector(auth_client, auth_store, clock):
    h = signin(auth_client)
    grant(auth_client, h)
    grant(auth_client, h, "external_send", "other_stub")

    def authorize(connector, effect):
        with auth_store.begin() as db:
            owner = db.scalar(select(User).where(User.slug == "alice"))
            return policy.authorize_send(db, owner, "household_shared", connector, effect)

    assert authorize("synthetic_stub", ["one", "recipient"]) is False
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert authorize("synthetic_stub", ["one", "someone-else"]) is False
    assert authorize("other_stub", ["one", "recipient"]) is False
    assert authorize("synthetic_stub", ["one", "recipient"]) is True
    assert authorize("synthetic_stub", ["one", "recipient"]) is False


def test_the_approval_api_cannot_create_or_consume_a_send_approval(auth_client, auth_store):
    h = signin(auth_client)
    grant(auth_client, h)
    forged = auth_client.post(
        "/api/v1/approvals",
        headers=h,
        json={"scope": "household_shared", "action_type": policy.APPROVAL_ACTION, "payload": {}},
    )
    assert forged.status_code == 422
    with auth_store.begin() as db:
        owner = db.scalar(select(User).where(User.slug == "alice"))
        policy.authorize_send(db, owner, "household_shared", "synthetic_stub", ["one"])
    (record,) = send_approvals(auth_store)
    decide(auth_client, h, record)
    used = auth_client.post(
        f"/api/v1/approvals/{record.id}/consume",
        headers=h,
        json={"payload_hash": record.payload_hash, "policy_version": record.policy_version},
    )
    assert used.status_code == 409 and send_approvals(auth_store)[0].status == "approved"


def test_a_lookup_needs_the_read_permission(auth_client, auth_store, clock):
    h = ready(auth_client, auth_store, clock)
    grant(auth_client, h)
    stub = StubChannel(notes.Outcome.TIMEOUT)
    run(stub, auth_store)
    decide(auth_client, h, send_approvals(auth_store)[0])
    assert run(stub, auth_store)["unknown"] == 1
    clock["now"] += notes.RECONCILE_INTERVAL
    assert run(stub, auth_store)["denied"] == 1
    assert [call[0] for call in stub.calls] == ["send"]
    grant(auth_client, signin(auth_client), "read")
    assert run(stub, auth_store)["delivered"] == 1
    assert [call[0] for call in stub.calls] == ["send", "lookup"]


def test_the_filing_worker_applies_the_same_gate(auth_client, auth_store, clock):
    h = signin(auth_client)
    doc, receipt, _ = plan_ready(auth_client, h)
    filed(auth_client, h, doc, receipt)
    stub = StubDestination()
    assert filing_worker.run_once(stub, auth_store)["denied"] == 1
    assert stub.calls == [] and send_approvals(auth_store) == []
    (row,) = rows(auth_store)
    assert (row.state, row.attempts, row.authorization_consumed_at) == ("pending", 0, None)

    grant(auth_client, h)
    assert filing_worker.run_once(stub, auth_store)["denied"] == 1
    (record,) = send_approvals(auth_store)
    assert stub.calls == [] and record.scope_key == doc["scope"]
    decide(auth_client, h, record)
    assert filing_worker.run_once(stub, auth_store)["filed"] == 1
    assert filing_worker.run_once(stub, auth_store)["checked"] == 0
    assert [call[0] for call in stub.calls] == ["put"]


def timed_out_filing(client, store, clock):
    """An approved external put that timed out, now due for its lookup; no ``read`` permission yet."""

    class TimingOut(StubDestination):
        def put(self, key, path, sha256, size):
            super().put(key, path, sha256, size)
            return filing.Outcome.TIMEOUT

    h = signin(client)
    doc, receipt, _ = plan_ready(client, h)
    filed(client, h, doc, receipt)
    grant(client, h)
    stub = TimingOut()
    filing_worker.run_once(stub, store)
    decide(client, h, send_approvals(store)[0])
    assert filing_worker.run_once(stub, store)["unknown"] == 1
    clock["now"] += filing.RECONCILE_INTERVAL
    return signin(client), doc, stub


def filing_snapshot(store):
    (row,) = rows(store)
    return (row.state, row.attempts, row.revision, row.next_attempt_at)


def set_scopes(store, slug, keys):
    """Replace the person's scope memberships; returns the previous ones."""
    with store.begin() as db:
        user = db.scalar(select(User).where(User.slug == slug))
        before = set(identity.memberships(db, user))
        db.execute(delete(UserScope).where(UserScope.user_id == user.id))
        for scope in db.scalars(select(Scope).where(Scope.key.in_(keys))):
            db.add(UserScope(user_id=user.id, scope_id=scope.id))
    return before


def test_a_filing_lookup_needs_the_read_permission(auth_client, auth_store, clock):
    h, _, stub = timed_out_filing(auth_client, auth_store, clock)
    before = filing_snapshot(auth_store)
    assert filing_worker.run_once(stub, auth_store)["denied"] == 1
    assert [call[0] for call in stub.calls] == ["put"]
    assert filing_snapshot(auth_store) == before and before[0] == "unknown"

    grant(auth_client, h, "read")
    assert filing_worker.run_once(stub, auth_store)["filed"] == 1
    assert filing_worker.run_once(stub, auth_store)["checked"] == 0
    assert [call[0] for call in stub.calls] == ["put", "lookup"]


def test_a_revoked_scope_stops_the_filing_lookup(auth_client, auth_store, clock):
    h, doc, stub = timed_out_filing(auth_client, auth_store, clock)
    grant(auth_client, h, "read")
    before = filing_snapshot(auth_store)
    held = set_scopes(auth_store, "alice", set())
    assert doc["scope"] in held
    assert filing_worker.run_once(stub, auth_store)["denied"] == 1
    assert [call[0] for call in stub.calls] == ["put"]
    assert filing_snapshot(auth_store) == before

    set_scopes(auth_store, "alice", held)
    assert filing_worker.run_once(stub, auth_store)["filed"] == 1
    assert [call[0] for call in stub.calls] == ["put", "lookup"]


def test_an_unaudited_filing_lookup_is_not_made(auth_client, auth_store, clock):
    h, _, stub = timed_out_filing(auth_client, auth_store, clock)
    grant(auth_client, h, "read")
    before = filing_snapshot(auth_store)
    with audit_failing("approvals.policy_allow") as failed:
        result = filing_worker.run_once(stub, auth_store)
    assert len(failed) == 1 and result["errors"] == 1 and result["filed"] == 0
    assert [call[0] for call in stub.calls] == ["put"]
    assert filing_snapshot(auth_store) == before


def test_an_external_connector_cannot_use_the_local_folder_kind(auth_store):
    class Folderish(StubDestination):
        kind = filing.LOCAL_FOLDER

    stub = Folderish()
    with pytest.raises(ValueError, match="external connector"):
        filing_worker.run_once(stub, auth_store)
    assert stub.calls == []


def test_only_the_built_in_synthetic_adapters_are_ungoverned():
    assert policy.governed(notes.SyntheticChannel()) is None
    assert policy.governed(filing.SyntheticDestination()) is None
    assert policy.governed(StubChannel()) == "synthetic_stub"
    assert policy.governed(object()) == ""
