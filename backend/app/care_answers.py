"""Specs 144 and 149: the reads behind a question, the handover and the page for the doctor.

Access and audit are those of ``care_journal``. Nothing is written but one audit row, which names neither the question
nor the answer. The entries never reach a model.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_

from app import care_facts as facts
from app import care_journal as care
from app import care_medicines, care_questions, care_reminders, identity
from app import care_types as t
from app.models import CareEntry, CareEntryRevision

MOST = 4000
SHOWN = 20


def load(
    db,
    journal_id,
    since: datetime | None = None,
    first: date | None = None,
    entry_type: str | None = None,
):
    """Live entries as facts, newest first, with whether older ones were left out."""
    query = care.pairs(journal_id)
    if entry_type is not None:
        query = query.where(CareEntry.entry_type == entry_type)
    if since is not None:
        query = query.where(
            or_(
                CareEntryRevision.occurred_at >= since,
                and_(
                    CareEntryRevision.occurred_at.is_(None), CareEntryRevision.occurred_on >= first
                ),
            )
        )
    rows = db.execute(
        # Entries without a time come first, so that only older entries with a time can be left out.
        query.order_by(
            CareEntryRevision.occurred_at.desc().nulls_first(),
            CareEntry.confirmed_at.desc(),
            CareEntry.entry_id,
        ).limit(MOST + 1)
    ).all()
    known = {str(head.entry_id): (head, rev) for head, rev in rows[:MOST]}
    imported = care.imported_among(db, journal_id, [head.entry_id for head, _ in rows[:MOST]])
    found = [
        facts.Fact(
            entry_id,
            head.entry_type,
            identity.aware(rev.occurred_at) if rev.occurred_at else None,
            rev.occurred_on,
            rev.snapshot.get("values", {}),
            entry_id in imported,
        )
        for entry_id, (head, rev) in known.items()
    ]
    return found, known, len(rows) > MOST


def opened(db, token, csrf, journal_id):
    current = care.authority(db, token, csrf, journal_id)
    if isinstance(current, identity.Result):
        return current
    zone = ZoneInfo(care.load_journal(db, journal_id).timezone)
    return current[0], current[1], zone, identity.now_utc()


def next_dose(db, journal_id, name: str, now: datetime, zone: ZoneInfo) -> str:
    """Only what a parent's own instruction gives (spec 140), and only for exactly one active plan."""
    today = now.astimezone(zone).date()
    wanted = t.medicine_identity(name)
    plans = [
        p
        for p in care_reminders.load_plans(db, journal_id).values()
        if p.now.active and p.identity == wanted
    ]
    if len(plans) != 1:
        return ""
    rows = care_reminders.recent_doses(db, journal_id, now, today)
    doses = care_reminders.as_doses(db, journal_id, rows.values())
    found = care_medicines.next_time(plans[0], doses, now, zone)
    if found is None or found["state"] not in ("waiting", "over"):
        return ""
    at = found["at"].astimezone(zone)
    day = "" if at.date() == today else f" on {at.date().isoformat()}"
    return f" By the instruction you saved, the next one is possible from {at:%H:%M}{day}."


def ask(db, token, csrf, body: t.AskRequest, reading: dict | None = None):
    """``reading`` holds the request a local model made of the question, or why it could not (spec 143)."""
    current = opened(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session, zone, now = current
    reader = (reading or {}).get("reader")
    request = care_questions.by_rules(body.text) or care_questions.checked(
        (reading or {}).get("request") or {}, body.text
    )
    advice = care_questions.asks_advice(body.text)
    ids: list[str] = []
    entries: list[dict] = []
    cut = False
    if not request:
        text = (
            "Butler tells what was recorded and gives no advice."
            if advice
            else "I can't answer that yet."
        ) + f" You can ask {care_questions.EXAMPLES}."
    else:
        period = care_questions.period_of(request, now, zone)
        # A night needs the evening before the period.
        since = period.start - timedelta(days=2) if period.start else None
        found, known, cut = load(
            db,
            body.journal_id,
            since,
            since.astimezone(zone).date() if since else None,
            None if request["type"] == "any" else request["type"],
        )
        seen_from = None
        if cut:
            times = [f.at for f in found if f.at is not None]
            start = min(times) if times else now
            # Entries of this very moment can be left out too, so the answer is partial whatever its period is.
            seen_from = start.astimezone(zone).date()
            if period.start is None or period.start < start:
                said = period.said if period.start else f"since {seen_from}"
                period = facts.Period(said, start, period.end)
        answer = facts.answer(request, found, period, now, zone, seen_from)
        text, ids = answer.text, answer.entry_ids
        if advice:
            text = f"Butler does not advise. {text}"
        if request["type"] == "medicine" and request["want"] == "last" and "name" in request:
            text += next_dose(db, body.journal_id, request["name"], now, zone)
        if seen_from:
            text += (
                f" This answer is partial: only the latest {MOST} entries were read, back to {seen_from}."
                " There may be more."
            )
        entries = care.entry_views(db, body.journal_id, [known[i] for i in ids[-SHOWN:]])
    session.last_seen_at = now
    care.audit(db, user, "care.question_answered", body.journal_id, answered=bool(request))
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "understood": bool(request),
            "text": text,
            "used": len(ids),
            "entries": entries,
            "reader": reader,
        },
    )


def handover(db, token, csrf, body: t.HandoverRequest):
    """What happened since a moment in the last three days, on one screen."""
    current = opened(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, _, zone, now = current
    since = body.since
    if not now - timedelta(days=3) <= since <= now:
        return identity.Result(422, {"detail": "Choose a time in the last three days"})
    due = care_reminders.overview(db, token, csrf, t.JournalOnly(journal_id=body.journal_id))
    if due.status != 200:
        return due
    coming = [
        {
            "name": " ".join(str(r[k]) for k in ("name", "amount", "unit") if k in r),
            "said": "due now"
            if r["status"] == "due"
            else f"later today{'' if r['slot'] == 'day' else ' at ' + r['slot']}",
        }
        for r in due.payload["reminders"]
        if r["status"] in ("due", "later")
    ]
    # The last of each kind can be older than the handover, so a week is read.
    start = now - timedelta(days=7)
    found, _, cut = load(db, body.journal_id, start, start.astimezone(zone).date())
    sections = facts.handover(found, since, now, zone, coming)
    care.audit(db, user, "care.handover_read", body.journal_id)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "since": care.iso(since),
            "now": care.iso(now),
            "sections": [{"title": s["title"], "lines": s["lines"]} for s in sections],
            "truncated": cut,
        },
    )


def doctor(db, token, csrf, body: t.DoctorRequest):
    """The rows of the printed page. Butler keeps no copy; the audit holds the period only."""
    current = opened(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session, zone, now = current
    last = now.astimezone(zone).date()
    first = last - timedelta(days=body.days - 1)
    # The first night of the period began the evening before.
    start = datetime.combine(first - timedelta(days=2), time(), tzinfo=zone)
    found, _, cut = load(db, body.journal_id, start, start.date())
    session.last_seen_at = now
    care.audit(db, user, "care.doctor_page_read", body.journal_id, days=body.days)
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "from": first.isoformat(),
            "to": last.isoformat(),
            "timezone": zone.key,
            "sections": facts.doctor(found, body.parts, first, last, now, zone),
            "truncated": cut,
        },
    )
