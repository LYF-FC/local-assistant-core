"""Spec 121: the parent-only childcare journal service (typed capture, review, timeline).

Access is two-part and checked on every request, and again inside a write transaction after the
journal lock is held: the caller holds the ``parents_child`` scope **and** an active membership of the
named journal. Household access and ``technical_admin`` give nothing. Call inside a transaction and
commit before releasing a result. Confirmation and correction serialise per journal with a PostgreSQL
transaction advisory lock that operator revocation takes too, so a revocation committed first wins.

Nothing here stores capture text; audit metadata carries identifiers only, never values or notes.
"""

import hashlib
import hmac
import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, or_, select, text
from sqlalchemy.orm import aliased

from app import care_foods, care_nights, care_proposals, identity
from app import care_types as t
from app.models import (
    AuthSession,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    CareFoodDecision,
    CareJournal,
    CareJournalMember,
    User,
)

SCOPE = "parents_child"
LIST_LIMIT = 200
FOOD_LIMIT = 5000
NIGHT_LIMIT = 1500
VOID = "typed_void"


def iso(value: datetime) -> str:
    return identity.aware(value).astimezone(UTC).isoformat().replace("+00:00", "Z")


def lock_journal(db, journal_id: uuid.UUID) -> None:
    """Exclusive per-journal lock shared by runtime confirmation and operator membership writers."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(CAST(:ns AS integer), CAST(:key AS integer))"),
            {"ns": t.LOCK_NAMESPACE, "key": t.lock_key(journal_id)},
        )


def member_allowed(db, user: User, journal_id: uuid.UUID) -> bool:
    if SCOPE not in identity.memberships(db, user):
        return False
    row = db.get(CareJournalMember, (journal_id, user.id), populate_existing=True)
    return row is not None and row.active


def authority(db, token, csrf, journal_id: uuid.UUID | None, *, write: bool = False):
    """Return ``(user, session)`` or an ``identity.Result`` refusal. Never reveals which check failed."""
    if not token or not 40 <= len(token) <= 128:
        return identity.denied(db, 401, "care.session_denied")
    user_id = db.scalar(
        select(AuthSession.user_id).where(AuthSession.token_hash == identity.digest(token))
    )
    if user_id is None:
        return identity.denied(db, 401, "care.session_denied")
    postgres = db.get_bind().dialect.name == "postgresql"
    if postgres:
        db.execute(text("SET LOCAL lock_timeout='2s'"))
        db.execute(text("SET LOCAL statement_timeout='5s'"))
        if db.scalar(text("SHOW transaction_isolation")) != "read committed":
            return identity.Result(503, {"detail": "Journal unavailable"})
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    current = identity.resolve(db, token, refresh_session=True) if user and user.is_active else None
    if current is None or current[0].id != user_id:
        return identity.denied(db, 401, "care.session_denied")
    session = current[1]
    if (
        not csrf
        or len(csrf) > 128
        or not hmac.compare_digest(session.csrf_hash, identity.digest(csrf))
    ):
        return identity.denied(db, 403, "care.csrf_denied", user=user)
    if journal_id is not None:
        if write:
            # Refuse a stranger before queueing on the lock, then decide again once it is held.
            if not member_allowed(db, user, journal_id):
                return identity.denied(db, 403, "care.access_denied", user=user, scope=SCOPE)
            lock_journal(db, journal_id)
        if not member_allowed(db, user, journal_id):
            return identity.denied(db, 403, "care.access_denied", user=user, scope=SCOPE)
    return user, session


def audit(db, user, event, journal_id, *, entities=None, **extra):
    identity.audit(
        db,
        event,
        "success",
        user=user,
        scope=SCOPE,
        entity_type="care_journal",
        entity=str(journal_id),
        metadata={"entry_ids": [str(e) for e in entities or []], **extra},
    )


# --- views ------------------------------------------------------------------------------------


def pairs(journal_id: uuid.UUID, *, voided: bool = False):
    """Each entry with its current revision. A voided entry is left out unless ``voided`` is set."""
    query = (
        select(CareEntry, CareEntryRevision)
        .join(
            CareEntryRevision,
            and_(
                CareEntryRevision.journal_id == CareEntry.journal_id,
                CareEntryRevision.entry_id == CareEntry.entry_id,
                CareEntryRevision.revision == CareEntry.current_revision,
            ),
        )
        .where(CareEntry.journal_id == journal_id)
    )
    return query if voided else query.where(CareEntryRevision.source != VOID)


def occurrence_view(rev: CareEntryRevision) -> dict:
    return {
        "precision": rev.occurrence_precision,
        "at": iso(rev.occurred_at) if rev.occurred_at else None,
        "on": rev.occurred_on.isoformat() if rev.occurred_on else None,
        "source": rev.occurrence_source,
    }


def names(db, ids) -> dict:
    ids = set(ids)
    if not ids:
        return {}
    return {
        row.id: {"id": str(row.id), "display_name": row.display_name}
        for row in db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))
    }


def entry_views(db, journal_id: uuid.UUID, rows) -> list[dict]:
    rows = list(rows)
    if not rows:
        return []
    entry_ids = [head.entry_id for head, _ in rows]
    authors: dict = {}
    for entry_id, actor_id in db.execute(
        select(CareEntryRevision.entry_id, CareEntryRevision.actor_id)
        .where(
            CareEntryRevision.journal_id == journal_id, CareEntryRevision.entry_id.in_(entry_ids)
        )
        .order_by(CareEntryRevision.revision)
    ):
        authors.setdefault(entry_id, [])
        if actor_id not in authors[entry_id]:
            authors[entry_id].append(actor_id)
    people = names(db, {a for v in authors.values() for a in v} | {h.actor_id for h, _ in rows})
    return [
        {
            "id": str(head.entry_id),
            "journal_id": str(head.journal_id),
            "type": head.entry_type,
            "revision": rev.revision,
            "occurrence": occurrence_view(rev),
            "values": rev.snapshot.get("values", {}),
            "note": rev.snapshot.get("note"),
            "voided": rev.source == VOID,
            "void_reason": rev.snapshot.get("void_reason"),
            "entered_at": iso(head.confirmed_at),
            "updated_at": iso(rev.revised_at),
            "actor": people.get(head.actor_id),
            "contributors": [people[a] for a in authors.get(head.entry_id, []) if a in people],
        }
        for head, rev in rows
    ]


# Kept as "how", not as a "kind": a kind says that the entry was imported (see ``imported_among``).
AT_ONCE = "saved_at_once"


def public_provenance(value) -> dict | None:
    """The part of an import provenance record a parent sees: where in the note, never the line key."""
    if isinstance(value, dict) and value.get("how") == AT_ONCE:
        return {"kind": AT_ONCE}
    if not isinstance(value, dict) or value.get("kind") != "note_import":
        return None
    return {
        "kind": "note_import",
        "paragraph": value.get("paragraph"),
        "reading": value.get("reading"),
    }


def load_pair(db, journal_id, entry_id, *, voided: bool = False):
    query = pairs(journal_id, voided=voided).where(CareEntry.entry_id == entry_id)
    row = db.execute(query).first()
    return None if row is None else (row[0], row[1])


def one_view(db, journal_id, pair) -> dict:
    return entry_views(db, journal_id, [pair])[0]


def snapshot_of(entry_type: str, values: dict, note, provenance: dict | None = None) -> dict:
    snapshot = {"type": entry_type, "values": values}
    if note is not None:
        snapshot["note"] = note
    if provenance is not None:
        snapshot["provenance"] = provenance
    return snapshot


# --- duplicates -------------------------------------------------------------------------------


def repeat_medicine(existing: dict, incoming: dict) -> bool:
    """Same medicine under any known name, or a name missing: it cannot be told apart from a double entry."""
    before, now = (t.medicine_identity(values.get("name")) for values in (existing, incoming))
    return before is None or now is None or before == now


REVIEWED = "reviewed_json"


def from_reviewed_source(entry_id, source: str):
    """Whether the entry itself was written by an import of this reviewed note (spec 136, slice B)."""
    first = aliased(CareEntryRevision)
    return exists().where(
        first.journal_id == CareEntry.journal_id,
        first.entry_id == entry_id,
        first.revision == 1,
        first.snapshot["provenance"]["format"].as_string() == REVIEWED,
        first.snapshot["provenance"]["source_sha256"].as_string() == source,
    )


def find_candidate(
    db,
    journal_id,
    user_id,
    entry_type: str,
    resolved: t.Resolved,
    values: dict | None = None,
    *,
    any_actor: bool = False,
    reviewed_source: str | None = None,
    exclude: uuid.UUID | None = None,
):
    """Best likely duplicate to ask about (open question Q1, owner decision C9, spec 130).

    The other parent's entry of the same type within 30 minutes (exact) or on the same date
    (date-only); and, for medicine only, either parent's exact entry within 4 hours when it is the
    same medicine or a name is missing. The closest in time comes first. It is only ever a question.
    A note import (open question Q11) also counts the importing parent's own entries in the first
    window (``any_actor``). Entries of one reviewed note were already told apart by a parent, so its
    import does not ask about the ones it saved before (``reviewed_source``). Another note is always checked.
    """
    base = pairs(journal_id).where(CareEntry.entry_type == entry_type)
    if exclude is not None:  # an entry that is being corrected is not its own duplicate
        base = base.where(CareEntry.entry_id != exclude)
    if reviewed_source is not None:
        base = base.where(~from_reviewed_source(CareEntry.entry_id, reviewed_source))
    others = [] if any_actor else [CareEntry.actor_id != user_id]
    if resolved.precision == "exact" and resolved.at is not None:
        window = timedelta(minutes=t.MERGE_WINDOW_MINUTES)
        exact = CareEntryRevision.occurrence_precision == "exact"
        rows = db.execute(
            base.where(
                *others,
                exact,
                CareEntryRevision.occurred_at >= resolved.at - window,
                CareEntryRevision.occurred_at <= resolved.at + window,
            ).limit(50)
        ).all()
        if entry_type == "medicine":
            window = timedelta(hours=t.MEDICINE_WINDOW_HOURS)
            given = db.execute(
                base.where(
                    exact,
                    CareEntryRevision.occurred_at >= resolved.at - window,
                    CareEntryRevision.occurred_at <= resolved.at + window,
                )
            ).all()
            rows += [
                r for r in given if repeat_medicine(r[1].snapshot.get("values", {}), values or {})
            ]
        if not rows:
            return None
        rows.sort(
            key=lambda r: (abs(identity.aware(r[1].occurred_at) - resolved.at), str(r[0].entry_id))
        )
    elif resolved.precision == "date_only":
        rows = db.execute(
            base.where(
                *others,
                CareEntryRevision.occurrence_precision == "date_only",
                CareEntryRevision.occurred_on == resolved.on,
            )
            .order_by(CareEntry.entry_id)
            .limit(1)
        ).all()
        if not rows:
            return None
    else:
        return None
    return rows[0][0], rows[0][1]


def same_occurrence(rev: CareEntryRevision, resolved: t.Resolved) -> bool:
    at = identity.aware(rev.occurred_at) if rev.occurred_at else None
    return (rev.occurrence_precision, at, rev.occurred_on) == (
        resolved.precision,
        resolved.at,
        resolved.on,
    )


def resolved_from(rev: CareEntryRevision) -> t.Resolved:
    return t.Resolved(
        rev.occurrence_precision,
        identity.aware(rev.occurred_at) if rev.occurred_at else None,
        rev.occurred_on,
        rev.occurrence_source,
    )


def judge(item: t.ConfirmItem, resolved: t.Resolved, candidate):
    """Return ``(problem, plan)`` for one item against its current candidate. Reads only."""
    decision = item.duplicate_decision
    if candidate is None:
        if decision is not None:
            return {"code": "stale_decision", "candidate": None}, None
        return None, {"kind": "new"}
    head, rev = candidate
    if decision is None:
        return {"code": "decision_required", "candidate": candidate}, None
    if decision.candidate_id != head.entry_id or decision.candidate_revision != rev.revision:
        return {"code": "stale_decision", "candidate": candidate}, None
    if decision.decision == "different":
        return None, {"kind": "new"}
    existing = rev.snapshot.get("values", {})
    conflicts = [
        {"field": key, "existing": existing[key], "incoming": value}
        for key, value in item.values.items()
        if key in existing and existing[key] != value
    ]
    existing_note = rev.snapshot.get("note")
    if item.note is not None and existing_note is not None and item.note != existing_note:
        conflicts.append({"field": "note", "existing": existing_note, "incoming": item.note})
    take_time = False
    if item.occurrence.explicit and not same_occurrence(rev, resolved):
        if rev.occurrence_source == "entry_time":
            take_time = True  # an explicit time overrides a default entry time
        else:
            conflicts.append(
                {
                    "field": "occurrence",
                    "existing": occurrence_view(rev),
                    "incoming": resolved.as_view(),
                }
            )
    open_conflicts = [c for c in conflicts if c["field"] not in decision.resolutions]
    if open_conflicts:
        return {
            "code": "conflicts_require_review",
            "candidate": candidate,
            "conflicts": conflicts,
        }, None
    return None, {"kind": "merge", "candidate": candidate, "take_time": take_time}


def merged_state(item: t.ConfirmItem, resolved: t.Resolved, plan: dict):
    head, rev = plan["candidate"]
    resolutions = item.duplicate_decision.resolutions
    existing = rev.snapshot.get("values", {})
    values = dict(existing)
    for key, value in item.values.items():
        if key not in existing or resolutions.get(key) == "use_incoming":
            values[key] = value
    existing_note = rev.snapshot.get("note")
    note = existing_note
    if item.note is not None and (
        existing_note is None or resolutions.get("note") == "use_incoming"
    ):
        note = item.note
    use_time = plan["take_time"] or resolutions.get("occurrence") == "use_incoming"
    return t.canonical_values(head.entry_type, values), note, use_time


# --- operations -------------------------------------------------------------------------------


def day_bounds(day: date, zone: ZoneInfo):
    start = datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    return start, end


def load_journal(db, journal_id) -> CareJournal:
    return db.get(CareJournal, journal_id)


def journals(db, token, csrf):
    current = authority(db, token, csrf, None)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    if SCOPE not in identity.memberships(db, user):
        return identity.denied(db, 403, "care.access_denied", user=user, scope=SCOPE)
    rows = db.execute(
        select(CareJournal)
        .join(CareJournalMember, CareJournalMember.journal_id == CareJournal.id)
        .where(CareJournalMember.user_id == user.id, CareJournalMember.active.is_(True))
        .order_by(CareJournal.id)
    ).scalars()
    items = [{"id": str(j.id), "timezone": j.timezone} for j in rows]
    if not items:
        return identity.denied(db, 403, "care.access_denied", user=user, scope=SCOPE)
    session.last_seen_at = identity.now_utc()
    return identity.Result(200, {"journals": items})


def rank_of(rev: CareEntryRevision, zone: ZoneInfo) -> datetime:
    """When an entry happened, for ordering: its instant, or the start of its day if only the date is known."""
    if rev.occurred_at is not None:
        return identity.aware(rev.occurred_at)
    return datetime.combine(rev.occurred_on, time.min, tzinfo=zone).astimezone(UTC)


def last_happened(db, journal_id, zone: ZoneInfo, now: datetime) -> dict:
    """Per type, the live entry that happened last (C10). Entries not yet happened (an appointment
    ahead) and entries with an unknown time are not "last happened"."""
    kinds = db.scalars(pairs(journal_id).with_only_columns(CareEntry.entry_type).distinct()).all()
    today = now.astimezone(zone).date()
    ahead = now + timedelta(minutes=t.FUTURE_TOLERANCE_MINUTES)
    found = {}
    for kind in sorted(kinds):
        base = pairs(journal_id).where(CareEntry.entry_type == kind)
        if kind == "vaccine":  # a planned one has not happened, even once its day has passed
            status = CareEntryRevision.snapshot[("values", "status")].as_string()
            base = base.where(or_(status.is_(None), status != "planned"))
        rows = db.execute(
            base.where(
                CareEntryRevision.occurrence_precision == "exact",
                CareEntryRevision.occurred_at <= ahead,
            )
            .order_by(CareEntryRevision.occurred_at.desc(), CareEntry.entry_id.desc())
            .limit(1)
        ).all()
        rows += db.execute(
            base.where(
                CareEntryRevision.occurrence_precision == "date_only",
                CareEntryRevision.occurred_on <= today,
            )
            .order_by(CareEntryRevision.occurred_on.desc(), CareEntry.entry_id.desc())
            .limit(1)
        ).all()
        if rows:
            best = max(rows, key=lambda r: (rank_of(r[1], zone), str(r[0].entry_id)))
            found[kind] = (best[0], best[1])
    return found


def day_emoji(dated) -> dict | None:
    """The day's one emoji (spec 139). If two were saved at the same moment, the one written last counts."""
    found = [p for p in dated if p[1].snapshot.get("values", {}).get("day_emoji")]
    if not found:
        return None
    head, rev = max(found, key=lambda p: (identity.aware(p[1].revised_at), str(p[0].entry_id)))
    return {
        "emoji": rev.snapshot["values"]["day_emoji"],
        "entry_id": str(head.entry_id),
        "revision": rev.revision,
    }


