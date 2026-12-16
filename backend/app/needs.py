"""Needs candidates: which records can be one, and each viewer's confirm/dismiss/snooze choice.

The briefing (``calendars.needs_candidates``) and the actions share :func:`eligible`, so they
cannot disagree about what a viewer may see. Only identifiers are read or stored.
"""

from datetime import UTC, date, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import aliased

from app import documents, identity, manual_tasks, routines
from app.models import (
    Approval,
    CalendarSource,
    DocumentRecord,
    FilingExecution,
    ManualTask,
    NeedsCandidateState,
    NotificationDelivery,
    Routine,
    TaskReminder,
)

# Rule -> type of its first source, which is the record a choice is kept against.
SOURCE_TYPES = {
    "task_due": "manual_task",
    "task_overdue": "manual_task",
    "routine_window_ending": "routine",
    "document_review": "document",
    "filing_failed": "filing_execution",
    "notification_failed": "notification_delivery",
    "approval_pending": "approval",
    "calendar_overload_day": "calendar_source",
}
Rule = Literal[
    "task_due",
    "task_overdue",
    "routine_window_ending",
    "document_review",
    "filing_failed",
    "notification_failed",
    "approval_pending",
    "calendar_overload_day",
]
MAX_SNOOZE = timedelta(days=90)
# Rules with no permanent dismiss until a choice can be undone (spec 100). A dismissal already
# stored for one of them hides nothing.
NO_DISMISS = ("calendar_overload_day",)


class Choose(manual_tasks.Scoped):
    rule: Rule
    source_id: UUID


class Snooze(Choose):
    until: AwareDatetime


def eligible(rule, user, scope, now):
    """``(query, id column)``: the records of this scope that ``rule`` can show this viewer.

    The briefing narrows further (time window, routine end date); the first selected column is
    always the first source's id. Reads take no row locks.
    """
    if rule in ("task_due", "task_overdue"):
        return (
            select(ManualTask.id).where(
                *manual_tasks.visible(user, scope),
                ManualTask.state == "active",
                ManualTask.status == "open",
                ManualTask.due_at.is_not(None),
            ),
            ManualTask.id,
        )
    if rule == "routine_window_ending":
        return (
            select(Routine.id, Routine.data).where(
                *routines.visible(user, scope), Routine.state.in_(("active", "finished"))
            ),
            Routine.id,
        )
    if rule == "document_review":
        return (
            select(DocumentRecord.id).where(
                *documents.visible(user, scope),
                # A viewer cannot review another member's document.
                DocumentRecord.owner_id == user.id,
                DocumentRecord.state == "active",
                DocumentRecord.reviewed.is_(False),
            ),
            DocumentRecord.id,
        )
    # Filing and notification records are the viewer's own, also in the shared scope.
    if rule == "filing_failed":
        later = aliased(FilingExecution)
        return (
            select(FilingExecution.id, FilingExecution.document_id)
            .join(DocumentRecord, DocumentRecord.id == FilingExecution.document_id)
            .where(
                FilingExecution.owner_id == user.id,
                FilingExecution.scope_key == scope,
                FilingExecution.state == "failed",
                FilingExecution.scrubbed_at.is_(None),
                DocumentRecord.scope_key == scope,
                DocumentRecord.state == "active",
                ~exists().where(
                    later.document_id == FilingExecution.document_id,
                    later.plan_revision > FilingExecution.plan_revision,
                ),
            ),
            FilingExecution.id,
        )
    if rule == "notification_failed":
        return (
            select(NotificationDelivery.id)
            .join(TaskReminder, TaskReminder.id == NotificationDelivery.reminder_id)
            .where(
                NotificationDelivery.owner_id == user.id,
                NotificationDelivery.scope_key == scope,
                NotificationDelivery.state == "failed",
                TaskReminder.cycle == NotificationDelivery.cycle,
                TaskReminder.state.in_(("scheduled", "delivered")),
            ),
            NotificationDelivery.id,
        )
    if rule == "approval_pending":
        # Visibility is the scope grant, as in the approvals list.
        return (
            select(Approval.id).where(
                Approval.scope_key == scope,
                Approval.status == "pending",
                or_(Approval.expires_at.is_(None), Approval.expires_at > now),
            ),
            Approval.id,
        )
    if rule == "calendar_overload_day":
        # The briefing's own source visibility; the per-day event count is its window.
        return (
            select(CalendarSource.id).where(
                CalendarSource.scope_key == scope,
                or_(
                    CalendarSource.owner_id == user.id,
                    CalendarSource.scope_key == "household_shared",
                ),
                CalendarSource.state == "active",
            ),
            CalendarSource.id,
        )
    raise ValueError("Unknown needs rule")


