"""Bounded, member-entered holiday dates per task scope (spec 097). No external calendar or service."""

from datetime import date, timedelta

from pydantic import field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError

from app import identity
from app import manual_tasks as tasks
from app.calendar_contracts import date_only
from app.manual_tasks import Scoped
from app.models import RoutineHoliday

LIMIT = 64
PAST_DAYS = 1
FUTURE_DAYS = 1830


class Change(Scoped):
    date: date
    _date = field_validator("date", mode="before")(date_only)


def holiday_dates(db, scope):
    """ISO dates the worker skips for routines of one scope."""
    return {
        d.isoformat()
        for d in db.scalars(
            select(RoutineHoliday.holiday_date).where(RoutineHoliday.scope_key == scope)
        )
    }


def payload(db, scope):
    rows = db.scalars(
        select(RoutineHoliday)
        .where(RoutineHoliday.scope_key == scope)
        .order_by(RoutineHoliday.holiday_date)
        .limit(LIMIT)
    )
    return {
        "schema_version": 1,
        "scope": scope,
        "limit": LIMIT,
        "items": [
            {"date": r.holiday_date.isoformat(), "created_at": tasks.stamp(r.created_at)}
            for r in rows
        ],
    }


def audit(db, user, scope, operation, day, count):
    identity.audit(
        db,
        "routines.holiday_" + operation,
        "success",
        user=user,
        scope=scope,
        entity=day.isoformat(),
        entity_type="routine_holiday",
        metadata={"date": day.isoformat(), "count": count},
    )


def listing(db, token, csrf, body):
    current = tasks.authority(db, token, csrf, body.scope, event_prefix="routines")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    result = payload(db, body.scope)
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "routines.session_denied", user=user)
    identity.audit(
        db,
        "routines.holiday_query",
        "success",
        user=user,
        scope=body.scope,
        metadata={"returned": len(result["items"])},
    )
    return identity.Result(200, result)


def change(db, token, csrf, body, operation):
    current = tasks.authority(
        db, token, csrf, body.scope, exclusive_user=True, event_prefix="routines"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    now = identity.now_utc()
    today = now.date()
    row = db.scalar(
        select(RoutineHoliday).where(
            RoutineHoliday.scope_key == body.scope, RoutineHoliday.holiday_date == body.date
        )
    )
    count = db.scalar(
        select(func.count())
        .select_from(RoutineHoliday)
        .where(RoutineHoliday.scope_key == body.scope)
    )
    if operation == "added":
        if (
            not today - timedelta(days=PAST_DAYS)
            <= body.date
            <= today + timedelta(days=FUTURE_DAYS)
        ):
            return identity.denied(db, 422, "routines.invalid_holiday", user=user)
        if row is not None:
            return identity.denied(db, 409, "routines.holiday_exists", user=user)
        if count >= LIMIT:
            return identity.denied(db, 429, "routines.holiday_limit", user=user)
        db.add(
            RoutineHoliday(
                scope_key=body.scope, holiday_date=body.date, created_by=user.id, created_at=now
            )
        )
        count += 1
    else:
        if row is None:
            return identity.denied(db, 404, "routines.holiday_not_found", user=user)
        db.execute(delete(RoutineHoliday).where(RoutineHoliday.id == row.id))
        count -= 1
    db.flush()
    audit(db, user, body.scope, operation, body.date, count)
    result = payload(db, body.scope)
    if identity.resolve(db, token, refresh_session=True) is None:
        raise SQLAlchemyError("Holiday authority expired; change rolled back")
    return identity.Result(201 if operation == "added" else 200, result)