def cap(db, query):
    """Rows of a list query, and whether it was cut at ``LIST_LIMIT`` (C11)."""
    rows = db.execute(query.limit(LIST_LIMIT + 1)).all()
    return rows[:LIST_LIMIT], len(rows) > LIST_LIMIT


def timeline(db, token, csrf, body: t.TimelineRequest):
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    journal = load_journal(db, body.journal_id)
    zone = ZoneInfo(journal.timezone)
    now = identity.now_utc()
    today = now.astimezone(zone).date()
    day = body.day or today
    start, end = day_bounds(day, zone)
    base = pairs(journal.id)
    exact, cut_exact = cap(
        db,
        base.where(
            CareEntryRevision.occurrence_precision == "exact",
            CareEntryRevision.occurred_at >= start,
            CareEntryRevision.occurred_at < end,
        ).order_by(CareEntryRevision.occurred_at, CareEntry.entry_id),
    )
    dated, cut_dated = cap(
        db,
        base.where(
            CareEntryRevision.occurrence_precision == "date_only",
            CareEntryRevision.occurred_on == day,
        ).order_by(CareEntry.confirmed_at, CareEntry.entry_id),
    )
    unknown, cut_unknown = cap(
        db,
        base.where(
            CareEntryRevision.occurrence_precision == "unknown",
            CareEntry.confirmed_at >= start,
            CareEntry.confirmed_at < end,
        ).order_by(CareEntry.confirmed_at, CareEntry.entry_id),
    )
    last = last_happened(db, journal.id, zone, now)
    newest = max(
        last.values(), key=lambda p: (rank_of(p[1], zone), str(p[0].entry_id)), default=None
    )
    # Voided entries sit where they were recorded, apart from the live ones, so either parent can
    # open their history.
    gone, cut_gone = cap(
        db,
        pairs(journal.id, voided=True)
        .where(
            CareEntryRevision.source == VOID,
            or_(
                and_(
                    CareEntryRevision.occurrence_precision == "exact",
                    CareEntryRevision.occurred_at >= start,
                    CareEntryRevision.occurred_at < end,
                ),
                and_(
                    CareEntryRevision.occurrence_precision == "date_only",
                    CareEntryRevision.occurred_on == day,
                ),
                and_(
                    CareEntryRevision.occurrence_precision == "unknown",
                    CareEntry.confirmed_at >= start,
                    CareEntry.confirmed_at < end,
                ),
            ),
        )
        .order_by(CareEntryRevision.revised_at, CareEntry.entry_id),
    )
    session.last_seen_at = now
    audit(db, user, "care.timeline_read", journal.id)
    return identity.Result(
        200,
        {
            "journal": {"id": str(journal.id), "timezone": journal.timezone},
            "day": day.isoformat(),
            "day_emoji": day_emoji(dated),
            "today": today.isoformat(),
            "now": iso(now),
            "entries": entry_views(db, journal.id, exact),
            "date_only": entry_views(db, journal.id, dated),
            "uncertain": entry_views(db, journal.id, unknown),
            "voided": entry_views(db, journal.id, gone),
            "latest": entry_views(db, journal.id, [newest])[0] if newest else None,
            "latest_by_type": dict(
                zip(last, entry_views(db, journal.id, last.values()), strict=True)
            ),
            "truncated": {
                "entries": cut_exact,
                "date_only": cut_dated,
                "uncertain": cut_unknown,
                "voided": cut_gone,
            },
        },
    )


