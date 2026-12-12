"""Deny-by-default connector permissions and the external send gate (spec 102).

A permission is (person, connector, action class). No active row means deny, and ``evaluate`` is
the only place that answers. A connector is external unless it is one of the built-in synthetic
adapters, which have no outbound effect. An external send additionally needs a single-use approval
by the person for that exact effect. No real connector exists.
"""

import re
from datetime import timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import approvals, filing, folder_destination, identity, notifications
from app.config import settings
from app.models import Approval, AuditEvent, ConnectorPolicy, User

ActionClass = Literal["read", "propose", "write", "external_send"]
NAME = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
APPROVAL_ACTION = approvals.SEND_ACTION
APPROVAL_LIFETIME = timedelta(hours=1)
PAGE = 25
INTERNAL_ADAPTERS = (
    notifications.SyntheticChannel,
    filing.SyntheticDestination,
    folder_destination.FolderDestination,
)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connector: str = Field(pattern=f"^{NAME.pattern}$")
    action_class: ActionClass
    # The designated person. Absent means the signed-in person. Naming someone else is only
    # possible for ``external_send``, and only for an administrator.
    person_id: UUID | None = None


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    after: UUID | None = None


def governed(adapter) -> str | None:
    """None for a built-in synthetic adapter; otherwise the external connector's name.

    An external adapter without a valid name yields "", which no permission can match.
    """
    if isinstance(adapter, INTERNAL_ADAPTERS):
        return None
    name = getattr(adapter, "connector", None)
    return name if isinstance(name, str) and NAME.fullmatch(name) else ""


def system_event(db: Session, name, result, *, scope, entity_type, entity, metadata, approval=None):
    db.add(
        AuditEvent(
            environment=settings.env,
            initiator_type="system",
            initiator_id="connector_gate",
            scope_key=scope,
            event_type=name,
            entity_type=entity_type,
            entity_id=entity,
            approval_id=approval,
            result_status=result,
            source_context={},
            metadata_json=metadata,
        )
    )
    db.flush()  # An audit failure aborts the enclosing claim: nothing is sent.


def active(person_id, connector, action_class):
    return select(ConnectorPolicy).where(
        ConnectorPolicy.person_id == person_id,
        ConnectorPolicy.connector == connector,
        ConnectorPolicy.action_class == action_class,
        ConnectorPolicy.revoked_at.is_(None),
    )


def evaluate(
    db: Session, person_id, connector: str, action_class: str, scope="technical_admin"
) -> bool:
    """The single permission answer. Deny unless an active row of an active person matches."""
    person = db.get(User, person_id)
    allowed = (
        person is not None
        and person.is_active
        and db.scalar(
            active(person_id, connector, action_class).execution_options(populate_existing=True)
        )
        is not None
    )
    system_event(
        db,
        "approvals.policy_allow" if allowed else "approvals.policy_deny",
        "success" if allowed else "denied",
        scope=scope,
        entity_type="connector_policy",
        entity=connector or None,
        metadata={
            "person_id": str(person_id),
            "connector": connector,
            "action_class": action_class,
        },
    )
    return allowed