def readable_end(data):
    try:
        return date.fromisoformat(data["values"]["ends_on"])
    except (ValueError, KeyError, TypeError):
        return None  # an unreadable plan is not evidence


def _own(user, scope):
    return NeedsCandidateState.owner_id == user.id, NeedsCandidateState.scope_key == scope


def _hides(rule, now):
    snoozed = NeedsCandidateState.snoozed_until > now
    return snoozed if rule in NO_DISMISS else or_(NeedsCandidateState.state == "dismissed", snoozed)


def shown(rule, user, scope, now):
    """:func:`eligible` without what this viewer dismissed or snoozed, before any cap."""
    query, column = eligible(rule, user, scope, now)
    return query.where(
        ~exists().where(
            *_own(user, scope),
            NeedsCandidateState.rule == rule,
            NeedsCandidateState.source_id == column,
            _hides(rule, now),
        )
    )


def hidden_among(db, rule, user, scope, now, identifiers):
    return set(
        db.scalars(
            select(NeedsCandidateState.source_id).where(
                *_own(user, scope),
                NeedsCandidateState.rule == rule,
                NeedsCandidateState.source_id.in_(identifiers),
                _hides(rule, now),
            )
        )
    )


def confirmed_codes(db, user, scope, identifiers):
    return {
        f"{rule}:{identifier}"
        for rule, identifier in db.execute(
            select(NeedsCandidateState.rule, NeedsCandidateState.source_id).where(
                *_own(user, scope),
                NeedsCandidateState.state == "confirmed",
                NeedsCandidateState.source_id.in_(identifiers),
            )
        )
    }


def choose(db, token, csrf, body, action):
    """Confirm, dismiss or snooze one candidate. The latest choice replaces the earlier one."""
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="needs")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    if action == "dismiss" and body.rule in NO_DISMISS:
        return identity.denied(db, 422, "needs.dismiss_withheld", user=user, scope=body.scope)
    until = None
    if action == "snooze":
        if not now < body.until <= now + MAX_SNOOZE:
            return identity.denied(db, 422, "needs.invalid_snooze", user=user, scope=body.scope)
        until = body.until.astimezone(UTC)
    query, column = eligible(body.rule, user, body.scope, now)
    found = db.execute(query.where(column == body.source_id)).first()
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "needs.session_denied", user=user)
    if found is None or (body.rule == "routine_window_ending" and readable_end(found[1]) is None):
        return identity.denied(db, 404, "needs.not_found", user=user, scope=body.scope)
    state = {"confirm": "confirmed", "dismiss": "dismissed", "snooze": None}[action]
    factory = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = factory(NeedsCandidateState.__table__).values(
        id=uuid4(),
        owner_id=user.id,
        scope_key=body.scope,
        rule=body.rule,
        source_type=SOURCE_TYPES[body.rule],
        source_id=body.source_id,
        state=state,
        snoozed_until=until,
        created_at=now,
        updated_at=now,
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["owner_id", "scope_key", "rule", "source_type", "source_id"],
            set_={"state": state, "snoozed_until": until, "updated_at": now},
        )
    )
    code = f"{body.rule}:{body.source_id}"
    recorded = {"snoozed_until": until.isoformat()} if until else {}
    identity.audit(
        db,
        "needs." + (state or "snoozed"),
        "success",
        user=user,
        scope=body.scope,
        entity_type=SOURCE_TYPES[body.rule],
        entity=str(body.source_id),
        metadata={"code": code, **recorded},
    )
    session.last_seen_at = now
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "scope": body.scope,
            "code": code,
            "state": state or "snoozed",
            "snoozed_until": recorded.get("snoozed_until"),
        },
    )