def food_facts(db, journal_id, zone: ZoneInfo):
    """What the food rules need, from live entries and the decisions: ``(meals, symptoms, choices, cut_meals, cut_symptoms)``."""

    def rows(kind):
        """The newest entries of a type up to the limit, oldest first, and whether older ones were left out."""
        found = db.execute(
            pairs(journal_id)
            .where(CareEntry.entry_type == kind)
            .order_by(CareEntry.confirmed_at.desc(), CareEntry.entry_id.desc())
            .limit(FOOD_LIMIT + 1)
        ).all()
        dated = [
            (
                head,
                identity.aware(rev.occurred_at).astimezone(zone).date()
                if rev.occurred_at
                else rev.occurred_on,
                rev.snapshot.get("values", {}),
            )
            for head, rev in reversed(found[:FOOD_LIMIT])
        ]
        return dated, len(found) > FOOD_LIMIT

    fed, cut_meals = rows("feeding")
    noted, cut_symptoms = rows("symptom")
    meals = [
        care_foods.Meal(day, values.get("foods", []), values.get("meal") == "lunch")
        for _, day, values in fed
    ]
    symptoms = [
        care_foods.Symptom(
            day, identity.aware(head.confirmed_at), str(head.entry_id), values.get("name")
        )
        for head, day, values in noted
        if day
    ]
    choices = {}
    for row in db.scalars(
        select(CareFoodDecision)
        .where(CareFoodDecision.journal_id == journal_id)
        .order_by(CareFoodDecision.number)
    ):
        choices[care_foods.food_identity(row.food_name)] = care_foods.Choice(
            row.food_name, row.action, row.number, identity.aware(row.decided_at)
        )
    return meals, symptoms, choices, cut_meals, cut_symptoms


