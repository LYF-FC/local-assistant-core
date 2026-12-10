"""Local read snapshots and deterministic day briefing. No provider/model I/O."""

import itertools
import json
from datetime import date, datetime, timedelta
from uuid import uuid5

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.orm import aliased

from app import calendar_codes as codes
from app import calendar_contracts as contract
from app import calendar_recurrence as rec
from app import calendar_sync, calendar_view, documents, identity, manual_tasks, routines
from app.models import (
    CalendarOverride,
    CalendarRevision,
    CalendarSeries,
    CalendarSource,
    DocumentRecord,
    FilingExecution,
    ManualTask,
    MemoryRecord,
    NotificationDelivery,
    Routine,
    TaskReminder,
)

NEEDS_PER_RULE = 25
NEEDS_NOTICE = (
    " Needs candidates are unconfirmed and come only from existing records; missing, unknown or"
    " stale coverage never produces one, and an empty list does not mean nothing is needed."
)


def visible(model, user, scope):
    return model.scope_key == scope, or_(
        model.owner_id == user.id, model.scope_key == "household_shared"
    )


def stamp(value):
    return identity.aware(value).isoformat()


def receipt(row, user, full=True):
    result = {
        "id": str(row.id),
        "owner_id": str(row.owner_id),
        "scope": row.scope_key,
        "state": row.state,
        "revision": row.revision,
        "created_at": stamp(row.created_at),
        "updated_at": stamp(row.updated_at),
        "can_edit": row.owner_id == user.id,
    }
    if full:
        result["data"] = row.data
    elif row.data:
        snap = row.data["window"]
        result.update(
            label=row.data["label"],
            status=row.data["status"],
            fetched_at=snap["fetched_at"] if snap else None,
            start_date=snap["start_date"] if snap else None,
            end_date=snap["end_date"] if snap else None,
            timezone=snap["timezone"] if snap else None,
        )
    return result


def audit(db, user, scope, name, row=None, **metadata):
    identity.audit(
        db,
        "calendar." + name,
        "success",
        user=user,
        scope=scope,
        entity_type="calendar_source",
        entity=str(row.id) if row else None,
        metadata={**metadata, **({"revision": row.revision, "state": row.state} if row else {})},
    )


def remember(db, user, row):
    db.flush()
    db.add(
        CalendarRevision(
            source_id=row.id,
            revision=row.revision,
            actor_id=user.id,
            snapshot=row.data,
            created_at=row.updated_at,
        )
    )