CHOICE_LIMIT = 100


def _utc(moment):
    # SQLite returns naive datetimes; PostgreSQL returns aware ones.
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _active(row, now):
    """Whether this stored choice hides its candidate now (the briefing's own rule)."""
    if row.snoozed_until is not None and _utc(row.snoozed_until) > now:
        return True
    return row.state == "dismissed" and row.rule not in NO_DISMISS


def choices(db, token, csrf, body):
    """The viewer's own active hiding choices whose record they can still see (spec 111)."""
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="needs")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    rows = db.scalars(
        select(NeedsCandidateState)
        .where(
            *_own(user, body.scope),
            or_(
                *[
                    and_(NeedsCandidateState.rule == rule, _hides(rule, now))
                    for rule in SOURCE_TYPES
                ]
            ),
        )
        .order_by(NeedsCandidateState.updated_at.desc(), NeedsCandidateState.id)
        .limit(CHOICE_LIMIT + 1)
    ).all()
    truncated = len(rows) > CHOICE_LIMIT
    rows = rows[:CHOICE_LIMIT]
    visible = set()
    for rule in {row.rule for row in rows}:
        query, column = eligible(rule, user, body.scope, now)
        ids = [row.source_id for row in rows if row.rule == rule]
        visible.update((rule, found[0]) for found in db.execute(query.where(column.in_(ids))))
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "needs.session_denied", user=user)
    session.last_seen_at = now
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "scope": body.scope,
            "items": [
                {
                    "code": f"{row.rule}:{row.source_id}",
                    "rule": row.rule,
                    "source_type": row.source_type,
                    "source_id": str(row.source_id),
                    "choice": "dismissed" if row.state == "dismissed" else "snoozed",
                    "snoozed_until": _utc(row.snoozed_until).isoformat()
                    if row.snoozed_until is not None
                    else None,
                }
                for row in rows
                if (row.rule, row.source_id) in visible
            ],
            "truncated": truncated,
        },
    )


def undo(db, token, csrf, body):
    """Return one of the viewer's own snoozed or dismissed candidates to neutral (spec 111).

    The row is locked first, so competing requests serialize: one writes the reversal and its
    audit event, the others find a neutral row and change nothing.
    """
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="needs")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    source_type = SOURCE_TYPES[body.rule]
    row = db.scalar(
        select(NeedsCandidateState)
        .where(
            *_own(user, body.scope),
            NeedsCandidateState.rule == body.rule,
            NeedsCandidateState.source_type == source_type,
            NeedsCandidateState.source_id == body.source_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "needs.session_denied", user=user)
    code = f"{body.rule}:{body.source_id}"
    changed = False
    neutral = row is not None and row.state is None and row.snoozed_until is None
    if not neutral:
        if row is None or not _active(row, now):
            return identity.denied(db, 409, "needs.nothing_to_undo", user=user, scope=body.scope)
        previous = "dismissed" if row.state == "dismissed" else "snoozed"
        row.state = None
        row.snoozed_until = None
        row.updated_at = now
        db.flush()
        identity.audit(
            db,
            "needs.undone",
            "success",
            user=user,
            scope=body.scope,
            entity_type=source_type,
            entity=str(body.source_id),
            metadata={"code": code, "from": previous},
        )
        changed = True
    session.last_seen_at = now
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "scope": body.scope,
            "code": code,
            "state": "neutral",
            "snoozed_until": None,
            "changed": changed,
        },
    )