def foods(db, token, csrf, body: t.JournalOnly):
    """Spec 134: which foods were eaten and when, and the follow-ups. Nothing is stored or recommended."""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(load_journal(db, body.journal_id).timezone)
    now = identity.now_utc()
    meals, symptoms, choices, cut_meals, cut_symptoms = food_facts(db, body.journal_id, zone)
    result = care_foods.overview(meals, symptoms, choices, complete=not cut_meals)
    for held in (*result["paused"], *result["excluded"]):
        held["since"] = held.pop("decided_at").astimezone(zone).date().isoformat()
    session.last_seen_at = now
    audit(db, user, "care.foods_read", body.journal_id)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "today": now.astimezone(zone).date().isoformat(),
            **result,
            "truncated": cut_meals or cut_symptoms,
        },
    )


def decide_food(db, token, csrf, body: t.FoodDecisionRequest):
    """Spec 134 slice B: either parent pauses, resumes, leaves out or brings back a food. Appends one row.

    The parent must have seen the current state: a decision or a symptom that arrived since is answered with 409.
    Sending the same decision again changes nothing.
    """
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    zone = ZoneInfo(load_journal(db, body.journal_id).timezone)
    meals, symptoms, choices, cut_meals, _ = food_facts(db, body.journal_id, zone)
    key = care_foods.food_identity(body.food)
    eaten = care_foods.gather(meals)
    states = care_foods.standing(eaten, symptoms, choices, complete=not cut_meals)
    if key not in states:
        return identity.Result(404, {"detail": "Food not found"})
    state, reaction = states[key]
    before = choices.get(key)
    session.last_seen_at = now
    if (before.number if before else 0) != body.expected_decision:
        latest = db.get(CareFoodDecision, (body.journal_id, before.number)) if before else None
        earlier = [
            row.number
            for row in db.scalars(
                select(CareFoodDecision).where(CareFoodDecision.journal_id == body.journal_id)
            )
            if care_foods.food_identity(row.food_name) == key and row is not latest
        ]
        if (
            latest is not None
            and (latest.parent_id, latest.action) == (user.id, body.action)
            and latest.symptom_entry_id == body.symptom_id
            and max(earlier, default=0) == body.expected_decision
        ):
            audit(db, user, "care.food_decision_replayed", body.journal_id, number=latest.number)
            return identity.Result(
                200, {"decision": latest.number, "action": latest.action, "replayed": True}
            )
        return identity.Result(
            409, {"detail": "This food changed. Look at it again.", "code": "food_changed"}
        )
    if (reaction.entry_id if reaction else None) != (
        str(body.symptom_id) if body.symptom_id else None
    ) or body.action not in care_foods.NEXT[state]:
        return identity.Result(
            409, {"detail": "This food changed. Look at it again.", "code": "food_changed"}
        )
    number = max((c.number for c in choices.values()), default=0) + 1
    db.add(
        CareFoodDecision(
            journal_id=body.journal_id,
            number=number,
            food_name=eaten[key].name if key in eaten else before.name,
            action=body.action,
            parent_id=user.id,
            decided_at=now,
            symptom_entry_id=body.symptom_id,
        )
    )
    db.flush()
    # The food is not named here: the number leads to it in the journal.
    audit(
        db,
        user,
        "care.food_decided",
        body.journal_id,
        entities=[body.symptom_id] if body.symptom_id else [],
        action=body.action,
        number=number,
    )
    return identity.Result(201, {"decision": number, "action": body.action, "replayed": False})


def vaccines(db, token, csrf, body: t.JournalOnly):
    """Spec 138: every live vaccine entry, given ones newest first and planned ones soonest first. No advice."""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(load_journal(db, body.journal_id).timezone)
    now = identity.now_utc()
    rows, cut = cap(
        db,
        pairs(body.journal_id)
        .where(CareEntry.entry_type == "vaccine")
        .order_by(CareEntry.confirmed_at.desc(), CareEntry.entry_id),
    )

    def when(pair):
        rev = pair[1]
        dated = rev.occurred_at is not None or rev.occurred_on is not None
        return dated, rank_of(rev, zone) if dated else now, str(pair[0].entry_id)

    planned, given = [], []
    for row in rows:
        pair = (row[0], row[1])
        values = pair[1].snapshot.get("values", {})
        (planned if t.is_planned("vaccine", values) else given).append(pair)
    given.sort(key=when, reverse=True)  # undated ones last
    planned.sort(key=lambda pair: (not when(pair)[0], *when(pair)[1:]))
    session.last_seen_at = now
    audit(db, user, "care.vaccines_read", body.journal_id)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "today": now.astimezone(zone).date().isoformat(),
            "given": entry_views(db, body.journal_id, given),
            "planned": entry_views(db, body.journal_id, planned),
            "truncated": cut,
        },
    )


