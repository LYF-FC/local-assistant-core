"""Spec 140: the medicine plans, shared reminders and dose history of a childcare journal.

Access, locking and audit are those of ``care_journal``. Plans and marks are append-only; what is due is worked out on
every read. A dose is an ordinary journal entry, so giving one goes through the usual review and duplicate question.
The audit holds ids, numbers and actions, never the name of a medicine.
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select

from app import care_journal as care
from app import care_medicines as rules
from app import care_types as t
from app import identity
from app.models import CareEntry, CareEntryRevision, CareMedicinePlan, CareReminderMark

MOST_PLANS = 100
# Doses older than this cannot change a reminder of today or yesterday, or a time of at most 48 hours.
RECENT = timedelta(hours=50)


def conflict(code: str, detail: str) -> identity.Result:
    return identity.Result(409, {"detail": detail, "code": code})


def load_plans(db, journal_id) -> dict[str, rules.Plan]:
    plans: dict[str, rules.Plan] = {}
    for row in db.scalars(
        select(CareMedicinePlan)
        .where(CareMedicinePlan.journal_id == journal_id)
        .order_by(CareMedicinePlan.plan_id, CareMedicinePlan.revision)
    ):
        key = str(row.plan_id)
        plans.setdefault(key, rules.Plan(key, [])).versions.append(
            rules.Version(
                row.revision,
                row.state == "active",
                row.content,
                row.parent_id,
                identity.aware(row.written_at),
            )
        )
    return plans


def load_marks(db, journal_id, first, last) -> dict[tuple, CareReminderMark]:
    """The latest mark of each reminder whose day lies in the span."""
    found = {}
    for row in db.scalars(
        select(CareReminderMark)
        .where(
            CareReminderMark.journal_id == journal_id,
            CareReminderMark.day >= first,
            CareReminderMark.day <= last,
        )
        .order_by(CareReminderMark.number)
    ):
        found[(row.subject, str(row.subject_id), row.day, row.slot)] = row
    return found


def dose_of(head, rev, linked_at=None, imported: bool = False) -> rules.Dose:
    values = rev.snapshot.get("values", {})
    return rules.Dose(
        str(head.entry_id),
        identity.aware(rev.occurred_at) if rev.occurred_at else None,
        rev.occurred_on,
        identity.aware(head.confirmed_at),
        values.get("name"),
        values.get("kind"),
        values.get("plan"),
        values.get("slot"),
        linked_at,
        imported,
    )


def from_notes(db, journal_id, rows) -> frozenset:
    """The entries an import wrote: their first revision carries its provenance, also after a correction."""
    return frozenset(
        db.scalars(
            select(CareEntryRevision.entry_id).where(
                CareEntryRevision.journal_id == journal_id,
                CareEntryRevision.entry_id.in_([head.entry_id for head, _ in rows]),
                CareEntryRevision.revision == 1,
                CareEntryRevision.snapshot[("provenance", "kind")].as_string().is_not(None),
            )
        )
    )


def local_day(rev, zone) -> date | None:
    if rev.occurred_at:
        return identity.aware(rev.occurred_at).astimezone(zone).date()
    return rev.occurred_on


def past_imports(db, journal_id, rows, zone) -> set:
    """The imported planned vaccines that are history: see ``rules.still_a_plan``.

    ``rows`` were read before, so a revision saved since then is left out.
    """
    imported = from_notes(db, journal_id, rows)
    read = {head.entry_id: rev.revision for head, rev in rows if head.entry_id in imported}
    history: dict = {i: [] for i in read}
    for rev in db.scalars(
        select(CareEntryRevision)
        .where(CareEntryRevision.journal_id == journal_id, CareEntryRevision.entry_id.in_(read))
        .order_by(CareEntryRevision.entry_id, CareEntryRevision.revision)
    ):
        if rev.revision <= read[rev.entry_id]:
            saved_on = identity.aware(rev.revised_at).astimezone(zone).date()
            planned = rev.snapshot.get("values", {}).get("status") == "planned"
            history[rev.entry_id].append((planned, local_day(rev, zone), saved_on))
    return {i for i, days in history.items() if not rules.still_a_plan(days)}


def link_times(db, journal_id, rows) -> dict:
    """When a parent gave each dose its reminder. Editing anything else in the entry is no new link.

    ``rows`` were read before. A revision saved since then is left out, so its time is never lent to the older link."""
    linked = {h.entry_id: r.revision for h, r in rows if r.snapshot.get("values", {}).get("plan")}
    found: dict = {}
    last: dict = {}
    for rev in db.scalars(
        select(CareEntryRevision)
        .where(CareEntryRevision.journal_id == journal_id, CareEntryRevision.entry_id.in_(linked))
        .order_by(CareEntryRevision.entry_id, CareEntryRevision.revision)
    ):
        if rev.revision > linked[rev.entry_id]:
            continue
        values = rev.snapshot.get("values", {})
        link = (values.get("plan"), values.get("slot"))
        if last.get(rev.entry_id) != link:
            last[rev.entry_id] = link
            found[rev.entry_id] = identity.aware(rev.revised_at)
    return found


def as_doses(db, journal_id, rows) -> list[rules.Dose]:
    imported, linked = from_notes(db, journal_id, rows), link_times(db, journal_id, rows)
    return [
        dose_of(head, rev, linked.get(head.entry_id), head.entry_id in imported)
        for head, rev in rows
    ]


def recent_doses(db, journal_id, now, today):
    """Live medicine entries that can matter now, as ``{entry_id: (head, rev)}``."""
    rows = db.execute(
        care.pairs(journal_id).where(
            CareEntry.entry_type == "medicine",
            or_(
                CareEntryRevision.occurred_at > now - RECENT,
                CareEntryRevision.occurred_on >= today - timedelta(days=3),
                and_(
                    CareEntryRevision.occurrence_precision == "unknown",
                    CareEntry.confirmed_at > now - RECENT,
                ),
            ),
        )
    ).all()
    return {str(head.entry_id): (head, rev) for head, rev in rows}


def planned_vaccines(db, journal_id, zone, today):
    """Planned vaccines from two weeks before. An imported one counts too, by the owner's decision of 30 December
    2026, unless it is history (spec 136, B9)."""
    status = CareEntryRevision.snapshot[("values", "status")].as_string()
    rows = db.execute(
        care.pairs(journal_id).where(
            CareEntry.entry_type == "vaccine",
            status == "planned",
            CareEntryRevision.occurrence_precision != "unknown",
        )
    ).all()
    found = []
    history = past_imports(db, journal_id, rows, zone)
    for head, rev in rows:
        day = local_day(rev, zone)
        if head.entry_id in history:
            continue
        if rules.vaccine_due(day, today):
            found.append((head, rev, day))
    return sorted(found, key=lambda v: (v[2], str(v[0].entry_id)))


def weights(db, journal_id, zone):
    rows = db.execute(care.pairs(journal_id).where(CareEntry.entry_type == "growth")).all()
    found = []
    for _, rev in rows:
        grams = rev.snapshot.get("values", {}).get("weight_g")
        if grams and (rev.occurred_at or rev.occurred_on):
            day = (
                identity.aware(rev.occurred_at).astimezone(zone).date()
                if rev.occurred_at
                else rev.occurred_on
            )
            found.append((day, str(grams)))
    return found


def day_slots(plans, today, zone):
    """Yesterday's and today's reminders: a dose given just after midnight still finds its reminder."""
    return [
        slot
        for day in (today - timedelta(days=1), today)
        for plan in plans.values()
        for slot in rules.slots_of(plan, day, zone)
    ]


def overview(db, token, csrf, body: t.JournalOnly):
    """Everything both parents see: plans, the reminders of today and yesterday, and vaccines coming up."""
    current = care.authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(care.load_journal(db, body.journal_id).timezone)
    now = identity.now_utc()
    today = now.astimezone(zone).date()
    plans = load_plans(db, body.journal_id)
    rows = recent_doses(db, body.journal_id, now, today)
    doses = as_doses(db, body.journal_id, rows.values())
    slots = day_slots(plans, today, zone)
    unclear = rules.link_doses(slots, doses, zone)
    vaccines = planned_vaccines(db, body.journal_id, zone, today)
    first = min([today - timedelta(days=1), *(day for _, _, day in vaccines)])
    last = max([today, *(day for _, _, day in vaccines)])
    marks = load_marks(db, body.journal_id, first, last)
    grown = weights(db, body.journal_id, zone)
    people = care.names(
        db,
        {v.parent_id for p in plans.values() for v in p.versions}
        | {m.parent_id for m in marks.values()},
    )

    def cleared(subject, subject_id, day, slot):
        mark = marks.get((subject, subject_id, day, slot))
        return people.get(mark.parent_id) if mark and mark.action == "cleared" else None

    mentioned = {entry_id for slot in slots for entry_id in slot.doses}
    mentioned |= {dose.entry_id for dose, _ in unclear}
    shown_plans = []
    for plan in plans.values():
        version, checked = plan.now, plan.checked()
        checked_on = checked.written_at.astimezone(zone).date() if checked else None
        next_possible = rules.next_time(plan, doses, now, zone) if version.active else None
        if next_possible:
            mentioned |= set(next_possible.get("entry_ids", []))
            next_possible = {
                k: care.iso(v) if k in {"at", "last_at"} else v for k, v in next_possible.items()
            }
        newer = rules.newer_weight(version.content, checked_on, grown) if checked else None
        shown_plans.append(
            {
                "plan_id": plan.plan_id,
                "revision": version.revision,
                "active": version.active,
                "content": version.content,
                "written_by": people.get(version.parent_id),
                "written_at": care.iso(version.written_at),
                "checked": {"by": people.get(checked.parent_id), "on": checked_on.isoformat()}
                if checked
                else None,
                "course": rules.course(version.content, today, version.active),
                "next": next_possible,
                "newer_weight": {**newer, "on": newer["on"].isoformat()} if newer else None,
            }
        )
    reminders = []
    for slot in sorted(slots, key=lambda s: (s.due_at, s.version.content["name"], s.plan.plan_id)):
        by = cleared("plan", slot.plan.plan_id, slot.day, slot.label)
        if not (slot.current or slot.doses or by):
            continue  # a later change took it away before anybody answered it
        content = slot.version.content
        if slot.doses:
            status = "given"
        elif by:
            status = "cleared"
        elif slot.day < today:
            status = "not_recorded"
        else:
            status = "due" if slot.due_at <= now else "later"
        reminders.append(
            {
                "plan_id": slot.plan.plan_id,
                "revision": slot.plan.now.revision,
                **{k: content[k] for k in ("kind", "name", "amount", "unit") if k in content},
                "day": slot.day.isoformat(),
                "slot": slot.label,
                "status": status,
                "entry_ids": slot.doses,
                "cleared_by": by if status == "cleared" else None,
            }
        )
    vaccine_views = []
    for head, rev, day in vaccines:
        by = cleared("vaccine", str(head.entry_id), day, rules.DAY)
        mentioned.add(str(head.entry_id))
        vaccine_views.append(
            {
                "entry_id": str(head.entry_id),
                "revision": rev.revision,
                "day": day.isoformat(),
                "status": "cleared" if by else "due",
                "cleared_by": by,
            }
        )
    known = {**rows, **{str(h.entry_id): (h, r) for h, r, _ in vaccines}}
    entries = care.entry_views(db, body.journal_id, [known[i] for i in sorted(mentioned)])
    session.last_seen_at = now
    care.audit(db, user, "care.reminders_read", body.journal_id)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "today": today.isoformat(),
            "now": care.iso(now),
            "plans": sorted(
                shown_plans, key=lambda p: (p["content"]["name"].casefold(), p["plan_id"])
            ),
            "reminders": reminders,
            "vaccines": vaccine_views,
            "unclear": [
                {
                    "entry_id": dose.entry_id,
                    "choices": [
                        {
                            "plan_id": s.plan.plan_id,
                            "name": s.version.content["name"],
                            "slot": s.key,
                        }
                        for s in choices
                    ],
                }
                for dose, choices in unclear
            ],
            "entries": entries,
        },
    )


def save_plan(db, token, csrf, body: t.PlanRequest):
    """Write a new plan or its next version. A change on an old view is refused; the same request twice is one."""
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    session.last_seen_at = now
    plans = load_plans(db, body.journal_id)
    plan = plans.get(str(body.plan_id))
    content = body.content.canonical()
    revision = plan.now.revision if plan else 0
    if revision != body.expected_revision:
        if (
            plan
            and revision == body.expected_revision + 1
            and (plan.now.parent_id, plan.now.active, plan.now.content)
            == (user.id, body.active, content)
        ):
            care.audit(db, user, "care.plan_replayed", body.journal_id, plan_id=str(body.plan_id))
            return identity.Result(
                200, {"plan_id": str(body.plan_id), "revision": revision, "replayed": True}
            )
        return conflict("plan_changed", "This plan changed. Look at it again.")
    if plan is None and len(plans) >= MOST_PLANS:
        return conflict("too_many_plans", "The journal holds the most plans it can.")
    if plan and (plan.now.active, plan.now.content) == (body.active, content):
        return identity.Result(422, {"detail": "Nothing changed", "code": "no_change"})
    must_check = rules.needs_check(plan.now.content if plan else None, content)
    if must_check and not body.instruction_checked:
        return identity.Result(
            422,
            {
                "detail": "Say that you checked the instruction for this product",
                "code": "instruction_not_checked",
            },
        )
    db.add(
        CareMedicinePlan(
            journal_id=body.journal_id,
            plan_id=body.plan_id,
            revision=revision + 1,
            state="active" if body.active else "stopped",
            content=content,
            parent_id=user.id,
            written_at=now,
        )
    )
    db.flush()
    care.audit(
        db,
        user,
        "care.plan_written",
        body.journal_id,
        plan_id=str(body.plan_id),
        revision=revision + 1,
        state="active" if body.active else "stopped",
        instruction_checked=must_check,
    )
    return identity.Result(
        201, {"plan_id": str(body.plan_id), "revision": revision + 1, "replayed": False}
    )


def plan_history(db, token, csrf, body: t.PlanHistoryRequest):
    current = care.authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    plan = load_plans(db, body.journal_id).get(str(body.plan_id))
    if plan is None:
        return identity.Result(404, {"detail": "Not found"})
    people = care.names(db, {v.parent_id for v in plan.versions})
    session.last_seen_at = identity.now_utc()
    care.audit(db, user, "care.plan_history_read", body.journal_id, plan_id=plan.plan_id)
    return identity.Result(
        200,
        {
            "plan_id": plan.plan_id,
            "versions": [
                {
                    "revision": v.revision,
                    "active": v.active,
                    "content": v.content,
                    "written_by": people.get(v.parent_id),
                    "written_at": care.iso(v.written_at),
                }
                for v in plan.versions
            ],
        },
    )


def mark(db, token, csrf, body: t.ReminderMarkRequest):
    """Hide one reminder for both parents, or show it again. It records no dose."""
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(care.load_journal(db, body.journal_id).timezone)
    now = identity.now_utc()
    today = now.astimezone(zone).date()
    session.last_seen_at = now
    changed = conflict("reminder_changed", "This reminder changed. Look at it again.")
    if body.subject == "plan":
        plans = load_plans(db, body.journal_id)
        plan = plans.get(str(body.subject_id))
        if plan is None:
            return identity.Result(404, {"detail": "Not found"})
        slots = day_slots(plans, today, zone)
        rows = recent_doses(db, body.journal_id, now, today)
        rules.link_doses(slots, as_doses(db, body.journal_id, rows.values()), zone)
        slot = next(
            (
                s
                for s in slots
                if (s.plan.plan_id, s.day, s.label) == (plan.plan_id, body.day, body.slot)
            ),
            None,
        )
        if plan.now.revision != body.expected_revision or slot is None:
            return changed
        if body.action == "cleared" and not (slot.current or slot.doses):
            return changed
        if slot.doses and body.action == "cleared":
            return conflict("already_given", "A dose was already recorded for this reminder.")
    else:
        pair = care.load_pair(db, body.journal_id, body.subject_id)
        if pair is None or pair[0].entry_type != "vaccine":
            return identity.Result(404, {"detail": "Not found"})
        found = {
            (h.entry_id, r.revision, day)
            for h, r, day in planned_vaccines(db, body.journal_id, zone, today)
        }
        if (
            body.subject_id,
            body.expected_revision,
            body.day,
        ) not in found or body.slot != rules.DAY:
            return changed
    marks = load_marks(db, body.journal_id, body.day, body.day)
    latest = marks.get((body.subject, str(body.subject_id), body.day, body.slot))
    if (latest.action if latest else "restored") == body.action:
        return identity.Result(200, {"action": body.action, "replayed": True})
    newest = db.scalar(
        select(CareReminderMark.number)
        .where(CareReminderMark.journal_id == body.journal_id)
        .order_by(CareReminderMark.number.desc())
        .limit(1)
    )
    number = (newest or 0) + 1
    db.add(
        CareReminderMark(
            journal_id=body.journal_id,
            number=number,
            subject=body.subject,
            subject_id=body.subject_id,
            day=body.day,
            slot=body.slot,
            action=body.action,
            parent_id=user.id,
            marked_at=now,
        )
    )
    db.flush()
    care.audit(
        db,
        user,
        "care.reminder_marked",
        body.journal_id,
        subject=body.subject,
        subject_id=str(body.subject_id),
        action=body.action,
        number=number,
    )
    return identity.Result(201, {"action": body.action, "replayed": False})


def doses(db, token, csrf, body: t.DoseHistoryRequest):
    """Doses given and reminders cleared between two days, for one plan's medicine or for all."""
    current = care.authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(care.load_journal(db, body.journal_id).timezone)
    plans = load_plans(db, body.journal_id)
    plan = plans.get(str(body.plan_id)) if body.plan_id else None
    if body.plan_id and plan is None:
        return identity.Result(404, {"detail": "Not found"})
    start, _ = care.day_bounds(body.first, zone)
    _, end = care.day_bounds(body.last, zone)
    rows = db.execute(
        care.pairs(body.journal_id)
        .where(
            CareEntry.entry_type == "medicine",
            or_(
                and_(
                    CareEntryRevision.occurred_at >= start,
                    CareEntryRevision.occurred_at < end,
                ),
                and_(
                    CareEntryRevision.occurred_on >= body.first,
                    CareEntryRevision.occurred_on <= body.last,
                ),
            ),
        )
        .order_by(CareEntry.confirmed_at.desc(), CareEntry.entry_id)
    ).all()
    # A plan that changed product keeps the doses of the earlier one.
    named = {t.medicine_identity(v.content["name"]) for v in plan.versions} if plan else set()
    found = [
        (head, rev)
        for head, rev in rows
        if plan is None
        or rev.snapshot.get("values", {}).get("plan") == plan.plan_id
        or t.medicine_identity(rev.snapshot.get("values", {}).get("name")) in named
    ]
    found.sort(key=lambda p: (care.rank_of(p[1], zone), str(p[0].entry_id)), reverse=True)
    marks = [
        m
        for m in load_marks(db, body.journal_id, body.first, body.last).values()
        if m.subject == "plan"
        and m.action == "cleared"
        and (plan is None or str(m.subject_id) == plan.plan_id)
    ]
    marks.sort(key=lambda m: (m.day, m.slot, m.number), reverse=True)
    people = care.names(db, {m.parent_id for m in marks})
    session.last_seen_at = identity.now_utc()
    care.audit(db, user, "care.doses_read", body.journal_id)
    limit = care.LIST_LIMIT

    def name_then(m) -> str:
        """The medicine as the plan named it for that reminder."""
        of = plans[str(m.subject_id)]
        slot = next((s for s in rules.slots_of(of, m.day, zone) if s.label == m.slot), None)
        return (slot.version if slot else of.now).content["name"]

    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "first": body.first.isoformat(),
            "last": body.last.isoformat(),
            "given": care.entry_views(db, body.journal_id, found[:limit]),
            "cleared": [
                {
                    "name": name_then(m),
                    "day": m.day.isoformat(),
                    "slot": m.slot,
                    "by": people.get(m.parent_id),
                }
                for m in marks[:limit]
            ],
            "truncated": len(found) > limit or len(marks) > limit,
        },
    )


def export_rows(db, journal_id) -> tuple[list[dict], list[dict]]:
    """Every version of every plan and every mark, for the journal's one export file."""
    plans = load_plans(db, journal_id)
    marks = list(
        db.scalars(
            select(CareReminderMark)
            .where(CareReminderMark.journal_id == journal_id)
            .order_by(CareReminderMark.number)
        )
    )
    people = care.names(
        db,
        {v.parent_id for p in plans.values() for v in p.versions} | {m.parent_id for m in marks},
    )
    return (
        [
            {
                "plan_id": plan.plan_id,
                "revision": v.revision,
                "active": v.active,
                "content": v.content,
                "parent": people.get(v.parent_id),
                "written_at": care.iso(v.written_at),
            }
            for plan in plans.values()
            for v in plan.versions
        ],
        [
            {
                "number": m.number,
                "subject": m.subject,
                "subject_id": str(m.subject_id),
                "day": m.day.isoformat(),
                "slot": m.slot,
                "action": m.action,
                "parent": people.get(m.parent_id),
                "marked_at": care.iso(m.marked_at),
            }
            for m in marks
        ],
    )
