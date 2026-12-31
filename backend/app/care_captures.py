"""Spec 148 step B: a text said to a phone waits in a list until a parent checks it.

A key in an iPhone Shortcut is weaker than a sign-in, so it can do one thing: add a text to that list. It reads nothing,
and a text is no entry until a signed-in parent saves it. Keys are kept as hashes and carry the stamp of the database
they were made with, so that an older backup cannot bring an ended key back. Everything else uses the ordinary session.
"""

import re
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import func, select, text, update

from app import care_journal as care
from app import care_types as t
from app import identity
from app.care_model import database_stamp
from app.models import CareCapture, CareCaptureKey, User

KEY = re.compile(r"bcap_[A-Za-z0-9_-]{43}")
MOST_KEYS = 6  # in use, for one journal
MOST_A_DAY = 60
KEPT_DAYS = 7
SAME_SECONDS = 120
REFUSED = {"said": "Butler did not take the note. Open Butler and check the key of this phone."}


def secret_of(header: str | None) -> str | None:
    """The key of an ``Authorization: Bearer`` header, or nothing."""
    kind, _, value = (header or "").partition(" ")
    value = value.strip()
    return value if kind.lower() == "bearer" and KEY.fullmatch(value) else None


def cleaned(value: str) -> str:
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", value).strip()


def expire(db, journal_id, now) -> None:
    """Texts nobody checked for a week lose their words. The row stays, so that it can be said how many."""
    db.execute(
        update(CareCapture)
        .where(
            CareCapture.journal_id == journal_id,
            CareCapture.state == "open",
            CareCapture.said_at < now - timedelta(days=KEPT_DAYS),
        )
        .values(state="expired", text=None, closed_at=now)
        .execution_options(synchronize_session=False)
    )