def imported_among(db, journal_id, entry_ids: list[uuid.UUID]) -> set[str]:
    """Entries that came from an imported note (spec 141, R13).

    An import writes the same revision sources as a parent. Only the provenance of the first revision tells them
    apart, and a later correction does not make the entry typed.
    """
    found = db.scalars(
        select(CareEntryRevision.entry_id).where(
            CareEntryRevision.journal_id == journal_id,
            CareEntryRevision.entry_id.in_(entry_ids),
            CareEntryRevision.revision == 1,
            CareEntryRevision.snapshot["provenance"]["kind"].as_string().is_not(None),
        )
    )
    return {str(i) for i in found}


def nights(db, token, csrf, body: t.JournalOnly):
    """Spec 141: last night, nights to look at, and typical values over 7 and 28 days. Nothing is stored."""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(load_journal(db, body.journal_id).timezone)
    now = identity.now_utc()
    today = now.astimezone(zone).date()
    start, end = care_nights.window(today, zone)
    rows = db.execute(
        pairs(body.journal_id)
        .where(
            CareEntry.entry_type == "sleep",
            or_(
                and_(CareEntryRevision.occurred_at >= start, CareEntryRevision.occurred_at < end),
                and_(
                    CareEntryRevision.occurred_on >= today - timedelta(days=28),
                    CareEntryRevision.occurred_on <= today,
                ),
            ),
        )
        .order_by(CareEntryRevision.occurred_at.desc(), CareEntry.entry_id)
        .limit(NIGHT_LIMIT + 1)
    ).all()
    if len(rows) > NIGHT_LIMIT:
        return identity.Result(422, {"detail": "Too many sleep entries to work out the nights"})
    known = {str(head.entry_id): (head, rev) for head, rev in rows}
    imported = imported_among(db, body.journal_id, [head.entry_id for head, _ in rows])
    entries = []
    for entry_id, (_, rev) in known.items():
        values = rev.snapshot.get("values", {})
        entries.append(
            care_nights.Sleep(
                entry_id,
                identity.aware(rev.occurred_at) if rev.occurred_at else None,
                values.get("phase"),
                values.get("part"),
                values.get("duration_min"),
                rev.occurred_on,
                entry_id in imported,
            )
        )
    found, problems, onset = care_nights.build(entries, now)
    care_nights.add_wakings(found, entries, zone)
    # The first evening of the window may belong to a night that began before it: no question is raised there.
    problems = [p for p in problems if p.at >= now - timedelta(days=7)]

    def view(night) -> dict:
        return {
            "wake_date": night.end.astimezone(zone).date().isoformat(),
            "start": iso(night.start),
            "end": iso(night.end),
            "midpoint": iso(night.middle),
            "span_min": night.minutes,
            "awake_min": night.awake,
            "wakings": len(night.wakings),
            "entry_ids": [*night.entry_ids, *night.wakings, *night.repeats],
        }

    shown = [view(n) for n in sorted(found, key=lambda n: n.end, reverse=True)]
    mentioned = {i for n in shown for i in n["entry_ids"]} | {
        i for p in problems for i in p.entry_ids
    }
    session.last_seen_at = now
    audit(db, user, "care.nights_read", body.journal_id)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "today": today.isoformat(),
            "asleep_since": iso(onset.at) if onset else None,
            "nights": shown,
            "to_check": [{"reason": p.reason, "entry_ids": list(p.entry_ids)} for p in problems],
            "trends": care_nights.trends(care_nights.typed_nights(entries, now), today, zone),
            "entries": entry_views(db, body.journal_id, [known[i] for i in sorted(mentioned)]),
        },
    )


def draft_allowed(db, token, csrf, body: t.DraftRequest):
    """Before a local model is asked (spec 143): may this parent use this journal, and in which timezone is it?"""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    said = noted_at(db, body)
    if said is False:
        return identity.Result(404, {"detail": "Not found"})
    zone = load_journal(db, body.journal_id).timezone
    return identity.Result(200, {"timezone": zone, "said_at": said})


def noted_at(db, body):
    """When a text from the list was said; ``None`` for any other text, ``False`` for a note that is closed."""
    if getattr(body, "note_id", None) is None:
        return None
    from app import care_captures  # it builds on this module

    return care_captures.said_at(db, body.journal_id, body.note_id) or False


def draft(db, token, csrf, body: t.DraftRequest, reading: dict | None = None):
    """Proposals for the text. ``reading`` is what a local model and the rules made of it, or says why the rules alone
    read it (spec 143)."""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    journal = load_journal(db, body.journal_id)
    now = identity.now_utc()
    said = noted_at(db, body)
    if said is False:
        return identity.Result(404, {"detail": "Not found"})
    # A note is read as of the moment it was said: "just now" and "at 3" mean then.
    session.last_seen_at, now = now, said or now
    reading = reading or {}
    proposals = reading.get("proposals")
    if proposals is None:
        proposals = care_proposals.propose(body.text, now, ZoneInfo(journal.timezone))
    for proposal in proposals:
        proposal["possible_duplicate"] = None
        unconfirmed = proposal.pop("model_only", False)
        proposal["at_once"] = False
        if said and proposal["occurrence"] == {"precision": "exact"}:
            proposal["occurrence"] = {"precision": "exact", "at": iso(said)}
        for option in (proposal.get("when_question") or {}).get("options", []) if said else []:
            if option["occurrence"] == {"precision": "exact"}:
                option["occurrence"] = {"precision": "exact", "at": iso(said)}
        if proposal["status"] != "clear":
            continue
        resolved = t.resolve_occurrence(
            t.OccurrenceInput.model_validate(proposal["occurrence"]), now
        )
        found = find_candidate(
            db, journal.id, user.id, proposal["type"], resolved, proposal["values"]
        )
        if found:
            proposal["possible_duplicate"] = one_view(db, journal.id, found)
        # Spec 145: ready for a save without a tap, if this parent switched that on.
        proposal["at_once"] = (
            not said
            and not found
            and not unconfirmed
            and t.fits_at_once(proposal["type"], resolved, now)
        )
    reader = reading.get("reader")
    audit(db, user, "care.draft_proposed", journal.id, **({"reader": reader} if reader else {}))
    return identity.Result(
        200,
        {
            "journal_id": str(journal.id),
            "proposals": proposals,
            "reader": reader,
            "at_once_key": None if said else t.once_key(now),
        },
    )


