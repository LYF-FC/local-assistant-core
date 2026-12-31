"""Spec 146: what a spoken correction would change, for the parent to see first.

Access and audit are those of ``care_journal``. Nothing is written but one audit row. The change itself is the existing
correction or void, which the parent confirms and which refuses when the entry moved on in between.
"""

import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_

from app import care_changes as changes
from app import care_journal as care
from app import care_types as t
from app import identity
from app.care_changes import Change, Item
from app.care_proposals import blank_proposal
from app.models import CareEntry, CareEntryRevision

MOST = 500
UNCLEAR = (
    "Butler did not understand which entry you mean, so nothing was changed. Name one entry with one time, "
    "or open it in the journal."
)


def recent(db, journal_id, user_id, now, zone):
    """The entries of the last 48 hours, by when they happened, and what was saved in the last ten minutes."""
    since = now - timedelta(hours=changes.HOURS)
    rows = db.execute(
        care.pairs(journal_id)
        .where(
            or_(
                CareEntryRevision.occurred_at >= since,
                and_(
                    CareEntryRevision.occurred_at.is_(None),
                    CareEntryRevision.occurred_on >= since.astimezone(zone).date(),
                ),
                CareEntry.confirmed_at >= now - timedelta(minutes=changes.JUST_SAVED_MINUTES),
            )
        )
        .order_by(CareEntry.confirmed_at.desc(), CareEntry.entry_id)
        .limit(MOST)
    ).all()
    items = [
        Item(
            str(head.entry_id),
            head.entry_type,
            identity.aware(rev.occurred_at) if rev.occurred_at else None,
            rev.occurred_on,
            rev.snapshot.get("values", {}),
            identity.aware(head.confirmed_at),
            head.actor_id == user_id,
        )
        for head, rev in rows
    ]
    return items, {str(head.entry_id): (head, rev) for head, rev in rows}


def again(db, journal_id, user_id, item: Item, option: changes.Option):
    """Another dose that could be the same one, once this entry is corrected (R8)."""
    if item.type != "medicine":
        return None
    at = option.at or item.at
    if at is None:
        return None
    return care.find_candidate(
        db,
        journal_id,
        user_id,
        item.type,
        t.Resolved("exact", at, None, "correction"),
        option.values or item.values,
        exclude=uuid.UUID(item.entry_id),
    )


def said(change: Change, found: changes.Found, options: list) -> str:
    if found.unclear:
        return UNCLEAR
    if change.action == "remove":
        if not found.items:
            return "No entry of the last two days fits. Nothing was changed."
        return "Remove this entry?" if len(options) == 1 else "Which entry should be removed?"
    if not found.items:
        return (
            "No entry of the last two days fits. Nothing was changed."
            if change.target
            else "Nothing was saved by you in the last ten minutes. Say which entry you mean."
        )
    if not options:
        return "Butler did not understand the new value. Open the entry to change it."
    return "Change this entry?" if len(options) == 1 else "Which one do you mean?"


def propose(db, token, csrf, body: t.DraftRequest, change: Change):
    current = care.authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    zone = ZoneInfo(care.load_journal(db, body.journal_id).timezone)
    now = session.last_seen_at = identity.now_utc()
    items, known = recent(db, body.journal_id, user.id, now, zone)
    found = changes.find(change, items, now, zone)
    proposals, options, shown = [], [], [i.entry_id for i in found.items]
    understood = bool(found.items) and change.action != "copy"
    if change.action == "copy" and found.items:
        item = found.items[0]
        occurrence = {"precision": "exact"}
        resolved = t.resolve_occurrence(t.OccurrenceInput.model_validate(occurrence), now)
        twin = care.find_candidate(db, body.journal_id, user.id, item.type, resolved, item.values)
        shown = [item.entry_id]
        proposals = [
            {
                **blank_proposal(1, body.text),
                "type": item.type,
                "occurrence": occurrence,
                "values": item.values,
                "status": "clear",
                "question": None,
                "possible_duplicate": care.one_view(db, body.journal_id, twin) if twin else None,
                "at_once": False,
            }
        ]
    elif change.action != "copy":
        for item in found.items:
            made = (
                changes.after(item, change, now, zone)
                if change.action == "correct"
                else [changes.Option(item.entry_id)]
            )
            for option in made[: changes.MOST_OPTIONS]:
                other = (
                    again(db, body.journal_id, user.id, item, option)
                    if change.action == "correct"
                    else None
                )
                options.append(
                    {
                        "entry": care.one_view(db, body.journal_id, known[item.entry_id]),
                        "values": option.values,
                        "occurrence": {"precision": "exact", "at": care.iso(option.at)}
                        if option.at
                        else None,
                        "warning": option.warning,
                        "again": care.one_view(db, body.journal_id, other) if other else None,
                    }
                )
        # Not understood: the entries are still shown, so that one can be opened.
        if not options:
            options = [
                {
                    "entry": care.one_view(db, body.journal_id, known[item.entry_id]),
                    "values": None,
                    "occurrence": None,
                    "warning": None,
                    "again": None,
                }
                for item in found.items
            ]
            understood = False
    text = (
        "No entry of the last two days fits. Nothing was copied."
        if change.action == "copy" and not found.unclear
        else said(change, found, options if understood else [])
    )
    care.audit(
        db,
        user,
        "care.change_proposed",
        body.journal_id,
        entities=[uuid.UUID(e) for e in shown],
        action=change.action,
    )
    return identity.Result(
        200,
        {
            "journal_id": str(body.journal_id),
            "proposals": proposals,
            "reader": None,
            "at_once_key": None,
            "change": None
            if proposals
            else {
                "action": change.action,
                "duplicate": change.duplicate,
                "text": text + (" Only the latest five are shown." if found.more else ""),
                "understood": understood,
                "options": options[: changes.MOST_OPTIONS],
            },
        },
    )