def add(db, header: str | None, body: t.NoteRequest) -> identity.Result:
    """The one thing a key can do. Every refusal of a key looks the same, and an unknown one leaves no row."""
    secret = secret_of(header)
    row = secret and db.scalar(
        select(CareCaptureKey).where(CareCaptureKey.secret_sha256 == identity.digest(secret))
    )
    if not row:
        return identity.Result(401, REFUSED)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout='2s'"))
        db.execute(text("SET LOCAL statement_timeout='5s'"))
    user = db.scalar(
        select(User)
        .where(User.id == row.parent_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    care.lock_journal(db, row.journal_id)
    db.refresh(row)
    if (
        row.ended_at is not None
        or row.stamp != database_stamp(db)
        or user is None
        or not user.is_active
        or not care.member_allowed(db, user, row.journal_id)
    ):
        return identity.Result(401, REFUSED)
    said = cleaned(body.text)
    if not said:
        return identity.Result(422, {"said": "Butler heard nothing. Say it again."})
    now = identity.now_utc()
    expire(db, row.journal_id, now)
    mine = (CareCapture.journal_id == row.journal_id, CareCapture.key_id == row.key_id)
    # The phone sends again when the answer was lost. The same words within two minutes are the same note.
    again = db.scalar(
        select(CareCapture.capture_id).where(
            *mine,
            CareCapture.text == said,
            CareCapture.said_at >= now - timedelta(seconds=SAME_SECONDS),
        )
    )
    if again is not None:
        return identity.Result(200, {"said": "Noted, to check."})
    today = db.scalar(
        select(func.count())
        .select_from(CareCapture)
        .where(*mine, CareCapture.said_at >= now - timedelta(days=1))
    )
    if today >= MOST_A_DAY:
        return identity.Result(
            429, {"said": "This phone sent too many notes today. Open Butler instead."}
        )
    capture = CareCapture(
        journal_id=row.journal_id,
        capture_id=uuid.uuid4(),
        key_id=row.key_id,
        said_at=now,
        text=said,
        state="open",
    )
    db.add(capture)
    db.flush()
    care.audit(db, user, "care.note_captured", row.journal_id, entities=[capture.capture_id])
    return identity.Result(201, {"said": "Noted, to check."})


# --- with a session -------------------------------------------------------------------------------


def view(db, journal_id, now) -> dict:
    keys = {
        k.key_id: k
        for k in db.scalars(select(CareCaptureKey).where(CareCaptureKey.journal_id == journal_id))
    }
    stamp = database_stamp(db)
    open_rows = db.scalars(
        select(CareCapture)
        .where(CareCapture.journal_id == journal_id, CareCapture.state == "open")
        .order_by(CareCapture.said_at, CareCapture.capture_id)
        .limit(200)
    ).all()
    gone = db.scalar(
        select(func.count())
        .select_from(CareCapture)
        .where(
            CareCapture.journal_id == journal_id,
            CareCapture.state == "expired",
            CareCapture.closed_at >= now - timedelta(days=KEPT_DAYS),
        )
    )
    people = care.names(db, {k.parent_id for k in keys.values()})
    working = [k for k in keys.values() if k.ended_at is None and k.stamp == stamp]
    return {
        "journal_id": str(journal_id),
        "notes": [
            {
                "id": str(c.capture_id),
                "text": c.text,
                "said_at": care.iso(c.said_at),
                "parent": people.get(keys[c.key_id].parent_id),
                "phone": keys[c.key_id].label,
            }
            for c in open_rows
        ],
        "removed_unchecked": gone,
        "keys": [
            {
                "id": str(k.key_id),
                "label": k.label,
                "parent": people.get(k.parent_id),
                "created_at": care.iso(k.created_at),
            }
            for k in sorted(working, key=lambda k: (identity.aware(k.created_at), str(k.key_id)))
        ],
    }


def listing(db, token, csrf, body: t.JournalOnly):
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = session.last_seen_at = identity.now_utc()
    expire(db, body.journal_id, now)
    care.audit(db, user, "care.notes_read", body.journal_id)
    return identity.Result(200, view(db, body.journal_id, now))


def make_key(db, token, csrf, body: t.NewKeyRequest):
    """The secret is in this one answer and nowhere else."""
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = session.last_seen_at = identity.now_utc()
    if len(view(db, body.journal_id, now)["keys"]) >= MOST_KEYS:
        return identity.Result(
            409,
            {
                "detail": "The journal has the most keys it can. End one first",
                "code": "too_many_keys",
            },
        )
    secret = "bcap_" + secrets.token_urlsafe(32)
    key = CareCaptureKey(
        journal_id=body.journal_id,
        key_id=uuid.uuid4(),
        parent_id=user.id,
        label=body.label,
        secret_sha256=identity.digest(secret),
        stamp=database_stamp(db),
        created_at=now,
    )
    db.add(key)
    db.flush()
    care.audit(db, user, "care.capture_key_made", body.journal_id, entities=[key.key_id])
    return identity.Result(201, {"key": secret, **view(db, body.journal_id, now)})


def end_key(db, token, csrf, body: t.EndKeyRequest):
    """Either parent can end any key of the journal: the phone that is lost may be the other one's."""
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = session.last_seen_at = identity.now_utc()
    key = db.get(CareCaptureKey, (body.journal_id, body.key_id), populate_existing=True)
    if key is None:
        return identity.Result(404, {"detail": "Not found"})
    if key.ended_at is None:
        key.ended_at = now
        db.flush()
        care.audit(db, user, "care.capture_key_ended", body.journal_id, entities=[key.key_id])
    return identity.Result(200, view(db, body.journal_id, now))


def close(db, token, csrf, body: t.CloseNoteRequest):
    """The words go when a parent saved or removed them. A note the other parent closed first is no error."""
    current = care.authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = session.last_seen_at = identity.now_utc()
    note = db.get(CareCapture, (body.journal_id, body.note_id), populate_existing=True)
    if note is None:
        return identity.Result(404, {"detail": "Not found"})
    if note.state == "open":
        note.state, note.text, note.closed_by, note.closed_at = body.how, None, user.id, now
        db.flush()
        care.audit(
            db, user, "care.note_closed", body.journal_id, entities=[note.capture_id], how=body.how
        )
    return identity.Result(200, view(db, body.journal_id, now))


def said_at(db, journal_id, note_id):
    """When a note that is still open was said, or ``None``."""
    note = db.get(CareCapture, (journal_id, note_id), populate_existing=True)
    return identity.aware(note.said_at) if note is not None and note.state == "open" else None


def export_rows(db, journal_id) -> list[dict]:
    """The texts that still wait. Keys are no content and are never in a file."""
    rows = db.execute(
        select(CareCapture, CareCaptureKey)
        .join(
            CareCaptureKey,
            (CareCaptureKey.journal_id == CareCapture.journal_id)
            & (CareCaptureKey.key_id == CareCapture.key_id),
        )
        .where(CareCapture.journal_id == journal_id, CareCapture.state == "open")
        .order_by(CareCapture.said_at, CareCapture.capture_id)
    ).all()
    people = care.names(db, {k.parent_id for _, k in rows})
    return [
        {"text": c.text, "said_at": care.iso(c.said_at), "parent": people.get(k.parent_id)}
        for c, k in rows
    ]