def problem_view(db, journal_id, index, item, problem) -> dict:
    result = {"index": index, "ref": item.ref, "code": problem["code"], "candidate": None}
    if problem.get("candidate"):
        result["candidate"] = one_view(db, journal_id, problem["candidate"])
    if "conflicts" in problem:
        result["conflicts"] = problem["conflicts"]
    return result


def receipt_payload(db, receipt: CareConfirmationReceipt, *, replayed: bool) -> dict:
    ids = [uuid.UUID(e) for e in receipt.entry_ids]
    found = {
        head.entry_id: (head, rev)
        for head, rev in db.execute(
            pairs(receipt.journal_id).where(CareEntry.entry_id.in_(ids))
        ).all()
    }
    return {
        "replayed": replayed,
        "receipt": {
            "submission_key": receipt.submission_key,
            "confirmed_at": iso(receipt.confirmed_at),
            "entry_ids": list(receipt.entry_ids),
        },
        "entries": entry_views(db, receipt.journal_id, [found[i] for i in ids if i in found]),
    }


def replay(db, session, user, journal_id, key: str, digest: str, now):
    """The stored receipt for a retry, a 409 when the key was used for another payload, else ``None``."""
    receipt = db.get(CareConfirmationReceipt, (journal_id, user.id, key), populate_existing=True)
    if receipt is None:
        return None
    if not hmac.compare_digest(receipt.payload_digest, digest):
        return identity.Result(
            409,
            {
                "detail": "This submission key was already used for a different request",
                "code": "submission_key_payload_changed",
            },
        )
    session.last_seen_at = now
    audit(
        db,
        user,
        "care.confirm_replayed",
        journal_id,
        entities=[uuid.UUID(e) for e in receipt.entry_ids],
    )
    return identity.Result(200, receipt_payload(db, receipt, replayed=True))


def find_receipt(db, token, csrf, body: t.ReceiptRequest):
    """Whether this parent's save with this key was done, and if not, whether it still can be.

    Both this and ``confirm`` read the clock while they hold the journal's lock. Once the end in the key has passed here, a
    request that comes later is refused there: "not saved" is then final. Before that it is only "not yet".
    """
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    receipt = db.get(CareConfirmationReceipt, (body.journal_id, user.id, body.submission_key))
    now = session.last_seen_at = identity.now_utc()
    audit(db, user, "care.save_checked", body.journal_id, found=receipt is not None)
    if receipt is None:
        left = min(t.seconds_left(body.submission_key, now), t.AT_ONCE_SECONDS)
        # Rounded up, and never zero while the save can still be made.
        return identity.Result(200, {"saved": False, "wait_seconds": max(0, int(left) + 1)})
    return identity.Result(200, receipt_payload(db, receipt, replayed=True))


def confirm(db, token, csrf, body: t.ConfirmRequest):
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    digest = t.payload_digest(body.journal_id, [item.canonical() for item in body.items])
    stored = replay(db, session, user, body.journal_id, body.submission_key, digest, now)
    if stored is not None:
        return stored
    if not body.at_once:
        return apply_items(
            db, user, session, body.journal_id, body.submission_key, digest, body.items, now
        )
    if not 0 <= t.seconds_left(body.submission_key, now) <= t.AT_ONCE_SECONDS:
        return identity.Result(
            422, {"detail": "This took too long. Check before saving", "code": "too_late"}
        )
    for index, item in enumerate(body.items):
        resolved = t.resolve_occurrence(item.occurrence, now)
        if item.duplicate_decision or item.note or not t.fits_at_once(item.type, resolved, now):
            return identity.Result(
                422,
                {
                    "detail": "This entry has to be checked before saving",
                    "code": "check_first",
                    "index": index,
                },
            )
    # A possible duplicate still comes back as a question, as for any entry.
    return apply_items(
        db,
        user,
        session,
        body.journal_id,
        body.submission_key,
        digest,
        body.items,
        now,
        provenance=[{"how": AT_ONCE}] * len(body.items),
        extra={"at_once": True},
    )


def apply_items(
    db,
    user,
    session,
    journal_id,
    key: str,
    digest: str,
    items: list[t.ConfirmItem],
    now,
    *,
    provenance: list[dict | None] | None = None,
    any_actor: bool = False,
    reviewed_source: str | None = None,
    event: str = "care.entries_confirmed",
    extra: dict | None = None,
):
    """Judge every item against committed entries and write all of them, a receipt and one audit row.

    Call with the journal lock held and access already proved. ``provenance`` lines up with ``items``.
    """
    provenance = provenance or [None] * len(items)
    today = now.astimezone(ZoneInfo(load_journal(db, journal_id).timezone)).date()
    plans, problems, merging = [], [], set()
    for index, item in enumerate(items):
        resolved = t.resolve_occurrence(item.occurrence, now)
        if t.future_problem(item.type, resolved, now, today, item.values):
            return identity.Result(
                422,
                {
                    "detail": "That time is in the future",
                    "code": "occurrence_in_future",
                    "index": index,
                },
            )
        candidate = find_candidate(
            db,
            journal_id,
            user.id,
            item.type,
            resolved,
            item.values,
            any_actor=any_actor,
            reviewed_source=reviewed_source,
        )
        problem, plan = judge(item, resolved, candidate)
        if problem:
            problems.append(problem_view(db, journal_id, index, item, problem))
            continue
        if plan["kind"] == "merge":
            target = plan["candidate"][0].entry_id
            if target in merging:
                return identity.Result(
                    422,
                    {
                        "detail": "Two items cannot complete the same event",
                        "code": "duplicate_target",
                    },
                )
            merging.add(target)
        plans.append((item, resolved, plan, provenance[index]))
    if problems:
        shown = [
            uuid.UUID(p["candidate"]["id"]) for p in problems if p.get("candidate") is not None
        ]
        session.last_seen_at = now
        audit(
            db,
            user,
            "care.confirm_review_read",
            journal_id,
            entities=shown,
            codes=sorted({p["code"] for p in problems}),
        )
        return identity.Result(
            409,
            {
                "detail": "Review needed before saving",
                "code": problems[0]["code"],
                "items": problems,
            },
        )
    entry_ids, merged_ids = [], []
    for item, resolved, plan, proof in plans:
        if plan["kind"] == "new":
            entry_id = uuid.uuid4()
            db.add(
                CareEntry(
                    journal_id=journal_id,
                    entry_id=entry_id,
                    entry_type=item.type,
                    occurrence_precision=resolved.precision,
                    occurred_at=resolved.at,
                    occurred_on=resolved.on,
                    actor_id=user.id,
                    confirmed_at=now,
                    current_revision=1,
                )
            )
            db.flush()
            db.add(
                CareEntryRevision(
                    journal_id=journal_id,
                    entry_id=entry_id,
                    revision=1,
                    actor_id=user.id,
                    revised_at=now,
                    source="typed_entry",
                    occurrence_precision=resolved.precision,
                    occurred_at=resolved.at,
                    occurred_on=resolved.on,
                    occurrence_source=resolved.source,
                    snapshot=snapshot_of(item.type, item.values, item.note, proof),
                )
            )
        else:
            head, rev = plan["candidate"]
            values, note, use_time = merged_state(item, resolved, plan)
            kept = resolved if use_time else resolved_from(rev)
            entry_id = head.entry_id
            db.add(
                CareEntryRevision(
                    journal_id=journal_id,
                    entry_id=entry_id,
                    revision=rev.revision + 1,
                    actor_id=user.id,
                    revised_at=now,
                    source="typed_merge",
                    occurrence_precision=kept.precision,
                    occurred_at=kept.at,
                    occurred_on=kept.on,
                    occurrence_source=kept.source,
                    snapshot=snapshot_of(head.entry_type, values, note, proof),
                )
            )
            db.flush()
            head.current_revision = rev.revision + 1
            merged_ids.append(entry_id)
        db.flush()
        entry_ids.append(entry_id)
    receipt = CareConfirmationReceipt(
        journal_id=journal_id,
        parent_id=user.id,
        submission_key=key,
        payload_digest=digest,
        entry_ids=[str(e) for e in entry_ids],
        confirmed_at=now,
    )
    db.add(receipt)
    db.flush()
    session.last_seen_at = now
    audit(
        db,
        user,
        event,
        journal_id,
        entities=entry_ids,
        merged=len(merged_ids),
        **(extra or {}),
    )
    return identity.Result(201, receipt_payload(db, receipt, replayed=False))


