"""Spec 121: repeatable parent-only import of a synthetic ``.docx`` note into the childcare journal.

Preview is stateless and writes nothing but an audit row of counts. Confirm never trusts the preview:
it takes the file again, parses it again after the journal lock is held and accepts only choices that
name a line of that file. Entries are written by the same apply step as typed confirmation, so locking,
receipts, duplicate decisions, conflict review and audit are not repeated here. The original file and
the note text are not kept (spec clarification 1, open question Q9); each entry carries the verbatim
line as its note and a provenance record in its snapshot.

A line already imported (its line key is found in any revision of the journal) is never written again,
and a line removed from a later version of the note never deletes or changes a saved entry.
"""

import base64
import binascii
import hashlib
from datetime import date
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select

from app import care_docx, care_note, identity
from app import care_types as t
from app.care_journal import (
    REVIEWED,
    apply_items,
    audit,
    authority,
    find_candidate,
    load_journal,
    one_view,
    replay,
)
from app.models import CareEntryRevision

MESSAGES = {
    "too_large": "That file is too large",
    "not_docx": "That is not a readable Word (.docx) file",
    "unsafe_document": "That file was refused for safety",
    "no_text": "That file has no text",
    "too_many_lines": "That note has too many lines for one import",
    "invalid_choice": "A chosen line cannot be imported as requested",
}
BLOCKING = {"no_date", "unreadable_date", "too_long", "future"}


def refusal(code: str) -> identity.Result:
    return identity.Result(422, {"detail": MESSAGES[code], "code": code})