def create(db, token, csrf, body):
    current = manual_tasks.authority(
        db, token, csrf, body.scope, exclusive_user=True, event_prefix="calendar"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if (
        db.scalar(
            select(func.count())
            .select_from(CalendarSource)
            .where(CalendarSource.owner_id == user.id)
        )
        >= 10
    ):
        return identity.denied(db, 429, "calendar.source_limit", user=user)
    now = identity.now_utc()
    row = CalendarSource(
        owner_id=user.id,
        scope_key=body.scope,
        state="active",
        revision=1,
        data={
            "label": body.label,
            "status": "setup_required",
            "window": None,
            "attempt_at": None,
            "changes": None,
        },
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    remember(db, user, row)
    audit(db, user, body.scope, "created", row)
    return identity.Result(201, receipt(row, user))


def changes(old, new):
    previous = {contract.key(e): e for e in old["events"]} if old else {}
    current = {contract.key(e): e for e in new["events"]}
    a = contract.midnight(datetime.fromisoformat(new["start_date"]).date(), new["timezone"])
    b = contract.midnight(datetime.fromisoformat(new["end_date"]).date(), new["timezone"])
    if old:
        a = max(
            a, contract.midnight(datetime.fromisoformat(old["start_date"]).date(), old["timezone"])
        )
        b = min(
            b, contract.midnight(datetime.fromisoformat(old["end_date"]).date(), old["timezone"])
        )
    omitted = [e for k, e in previous.items() if k not in current]
    removed = sum(
        a < b and contract.interval(e)[0] < b and contract.interval(e)[1] > a for e in omitted
    )
    return {
        "added": len(current.keys() - previous.keys()),
        "updated": sum(k in previous and previous[k] != e for k, e in current.items()),
        "removed_in_coverage": removed,
        "outside_coverage_unknown": len(omitted) - removed,
    }


def operate(db, token, csrf, identifier, body, operation):
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="calendar")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    unsafe = operation in {"import", "unavailable", "forget"}
    row = db.scalar(
        select(CalendarSource)
        .where(CalendarSource.id == identifier, *visible(CalendarSource, user, body.scope))
        .with_for_update(read=not unsafe)
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "calendar.session_denied", user=user)
    if row is None:
        return identity.denied(db, 404, "calendar.not_found", user=user)
    if operation != "read" and row.owner_id != user.id:
        return identity.denied(db, 403, "calendar.owner_denied", user=user)
    if operation in {"history", "export"}:
        history = list(
            db.scalars(
                select(CalendarRevision)
                .where(CalendarRevision.source_id == row.id, CalendarRevision.revision > body.after)
                .order_by(CalendarRevision.revision)
                .limit(6)
            )
        )
        audit(db, user, body.scope, operation, row, returned=min(len(history), 5))
        provider = (
            {"provider": calendar_sync.export_view(db, row.id)}
            if operation == "export"
            and row.state != "forgotten"
            and calendar_sync.linked(db, row.id)
            else {}
        )
        return identity.Result(
            200,
            {
                **provider,
                "schema_version": 1,
                "source_id": str(row.id),
                "scope": body.scope,
                "current_revision": row.revision,
                "state": row.state,
                "managed_copy": False if operation == "export" else None,
                "items": [
                    {
                        "revision": r.revision,
                        "actor_id": str(r.actor_id),
                        "created_at": stamp(r.created_at),
                        "snapshot": r.snapshot,
                    }
                    for r in history[:5]
                ],
                "next_cursor": history[4].revision if len(history) > 5 else None,
            },
        )
    if row.state == "forgotten":
        audit(db, user, body.scope, "forgotten_read", row)
        return identity.Result(410, receipt(row, user))
    if operation in {"import", "unavailable"} and calendar_sync.linked(db, row.id):
        # A provider-mode source is fed only by the sync worker (6.6); refused before the trigger.
        return identity.denied(db, 409, "calendar.provider_mode", user=user)
    window = body.window.canonical() if operation == "import" else None
    # Exact replay is allowed after a lost response, but never resets an offline state.
    if (
        window is not None
        and window == row.data["window"]
        and body.expected_revision <= row.revision
    ):
        audit(db, user, body.scope, "replayed", row)
        return identity.Result(200, receipt(row, user))
    if unsafe and row.revision != body.expected_revision:
        return identity.denied(db, 409, "calendar.revision_conflict", user=user)
    if unsafe and operation != "forget" and row.revision >= 100:
        return identity.denied(db, 429, "calendar.history_limit", user=user)
    if operation == "import":
        now = identity.now_utc()
        fetched = datetime.fromisoformat(window["fetched_at"])
        old = row.data["window"]
        if (
            fetched > now + timedelta(seconds=60)
            or (old and fetched <= datetime.fromisoformat(old["fetched_at"]))
            or (
                row.data["status"] in {"offline", "failed"}
                and fetched < datetime.fromisoformat(row.data["attempt_at"])
            )
        ):
            return identity.denied(db, 409, "calendar.fetch_conflict", user=user)
        history = list(
            db.scalars(
                select(CalendarRevision)
                .where(CalendarRevision.source_id == row.id)
                .order_by(CalendarRevision.revision)
            )
        )
        latest = {}
        for rev in history:
            snap = rev.snapshot and rev.snapshot["window"]
            if not snap:
                continue
            if snap["cursor"] == window["cursor"]:
                return identity.denied(db, 409, "calendar.cursor_conflict", user=user)
            latest.update({contract.key(e): e for e in snap["events"]})
        for item in window["events"]:
            prior = latest.get(contract.key(item))
            if prior and (
                item["sequence"] < prior["sequence"]
                or (item["sequence"] == prior["sequence"] and item != prior)
            ):
                return identity.denied(db, 409, "calendar.event_conflict", user=user)
        row.data = {
            **row.data,
            "status": "ready",
            "window": window,
            "attempt_at": stamp(now),
            "changes": changes(old, window),
        }
    elif operation == "unavailable":
        row.data = {
            **row.data,
            "status": body.reason,
            "attempt_at": stamp(identity.now_utc()),
            "changes": None,
        }
    elif operation == "forget":
        row.state, row.data = "forgotten", None
    else:
        audit(db, user, body.scope, "read", row)
        return identity.Result(200, receipt(row, user))
    row.revision += 1
    row.updated_at = identity.now_utc()
    db.flush()
    if operation == "forget":
        db.execute(
            update(CalendarRevision)
            .where(CalendarRevision.source_id == row.id)
            .values(snapshot=None)
        )
        if calendar_sync.linked(db, row.id):
            # Same transaction, after the source reads forgotten (6.9); the deferred trigger of
            # 6.6 refuses the commit if any scrub step is missing.
            calendar_sync.scrub(db, row.id, row.updated_at)
    remember(db, user, row)
    audit(db, user, body.scope, operation, row)
    return identity.Result(200, receipt(row, user))


MATCHES_SHOWN = 5


def matching_events(db, row, needle):
    """Matching events of one source's current content, never of its history (spec 101).

    A manual source holds a normalised snapshot; a provider-mode source holds series and override
    rows, whose stored titles are matched without expanding the recurrence."""
    found = []
    window = (row.data or {}).get("window") or {}
    for event in window.get("events", []):
        if any(needle in str(event.get(key) or "").casefold() for key in ("title", "description")):
            starts = event.get("start") or event.get("start_date")
            found.append({"title": event["title"], "status": event["status"], "starts": starts})
    if calendar_sync.linked(db, row.id):
        series = db.execute(
            select(
                CalendarSeries.title,
                CalendarSeries.status,
                CalendarSeries.start_local,
                CalendarSeries.start_date,
            )
            .where(CalendarSeries.source_id == row.id, CalendarSeries.state == "active")
            .order_by(CalendarSeries.uid)
        ).all()
        moved = db.execute(
            select(
                CalendarOverride.title,
                CalendarOverride.status,
                CalendarOverride.start_wall,
            )
            .join(CalendarSeries, CalendarSeries.id == CalendarOverride.series_id)
            .where(
                CalendarOverride.source_id == row.id,
                CalendarOverride.state == "active",
                CalendarSeries.state == "active",
            )
            .order_by(CalendarSeries.uid, CalendarOverride.recurrence_id)
        ).all()
        stored = [(title, status, local or day) for title, status, local, day in series]
        for title, status, starts in [*stored, *moved]:
            if title and needle in title.casefold():
                if starts is not None and not isinstance(starts, str):
                    starts = starts.isoformat()
                found.append({"title": title, "status": status, "starts": starts})
    return found


def listing(db, token, csrf, body):
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="calendar")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if body.days is not None and not 1 <= body.days <= codes.QUERY_HORIZON_DAYS:
        return identity.denied(db, 422, "calendar.horizon_exceeded", user=user)
    query = select(CalendarSource).where(
        *visible(CalendarSource, user, body.scope), CalendarSource.state == "active"
    )
    if body.after:
        query = query.where(CalendarSource.id > body.after)
    query = (
        query.order_by(CalendarSource.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    searching = bool(body.search.strip())
    hits = {}
    if searching:
        needle = body.search.casefold()
        rows = []
        # Read the sources first: matching runs further queries on the same connection.
        for row in db.scalars(query).all():
            found = matching_events(db, row, needle)
            if found:
                rows.append(row)
                hits[row.id] = found
                if len(rows) > 25:
                    break
    else:
        rows = list(db.scalars(query.limit(26)))
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "calendar.session_denied", user=user)
    audit(db, user, body.scope, "query", returned=min(25, len(rows)))
    states = calendar_view.sync_states(db, [r.id for r in rows[:25]])
    items = []
    for row in rows[:25]:
        item = receipt(row, user, False)
        provider = states.get(row.id)
        if provider is not None:
            item["mode"] = "provider"
            item["sync"] = {
                "status": provider.status,
                "last_success_at": calendar_sync.stamp(provider.last_success_at),
                "blocked_reason": provider.blocked_reason,
                "last_error_code": provider.last_error_code,
            }
            if body.days is not None:
                window = rec.window_for_days(body.day, body.days, body.timezone)
                events, info = calendar_view.expand_source(db, row, window, body.timezone)
                events.sort(
                    key=lambda e: (
                        e["start"] if e["kind"] == "timed" else e["start_date"],
                        e["uid"],
                    )
                )
                item["occurrences"] = events[:366]
                item["cancelled_count"] = info["cancelled_count"]
                item["truncated"] = len(events) > 366 or bool(info["truncated_series"])
                item["truncated_series"] = info["truncated_series"]
                item["unreadable"] = info["unreadable"]
        if searching:
            item["match_count"] = len(hits[row.id])
            item["matches"] = hits[row.id][:MATCHES_SHOWN]
        items.append(item)
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "scope": body.scope,
            "items": items,
            "next_cursor": str(rows[24].id) if len(rows) > 25 else None,
            **(
                {"search": body.search, "checked_at": identity.now_utc().isoformat()}
                if searching
                else {}
            ),
        },
    )