def read_entry(db, token, csrf, entry_id: uuid.UUID, body: t.JournalOnly):
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    pair = load_pair(db, body.journal_id, entry_id)
    if pair is None:
        return identity.Result(404, {"detail": "Not found"})
    session.last_seen_at = identity.now_utc()
    audit(db, user, "care.entry_read", body.journal_id, entities=[entry_id])
    return identity.Result(200, one_view(db, body.journal_id, pair))


def history(db, token, csrf, entry_id: uuid.UUID, body: t.JournalOnly):
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    if load_pair(db, body.journal_id, entry_id, voided=True) is None:
        return identity.Result(404, {"detail": "Not found"})
    revisions = list(
        db.scalars(
            select(CareEntryRevision)
            .where(
                CareEntryRevision.journal_id == body.journal_id,
                CareEntryRevision.entry_id == entry_id,
            )
            .order_by(CareEntryRevision.revision)
        )
    )
    people = names(db, {r.actor_id for r in revisions})
    session.last_seen_at = identity.now_utc()
    audit(db, user, "care.history_read", body.journal_id, entities=[entry_id])
    return identity.Result(
        200,
        {
            "entry_id": str(entry_id),
            "revisions": [
                {
                    "revision": r.revision,
                    "source": r.source,
                    "actor": people.get(r.actor_id),
                    "revised_at": iso(r.revised_at),
                    "occurrence": occurrence_view(r),
                    "values": r.snapshot.get("values", {}),
                    "note": r.snapshot.get("note"),
                    "provenance": public_provenance(r.snapshot.get("provenance")),
                    "voided": r.source == VOID,
                    "void_reason": r.snapshot.get("void_reason"),
                }
                for r in revisions
            ],
        },
    )


def stale_or_voided(db, session, user, journal_id, entry_id, pair, expected_revision):
    """Refuse a voided entry or an out-of-date revision; ``None`` means go ahead."""
    rev = pair[1]
    if rev.source == VOID:
        return identity.Result(409, {"detail": "This entry was voided", "code": "entry_voided"})
    if rev.revision != expected_revision:
        session.last_seen_at = identity.now_utc()
        audit(db, user, "care.revision_conflict_read", journal_id, entities=[entry_id])
        return identity.Result(
            409,
            {
                "detail": "This entry changed. Review the current version.",
                "code": "revision_conflict",
                "current": one_view(db, journal_id, pair),
            },
        )
    return None


def correct(db, token, csrf, entry_id: uuid.UUID, body: t.CorrectRequest):
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    pair = load_pair(db, body.journal_id, entry_id, voided=True)
    if pair is None:
        return identity.Result(404, {"detail": "Not found"})
    head, rev = pair
    refused = stale_or_voided(
        db, session, user, body.journal_id, entry_id, pair, body.expected_revision
    )
    if refused is not None:
        return refused
    now = identity.now_utc()
    existing = rev.snapshot.get("values", {})
    cleared = set(body.clear_values or ())
    if not cleared <= t.field_names(head.entry_type):
        return identity.Result(422, {"detail": "Invalid request"})
    kept = {k: v for k, v in existing.items() if k not in cleared}
    try:
        values = t.canonical_values(head.entry_type, {**kept, **(body.values or {})})
    except ValueError:
        return identity.Result(422, {"detail": "Invalid request"})
    note = None if body.clear_note else rev.snapshot.get("note")
    if body.note is not None:
        note = body.note
    occurrence = resolved_from(rev)
    if body.occurrence is not None:
        occurrence = t.resolve_occurrence(body.occurrence, now, correction=True)
    if body.occurrence is not None or head.entry_type == "vaccine":
        # A planned vaccine marked as given must also get a day that has come (spec 138).
        zone = ZoneInfo(load_journal(db, body.journal_id).timezone)
        today = now.astimezone(zone).date()
        if t.future_problem(head.entry_type, occurrence, now, today, values):
            return identity.Result(
                422, {"detail": "That time is in the future", "code": "occurrence_in_future"}
            )
    if values == existing and note == rev.snapshot.get("note") and same_occurrence(rev, occurrence):
        return identity.Result(422, {"detail": "Nothing changed", "code": "no_change"})
    number = rev.revision + 1
    db.add(
        CareEntryRevision(
            journal_id=body.journal_id,
            entry_id=entry_id,
            revision=number,
            actor_id=user.id,
            revised_at=now,
            source="typed_correction",
            occurrence_precision=occurrence.precision,
            occurred_at=occurrence.at,
            occurred_on=occurrence.on,
            occurrence_source=occurrence.source,
            snapshot=snapshot_of(head.entry_type, values, note),
        )
    )
    db.flush()
    head.current_revision = number
    db.flush()
    session.last_seen_at = now
    audit(db, user, "care.entry_corrected", body.journal_id, entities=[entry_id], revision=number)
    return identity.Result(
        200, one_view(db, body.journal_id, load_pair(db, body.journal_id, entry_id))
    )