def decode(content_base64: str) -> bytes:
    try:
        data = base64.b64decode(content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise care_docx.DocxError("not_docx") from None
    return data


def read_note(db, journal, content_base64: str, now):
    """Return ``(lines, source_sha256)`` or an ``identity.Result`` refusal. No text is ever logged."""
    try:
        data = decode(content_base64)
        paragraphs = care_docx.paragraphs(data)
        lines = care_note.parse(paragraphs, journal.id, ZoneInfo(journal.timezone), now)
    except care_docx.DocxError as problem:
        return refusal(problem.code)
    except care_note.NoteError as problem:
        return refusal(problem.code)
    return lines, hashlib.sha256(data).hexdigest()


def imported_keys(db, journal_id) -> dict[str, object]:
    """Line key → entry id for every line ever imported, whatever revision carries the provenance."""
    known: dict[str, object] = {}
    rows = db.execute(
        select(CareEntryRevision.entry_id, CareEntryRevision.snapshot).where(
            CareEntryRevision.journal_id == journal_id
        )
    )
    for entry_id, snapshot in rows:
        proof = snapshot.get("provenance") if isinstance(snapshot, dict) else None
        if (
            isinstance(proof, dict)
            and proof.get("kind") == "note_import"
            and proof.get("format") != REVIEWED
        ):
            known[str(proof.get("line_key"))] = entry_id
    return known


def requires(line: care_note.Line) -> list[str]:
    """What a parent must state to import this line: a date reading, an observation, an extra copy."""
    needed = []
    if line.heading is not None and line.heading.kind == "ambiguous":
        needed.append("reading")
    if line.type is None:
        needed.append("as_observation")
    if line.ordinal > 1:
        needed.append("allow_repeat")
    return needed


def blocked_kind(line: care_note.Line, zone: ZoneInfo, now) -> str | None:
    if line.review in BLOCKING:
        return line.review
    day = care_note.effective_date(line, None)
    if day is not None and (care_note.too_old(day) or care_note.in_future(line, day, zone, now)):
        return "future" if not care_note.too_old(day) else "unreadable_date"
    return None


def view_line(line: care_note.Line, state: str, zone: ZoneInfo, *, blocked, duplicate=None) -> dict:
    day = care_note.effective_date(line, None)
    return {
        "ref": line.key,
        "paragraph": line.paragraph,
        "text": line.text,
        "state": state,
        "review": blocked or line.review if state == "review" else None,
        "blocked": bool(blocked),
        "requires": [] if blocked or state != "review" else requires(line),
        "type": line.type,
        "values": line.values,
        "date": day.isoformat() if day else None,
        "readings": {k: v.isoformat() for k, v in line.readings.items()} or None,
        "time": line.time,
        "possible_duplicate": duplicate,
    }


def preview(db, token, csrf, body: t.ImportPreviewRequest):
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    journal = load_journal(db, body.journal_id)
    now = identity.now_utc()
    parsed = read_note(db, journal, body.content_base64, now)
    if isinstance(parsed, identity.Result):
        return parsed
    lines, _ = parsed
    zone = ZoneInfo(journal.timezone)
    known = imported_keys(db, journal.id)
    in_file = {line.key for line in lines}
    items, counts = [], {"new": 0, "already_imported": 0, "possible_duplicate": 0, "review": 0}
    for line in lines:
        if line.key in known:
            state, duplicate, blocked = "already_imported", None, None
        else:
            blocked = blocked_kind(line, zone, now)
            duplicate = None
            if blocked or line.review or requires(line):
                state = "review"
            else:
                day = care_note.effective_date(line, None)
                occurrence = t.OccurrenceInput.model_validate(
                    care_note.occurrence_for(line, day, zone)
                )
                found = find_candidate(
                    db,
                    journal.id,
                    user.id,
                    line.type,
                    t.resolve_occurrence(occurrence, now),
                    line.values,
                    any_actor=True,
                )
                duplicate = one_view(db, journal.id, found) if found else None
                state = "possible_duplicate" if found else "new"
        counts[state] += 1
        items.append(view_line(line, state, zone, blocked=blocked, duplicate=duplicate))
    not_in_file = len([key for key in known if key not in in_file])
    session.last_seen_at = now
    audit(db, user, "care.import_previewed", journal.id, lines=len(lines), **counts)
    return identity.Result(
        200,
        {
            "journal_id": str(journal.id),
            "counts": {**counts, "not_in_file": not_in_file},
            "items": items,
            "original_kept": False,
        },
    )


def build(lines, choices, digest: str, zone: ZoneInfo, now):
    """Turn the parent's choices into confirmation items, or return an ``invalid_choice`` refusal."""
    by_key = {line.key: line for line in lines}
    seen: set[str] = set()
    chosen = []
    for choice in choices:
        line = by_key.get(choice.ref)
        if line is None or choice.ref in seen:
            return refusal("invalid_choice")
        seen.add(choice.ref)
        chosen.append((line, choice))
    chosen.sort(key=lambda pair: (pair[0].paragraph, pair[0].fragment))
    built = []
    for line, choice in chosen:
        if line.review in BLOCKING:
            return refusal("invalid_choice")
        needed = set(requires(line))
        given = {
            name
            for name, present in (
                ("reading", choice.reading is not None),
                ("as_observation", choice.as_observation),
                ("allow_repeat", choice.allow_repeat),
            )
            if present
        }
        if given != needed:
            return refusal("invalid_choice")
        day: date | None = care_note.effective_date(line, choice.reading)
        if day is None or care_note.too_old(day) or care_note.in_future(line, day, zone, now):
            return refusal("invalid_choice")
        kind = "observation" if line.type is None else line.type
        values = {"text": line.observation_text} if line.type is None else line.values
        try:
            item = t.ConfirmItem(
                ref=line.key[:32],
                type=kind,
                occurrence=care_note.occurrence_for(line, day, zone),
                values=values,
                note=None if line.type is None else line.text,
                duplicate_decision=choice.duplicate_decision,
            )
        except (ValidationError, ValueError):
            return refusal("invalid_choice")
        proof = {
            "kind": "note_import",
            "source_sha256": digest,
            "line_key": line.key,
            "paragraph": line.paragraph,
            "reading": choice.reading or "as_written",
        }
        built.append((line, item, proof))
    return built


def confirm(db, token, csrf, body: t.ImportConfirmRequest):
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    journal = load_journal(db, body.journal_id)
    now = identity.now_utc()
    parsed = read_note(db, journal, body.content_base64, now)
    if isinstance(parsed, identity.Result):
        return parsed
    lines, source = parsed
    zone = ZoneInfo(journal.timezone)
    built = build(lines, body.choices, source, zone, now)
    if isinstance(built, identity.Result):
        return built
    digest = t.payload_digest(
        body.journal_id,
        [{"import": proof, **item.canonical()} for _, item, proof in built],
    )
    stored = replay(db, session, user, body.journal_id, body.submission_key, digest, now)
    if stored is not None:
        return stored
    known = imported_keys(db, body.journal_id)
    fresh = [(item, proof) for _, item, proof in built if proof["line_key"] not in known]
    skipped = len(built) - len(fresh)
    if not fresh:
        session.last_seen_at = now
        audit(
            db, user, "care.import_confirmed", body.journal_id, imported=0, already_imported=skipped
        )
        return identity.Result(
            200,
            {"imported": 0, "already_imported": skipped, "replayed": False, "entries": []},
        )
    result = apply_items(
        db,
        user,
        session,
        body.journal_id,
        body.submission_key,
        digest,
        [item for item, _ in fresh],
        now,
        provenance=[proof for _, proof in fresh],
        any_actor=True,
        event="care.import_confirmed",
        extra={"already_imported": skipped},
    )
    if result.status == 201:
        result.payload["imported"] = len(fresh)
        result.payload["already_imported"] = skipped
    return result