def _candidate(rule, *sources):
    return {
        "code": f"{rule}:{sources[0][1]}",
        "rule": rule,
        "label": "candidate",
        "confirmed": False,
        "sources": [{"type": kind, "id": str(identifier)} for kind, identifier in sources],
    }


def needs_candidates(db, user, scope, first_day, last_day, start, tasks):
    """Spec 090: positive records only, identifiers only. Calendar coverage is never an input.

    The reads take no row locks: only identifiers leave, and locking routines after tasks
    would invert the routine lifecycle's lock order.
    """
    due = [
        _candidate("task_due", ("manual_task", r.id))
        for r in tasks[:NEEDS_PER_RULE]
        if identity.aware(r.due_at) >= start  # the task query already ends at the horizon
    ]
    ending = []
    for identifier, data in db.execute(
        select(Routine.id, Routine.data)
        .where(*routines.visible(user, scope), Routine.state.in_(("active", "finished")))
        .order_by(Routine.id)
    ):
        try:
            ends_on = date.fromisoformat(data["values"]["ends_on"])
        except (ValueError, KeyError, TypeError):
            continue  # an unreadable plan is not evidence
        if first_day <= ends_on <= last_day:
            ending.append(_candidate("routine_window_ending", ("routine", identifier)))
    unreviewed = [
        _candidate("document_review", ("document", identifier))
        for identifier in db.scalars(
            select(DocumentRecord.id)
            .where(
                *documents.visible(user, scope),
                # A viewer cannot review another member's document.
                DocumentRecord.owner_id == user.id,
                DocumentRecord.state == "active",
                DocumentRecord.reviewed.is_(False),
            )
            .order_by(DocumentRecord.id)
            .limit(NEEDS_PER_RULE + 1)
        )
    ]
    # Document review, filing and notification records are the viewer's own, also in the shared scope.
    later = aliased(FilingExecution)
    filings = [
        _candidate("filing_failed", ("filing_execution", identifier), ("document", document))
        for identifier, document in db.execute(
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
            )
            .order_by(FilingExecution.id)
            .limit(NEEDS_PER_RULE + 1)
        )
    ]
    notifications = [
        _candidate("notification_failed", ("notification_delivery", identifier))
        for identifier in db.scalars(
            select(NotificationDelivery.id)
            .join(TaskReminder, TaskReminder.id == NotificationDelivery.reminder_id)
            .where(
                NotificationDelivery.owner_id == user.id,
                NotificationDelivery.scope_key == scope,
                NotificationDelivery.state == "failed",
                TaskReminder.cycle == NotificationDelivery.cycle,
                TaskReminder.state.in_(("scheduled", "delivered")),
            )
            .order_by(NotificationDelivery.id)
            .limit(NEEDS_PER_RULE + 1)
        )
    ]
    rules = (due, ending, unreviewed, filings, notifications)
    return {
        "items": [item for found in rules for item in found[:NEEDS_PER_RULE]],
        "truncated": len(tasks) > NEEDS_PER_RULE
        or any(len(found) > NEEDS_PER_RULE for found in rules),
    }