def void(db, token, csrf, entry_id: uuid.UUID, body: t.VoidRequest):
    """Withdraw an entry by appending a final revision. Nothing is deleted; history keeps it all."""
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    pair = load_pair(db, body.journal_id, entry_id, voided=True)
    if pair is None:
        return identity.Result(404, {"detail": "Not found"})
    head, rev = pair
    refused = stale_or_voided(
        db, session, user, body.journal_id, entry_id, pair, body.expected_revision
    )
    if refused is not None:
        return refused
    now = identity.now_utc()
    number = rev.revision + 1
    # The void keeps what it withdrew (values and note) so the timeline of voided entries can say what
    # they were; the earlier revisions are untouched.
    snapshot = snapshot_of(
        head.entry_type, rev.snapshot.get("values", {}), rev.snapshot.get("note")
    )
    snapshot.update(voided=True, void_reason=body.reason)
    db.add(
        CareEntryRevision(
            journal_id=body.journal_id,
            entry_id=entry_id,
            revision=number,
            actor_id=user.id,
            revised_at=now,
            source=VOID,
            occurrence_precision=rev.occurrence_precision,
            occurred_at=rev.occurred_at,
            occurred_on=rev.occurred_on,
            occurrence_source=rev.occurrence_source,
            snapshot=snapshot,
        )
    )
    db.flush()
    head.current_revision = number
    db.flush()
    session.last_seen_at = now
    audit(db, user, "care.entry_voided", body.journal_id, entities=[entry_id], revision=number)
    return identity.Result(200, {"entry_id": str(entry_id), "voided": True, "revision": number})


EXPORT_FORMAT = "butler-care-journal-export"
EXPORT_VERSION = 1


def export_bytes(document: dict) -> bytes:
    """The one file: canonical JSON (sorted keys, no spaces) and a final newline, so equal data is equal bytes."""
    return t.canonical_json(document) + b"\n"


def export_document(db, journal: CareJournal) -> tuple[dict, dict[str, int]]:
    """The journal's one file and its counts, from the database as it is now. The caller holds the journal lock.

    The operator's full erase (spec 142) builds the same file, to be sure that a parent holds all of it.
    """
    heads = list(
        db.scalars(
            select(CareEntry)
            .where(CareEntry.journal_id == journal.id)
            .order_by(CareEntry.confirmed_at, CareEntry.entry_id)
        )
    )
    revisions: dict = {}
    for rev in db.scalars(
        select(CareEntryRevision)
        .where(CareEntryRevision.journal_id == journal.id)
        .order_by(CareEntryRevision.entry_id, CareEntryRevision.revision)
    ):
        revisions.setdefault(rev.entry_id, []).append(rev)
    receipts = list(
        db.scalars(
            select(CareConfirmationReceipt)
            .where(CareConfirmationReceipt.journal_id == journal.id)
            .order_by(
                CareConfirmationReceipt.confirmed_at,
                CareConfirmationReceipt.parent_id,
                CareConfirmationReceipt.submission_key,
            )
        )
    )
    decisions = list(
        db.scalars(
            select(CareFoodDecision)
            .where(CareFoodDecision.journal_id == journal.id)
            .order_by(CareFoodDecision.number)
        )
    )
    people = names(
        db,
        {h.actor_id for h in heads}
        | {r.actor_id for revs in revisions.values() for r in revs}
        | {r.parent_id for r in receipts}
        | {d.parent_id for d in decisions},
    )
    from app import care_captures, care_reminders  # they build on this module

    plans, marks = care_reminders.export_rows(db, journal.id)
    notes = care_captures.export_rows(db, journal.id)
    document = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "journal": {"id": str(journal.id), "timezone": journal.timezone},
        "entries": [
            {
                "id": str(head.entry_id),
                "type": head.entry_type,
                "entered_at": iso(head.confirmed_at),
                "actor": people.get(head.actor_id),
                "current_revision": head.current_revision,
                "voided": any(r.source == VOID for r in revisions.get(head.entry_id, [])),
                "revisions": [
                    {
                        "revision": r.revision,
                        "source": r.source,
                        "actor": people.get(r.actor_id),
                        "revised_at": iso(r.revised_at),
                        "occurrence": occurrence_view(r),
                        "values": r.snapshot.get("values", {}),
                        "note": r.snapshot.get("note"),
                        "provenance": public_provenance(r.snapshot.get("provenance")),
                        "voided": r.source == VOID,
                        "void_reason": r.snapshot.get("void_reason"),
                    }
                    for r in revisions.get(head.entry_id, [])
                ],
            }
            for head in heads
        ],
        "receipts": [
            {
                "submission_key": r.submission_key,
                "parent": people.get(r.parent_id),
                "confirmed_at": iso(r.confirmed_at),
                "entry_ids": list(r.entry_ids),
            }
            for r in receipts
        ],
        "food_decisions": [
            {
                "number": d.number,
                "food": d.food_name,
                "action": d.action,
                "parent": people.get(d.parent_id),
                "decided_at": iso(d.decided_at),
                "symptom_entry_id": str(d.symptom_entry_id) if d.symptom_entry_id else None,
            }
            for d in decisions
        ],
        "medicine_plans": plans,
        "reminder_marks": marks,
        "notes_to_check": notes,
    }
    counts = {
        "entry_count": len(heads),
        "revision_count": sum(len(v) for v in revisions.values()),
        "receipt_count": len(receipts),
        "food_decision_count": len(decisions),
        "plan_version_count": len(plans),
        "reminder_mark_count": len(marks),
        "note_to_check_count": len(notes),
    }
    return document, counts


def export_journal(db, token, csrf, body: t.JournalOnly):
    """Everything the caller can already read in one journal: every confirmed entry (voided ones too) with
    its full revision history, the confirmation receipts, the food decisions, the medicine plans and the cleared
    reminders. Draft text is never stored, so it cannot be
    in the file. Takes the journal lock, like a write, so a revocation committed first refuses the export
    and the audit row is committed before the file is released. The file carries no export time."""
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    document, counts = export_document(db, load_journal(db, body.journal_id))
    session.last_seen_at = identity.now_utc()
    # Counts and a digest of the file, never entry ids, values or notes.
    audit(
        db,
        user,
        "care.journal_exported",
        body.journal_id,
        **counts,
        export_sha256=hashlib.sha256(export_bytes(document)).hexdigest(),
    )
    return identity.Result(200, document)