def authorize_send(db: Session, owner: User, scope: str, connector: str, effect: list) -> bool:
    """Permission plus one unused approval of exactly this effect; consumes it.

    The caller holds the owner's row lock and commits this with its attempt claim, before the send.
    With permission but nothing to consume, one pending approval is recorded and the answer is no.
    """
    if not evaluate(db, owner.id, connector, "external_send", scope):
        return False
    subject = identity.digest(approvals.canonical(effect))
    records = list(
        db.scalars(
            select(Approval)
            .where(
                Approval.action_type == APPROVAL_ACTION,
                Approval.scope_key == scope,
                Approval.requested_by == str(owner.id),
                Approval.request_payload["connector"].as_string() == connector,
                Approval.request_payload["subject"].as_string() == subject,
            )
            .order_by(Approval.requested_at, Approval.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    now = identity.now_utc()
    live = [
        record
        for record in records
        if record.status in {"pending", "approved"} and identity.aware(record.expires_at) > now
    ]
    for record in live:
        if (
            record.status == "approved"
            and record.approved_by == owner.id
            and record.policy_version == approvals.POLICY
            and record.payload_hash == approvals.binding(record)
        ):
            record.status = "consumed"
            record.consumed_at = now
            approval_event(db, record, "consumed")
            return True
    if live or any(record.status in {"rejected", "cancelled"} for record in records):
        return False
    record = Approval(
        scope_key=scope,
        action_type=APPROVAL_ACTION,
        requested_by=str(owner.id),
        request_payload={"connector": connector, "subject": subject},
        policy_version=approvals.POLICY,
        requested_at=now,
        expires_at=now + APPROVAL_LIFETIME,
        status="pending",
    )
    record.payload_hash = approvals.binding(record)
    db.add(record)
    db.flush()
    approval_event(db, record, "created")
    return False


def approval_event(db: Session, record: Approval, name: str) -> None:
    system_event(
        db,
        "approval." + name,
        "success",
        scope=record.scope_key,
        entity_type="approval",
        entity=str(record.id),
        approval=record.id,
        metadata={"payload_hash": record.payload_hash, "policy_version": record.policy_version},
    )


def document(row: ConnectorPolicy) -> dict:
    return {
        "id": str(row.id),
        "connector": row.connector,
        "action_class": row.action_class,
        "granted_at": identity.aware(row.granted_at).isoformat(),
        "revoked_at": identity.aware(row.revoked_at).isoformat() if row.revoked_at else None,
    }


ADMIN_SCOPE = "technical_admin"


def owner_actor(db: Session, token, csrf, target=None):
    """The signed-in person and whether they hold current administrator authority.

    The signed-in person's row and the designated person's row are locked in id order, so a change
    serializes with that person's send claim and two administrators cannot deadlock. Administrator
    authority is the signed-in session of an active person who is a member of ``technical_admin``;
    nothing is inferred from a request field.
    """
    current = approvals.actor(db, token, csrf, True)
    if isinstance(current, identity.Result):
        return current
    user, session, scopes = current
    ids = sorted({user.id, target or user.id}, key=str)
    db.execute(select(User.id).where(User.id.in_(ids)).order_by(User.id).with_for_update())
    session.last_seen_at = identity.now_utc()
    return user, user.is_active and ADMIN_SCOPE in scopes


def refuse(db: Session, user: User, status: int, event: str, body: Change) -> identity.Result:
    identity.audit(
        db,
        event,
        "denied",
        user=user,
        entity_type="connector_policy",
        metadata={
            "connector": body.connector,
            "action_class": body.action_class,
            "person_id": str(body.person_id) if body.person_id else None,
        },
    )
    return identity.Result(status, {"detail": "Access denied"})


def designated(db: Session, user: User, administrator: bool, body: Change, revoking=False):
    """The person a change is for, or the refusal. Only ``external_send`` may name someone else."""
    other = body.person_id is not None and body.person_id != user.id
    if body.action_class != "external_send" and other:
        return refuse(db, user, 403, "approvals.policy_admin_denied", body)
    if body.action_class == "external_send" and (other or not revoking) and not administrator:
        # Granting always needs an administrator, for oneself too. Revoking one's own is safe.
        return refuse(db, user, 403, "approvals.policy_admin_denied", body)
    person = db.get(User, body.person_id or user.id)
    if person is None or (not revoking and not person.is_active):
        return refuse(db, user, 404, "approvals.policy_not_found", body)
    return person


def record_change(db: Session, user: User, row: ConnectorPolicy, name: str) -> None:
    identity.audit(
        db,
        name,
        "success",
        user=user,
        entity_type="connector_policy",
        entity=str(row.id),
        metadata={
            "connector": row.connector,
            "action_class": row.action_class,
            "person_id": str(row.person_id),
        },
    )


def grant(db: Session, token, csrf, body: Change) -> identity.Result:
    current = owner_actor(db, token, csrf, body.person_id)
    if isinstance(current, identity.Result):
        return current
    user, administrator = current
    person = designated(db, user, administrator, body)
    if isinstance(person, identity.Result):
        return person
    row = db.scalar(
        select(ConnectorPolicy).where(
            ConnectorPolicy.person_id == person.id,
            ConnectorPolicy.connector == body.connector,
            ConnectorPolicy.action_class == body.action_class,
        )
    )
    now = identity.now_utc()
    if row is None:
        row = ConnectorPolicy(
            person_id=person.id,
            connector=body.connector,
            action_class=body.action_class,
            granted_at=now,
        )
        db.add(row)
        db.flush()
    elif row.revoked_at is not None:
        row.granted_at, row.revoked_at = now, None
    record_change(db, user, row, "approvals.policy_grant")
    return identity.Result(200, document(row))


def revoke(db: Session, token, csrf, body: Change) -> identity.Result:
    current = owner_actor(db, token, csrf, body.person_id)
    if isinstance(current, identity.Result):
        return current
    user, administrator = current
    person = designated(db, user, administrator, body, revoking=True)
    if isinstance(person, identity.Result):
        return person
    row = db.scalar(active(person.id, body.connector, body.action_class))
    if row is None:
        return identity.denied(db, 404, "approvals.policy_not_found", user=user)
    row.revoked_at = identity.now_utc()
    record_change(db, user, row, "approvals.policy_revoke")
    return identity.Result(200, document(row))


def listing(db: Session, token, csrf, body: Query) -> identity.Result:
    """One page of the signed-in person's own permissions, revoked ones included."""
    current = approvals.actor(db, token, csrf, True)
    if isinstance(current, identity.Result):
        return current
    user, session, _ = current
    query = select(ConnectorPolicy).where(ConnectorPolicy.person_id == user.id)
    if body.after is not None:
        query = query.where(ConnectorPolicy.id > body.after)
    rows = list(db.scalars(query.order_by(ConnectorPolicy.id).limit(PAGE + 1)))
    session.last_seen_at = identity.now_utc()
    identity.audit(
        db,
        "approvals.policy_query",
        "success",
        user=user,
        entity_type="connector_policy",
        metadata={"returned": min(len(rows), PAGE)},
    )
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "page_limit": PAGE,
            "items": [document(row) for row in rows[:PAGE]],
            "next_cursor": str(rows[PAGE - 1].id) if len(rows) > PAGE else None,
        },
    )