def briefing(db, token, csrf, body):
    current = manual_tasks.authority(db, token, csrf, body.scope, event_prefix="briefing")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    horizon = body.horizon_days
    if horizon is not None and not 1 <= horizon <= codes.BRIEFING_HORIZON_DAYS:
        return identity.denied(db, 422, "briefing.horizon_exceeded", user=user)
    count = horizon or 1
    try:
        bounds = [
            contract.midnight(body.day + timedelta(days=i), body.timezone) for i in range(count + 1)
        ]
    except (OverflowError, ValueError):
        return identity.denied(db, 422, "briefing.invalid_day", user=user)
    if any(b <= a for a, b in itertools.pairwise(bounds)):
        return identity.denied(db, 422, "briefing.invalid_day", user=user)
    start, end = bounds[0], bounds[-1]
    sources = list(
        db.scalars(
            select(CalendarSource)
            .where(*visible(CalendarSource, user, body.scope), CalendarSource.state == "active")
            .order_by(CalendarSource.id)
            .limit(26)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    # Routine rows before any task row: routine mutations lock in that order.
    routine = (
        routines.briefing_items(db, user, body.scope, body.day, bounds, 25) if horizon else None
    )
    tasks = list(
        db.scalars(
            select(ManualTask)
            .where(
                *visible(ManualTask, user, body.scope),
                ManualTask.state == "active",
                ManualTask.status == "open",
                ManualTask.due_at < end,
            )
            .order_by(ManualTask.due_at, ManualTask.id)
            .limit(26)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    memories = list(
        db.scalars(
            select(MemoryRecord)
            .where(
                *visible(MemoryRecord, user, body.scope),
                MemoryRecord.state == "active",
                MemoryRecord.assessment == "confirmed",
                or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now),
            )
            .order_by(MemoryRecord.id)
            .limit(11)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "briefing.session_denied", user=user)
    checked = identity.now_utc()
    checked = identity.now_utc()
    states = calendar_view.sync_states(db, [s.id for s in sources[:25]])
    calendars, events = [], []
    unreadable_total = 0
    truncated_series = 0
    omitted_series = 0
    cancelled_total = 0
    for source in sources[:25]:
        provider = states.get(source.id)
        snap = source.data["window"]
        unreadable = 0
        found = []
        if provider is not None:
            window = rec.window_for_days(body.day, count, body.timezone)
            found, info = calendar_view.expand_source(db, source, window, body.timezone)
            unreadable += info["unreadable"]
            truncated_series += len(info["truncated_series"])
            omitted_series += info["omitted_at_least"]
            cancelled_total += info["cancelled_count"]
            covers = True
            as_of = provider.last_success_at
            stale = as_of is None or checked - identity.aware(as_of) > calendar_view.STALE_AFTER
            label = source.data["label"]
            availability = source.data["status"]  # the v1 field; ``state`` carries the evidence
        else:
            try:
                covers = bool(
                    snap
                    and contract.midnight(
                        datetime.fromisoformat(snap["start_date"]).date(), snap["timezone"]
                    )
                    <= start
                    and contract.midnight(
                        datetime.fromisoformat(snap["end_date"]).date(), snap["timezone"]
                    )
                    >= end
                )
            except (ValueError, KeyError, TypeError, OverflowError):
                covers = False
                unreadable += 1
            as_of = datetime.fromisoformat(snap["fetched_at"]) if snap else None
            stale = not snap or checked - as_of > timedelta(hours=24)
            label = source.data["label"]
            availability = source.data["status"]
            found = list(snap["events"]) if snap else []
        placed_events = []
        for event in found:
            if provider is None and not isinstance(event, dict):
                unreadable += 1
                continue
            try:
                if event["status"] == "cancelled":
                    continue
                days = [
                    (body.day + timedelta(days=i)).isoformat()
                    for i in range(count)
                    if contract.placed_on_day(
                        event, body.day + timedelta(days=i), bounds[i], bounds[i + 1]
                    )
                ]
                if not days:
                    continue
                key = contract.key(event)
                contract.agenda_key({**event, "id": ""})
            except (ValueError, KeyError, TypeError, OverflowError):
                unreadable += 1  # kept visible as a count, never dropped silently
                continue
            identifier = str(uuid5(source.id, json.dumps(key, ensure_ascii=False)))
            placed_events.append(
                {
                    **event,
                    "id": identifier,
                    "source_id": str(source.id),
                    "source_revision": source.revision,
                    "source_label": label,
                    "stale": stale,
                    "availability": availability,
                    "possible_conflict": False,
                    **({"days": days, "continues": len(days) > 1} if horizon else {}),
                }
            )
        if provider is not None:
            state = calendar_view.provider_state(provider, checked, unreadable=unreadable)
        else:
            state = calendar_view.manual_state(
                snap, source.data["status"], covers, checked, unreadable=unreadable
            )
        unreadable_total += unreadable
        if horizon:
            for placed in placed_events:
                placed.update(source_state=state, as_of=stamp(as_of) if as_of else None)
        events.extend(placed_events)
        entry = {**receipt(source, user, False), "covers_day": covers, "stale": stale}
        if horizon:
            entry.update(
                mode="provider" if provider is not None else "manual",
                source_state=state,
                as_of=stamp(as_of) if as_of else None,
                unreadable=unreadable,
            )
            if provider is not None:
                entry.update(
                    blocked_reason=provider.blocked_reason,
                    blocked_detail=provider.blocked_detail,
                )
        calendars.append(entry)
    events.sort(key=contract.agenda_key)
    # A sweep marks overlapping intervals without a quadratic pair scan.
    latest_event, latest_end = None, None
    for event in events:
        if event["kind"] != "timed":
            continue
        a, b = contract.interval(event)
        if latest_end is not None and a < latest_end:
            event["possible_conflict"] = latest_event["possible_conflict"] = True
        if latest_end is None or b > latest_end:
            latest_event, latest_end = event, b
    if horizon:
        calendar_view.duplicate_notes(events)
    needs = (
        needs_candidates(
            db, user, body.scope, body.day, body.day + timedelta(days=count - 1), start, tasks
        )
        if horizon
        else None
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "briefing.session_denied", user=user)
    checked = identity.now_utc()
    # Exclude memory that expired while waiting for another source/task row.
    memories = [
        r for r in memories if r.expires_at is None or identity.aware(r.expires_at) > checked
    ]
    audit(
        db,
        user,
        body.scope,
        "briefing",
        sources=[{"id": str(r.id), "revision": r.revision} for r in sources[:25]],
        tasks=[{"id": str(r.id), "revision": r.revision} for r in tasks[:25]],
        memories=[{"id": str(r.id), "revision": r.revision} for r in memories[:10]],
        **(
            {"routines": routine["released"], "routine_tasks": routine["released_tasks"]}
            if routine
            else {}
        ),
        **({"needs": [item["code"] for item in needs["items"]]} if horizon else {}),
    )
    over_events = max(0, len(events) - 100) + omitted_series
    limits = {
        "sources": _limit(min(len(sources), 25), len(sources) - 25),
        "events": _limit(min(len(events), 100), over_events, truncated_series > 0),
        "tasks": _limit(min(len(tasks), 25), len(tasks) - 25),
        "memories": _limit(min(len(memories), 10), len(memories) - 10),
        "unreadable_items": unreadable_total,
    }
    body_out = {
        "schema_version": 2 if horizon else 1,
        "scope": body.scope,
        "day": body.day.isoformat(),
        "timezone": body.timezone,
        "checked_at": stamp(checked),
        "valid_until": stamp(
            min(checked + timedelta(seconds=60), identity.aware(session.expires_at))
        ),
        "start_at": stamp(start),
        "end_at": stamp(end),
        "calendars": calendars,
        "events": events[:100],
        "tasks": [
            {**manual_tasks.presented(r, user), "overdue": identity.aware(r.due_at) < start}
            for r in tasks[:25]
        ],
        "memories": [
            {
                "id": str(r.id),
                "revision": r.revision,
                "title": r.title,
                "source_reference": r.source_reference,
            }
            for r in memories[:10]
        ],
        "truncated": {
            "calendars": limits["sources"]["truncated"],
            "events": limits["events"]["truncated"],
            "tasks": limits["tasks"]["truncated"],
            "memories": limits["memories"]["truncated"],
        },
        "notice": "One-scope snapshot. Missing coverage is unknown; stale/offline events are last-known. Overlaps are possible conflicts. Undated tasks and other scopes are not included. Memory references are unranked, not inferred needs.",
    }
    if horizon:
        # Version 1 keeps its exact key set; the counts exist from version 2 on.
        limits["routines"] = _limit(len(routine["items"]), routine["omitted"])
        limits["unreadable_routine_items"] = routine["unreadable"]
        body_out["limits"] = limits
        body_out["routines"] = routine["items"]
        body_out["horizon_days"] = horizon
        body_out["days"] = [
            {
                "day": (body.day + timedelta(days=i)).isoformat(),
                "start_at": stamp(bounds[i]),
                "end_at": stamp(bounds[i + 1]),
                "events": sum(
                    1
                    for e in events[:100]
                    if (body.day + timedelta(days=i)).isoformat() in e["days"]
                ),
            }
            for i in range(count)
        ]
        body_out["cancelled_count"] = cancelled_total
        body_out["needs_candidates"] = needs
        body_out["notice"] += NEEDS_NOTICE
    return identity.Result(200, body_out)


def _limit(shown, omitted, forced=False):
    omitted = max(0, omitted)
    return {"shown": shown, "truncated": bool(omitted or forced), "omitted_at_least": omitted}
