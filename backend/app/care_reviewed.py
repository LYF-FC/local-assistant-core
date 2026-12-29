"""Spec 136, slice B: a note that a parent already reviewed, as typed entries, into the childcare journal.

The phone reads the reviewed file and sends it in batches. Each entry is checked like a typed one and is
written by the same apply step, so locking, receipts, duplicate questions, conflicts and audit are shared.
An entry is known by its note (the digest of the original) and its reference in it: once saved it is never written again, and a later file that
says something else about it changes nothing (a parent corrects the entry in the journal). The file is not kept.
"""

import hashlib
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import care_types as t
from app import identity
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


def content(item: t.ReviewedItem) -> str:
    """Digest of what the file says, without the parent's answer to a duplicate question."""
    said = {k: v for k, v in item.canonical().items() if k != "duplicate_decision"}
    return hashlib.sha256(t.canonical_json(said)).hexdigest()


def saved(db, journal_id, source: str) -> dict[str, str]:
    """Reference to content digest for every entry this reviewed note ever wrote in this journal.

    A reference means something only within its own note: another note that reuses it is checked like any new one."""
    proofs = db.scalars(
        select(CareEntryRevision.snapshot["provenance"]).where(
            CareEntryRevision.journal_id == journal_id,
            CareEntryRevision.snapshot["provenance"]["format"].as_string() == REVIEWED,
            CareEntryRevision.snapshot["provenance"]["source_sha256"].as_string() == source,
        )
    )
    return {str(p.get("ref")): str(p.get("content")) for p in proofs}


def preview(db, token, csrf, body: t.ReviewedPreviewRequest):
    """What saving this batch would do. Writes an audit row of counts and nothing else."""
    current = authority(db, token, csrf, body.journal_id)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    journal = load_journal(db, body.journal_id)
    now = identity.now_utc()
    today = now.astimezone(ZoneInfo(journal.timezone)).date()
    known = saved(db, journal.id, body.source_sha256)
    counts = {"new": 0, "already_imported": 0, "changed": 0, "possible_duplicate": 0, "future": 0}
    questions = []
    for item in body.items:
        if item.ref in known:
            counts["already_imported" if known[item.ref] == content(item) else "changed"] += 1
            continue
        resolved = t.resolve_occurrence(item.occurrence, now)
        if t.future_problem(item.type, resolved, now, today, item.values):
            counts["future"] += 1
            questions.append({"ref": item.ref, "reason": "future", "candidate": None})
            continue
        found = find_candidate(
            db,
            journal.id,
            user.id,
            item.type,
            resolved,
            item.values,
            any_actor=True,
            reviewed_source=body.source_sha256,
        )
        counts["possible_duplicate" if found else "new"] += 1
        if found:
            view = one_view(db, journal.id, found)
            questions.append({"ref": item.ref, "reason": "possible_duplicate", "candidate": view})
    session.last_seen_at = now
    audit(db, user, "care.import_previewed", journal.id, lines=len(body.items), **counts)
    return identity.Result(
        200, {"journal_id": str(journal.id), "counts": counts, "questions": questions}
    )


def confirm(db, token, csrf, body: t.ReviewedConfirmRequest):
    current = authority(db, token, csrf, body.journal_id, write=True)
    if isinstance(current, identity.Result):
        return current
    user, session = current
    now = identity.now_utc()
    digest = t.payload_digest(
        body.journal_id,
        [{"import": [item.ref, item.line], **item.canonical()} for item in body.items],
    )
    stored = replay(db, session, user, body.journal_id, body.submission_key, digest, now)
    if stored is not None:
        return stored
    known = saved(db, body.journal_id, body.source_sha256)
    fresh = [item for item in body.items if item.ref not in known]
    skipped = len(body.items) - len(fresh)
    if not fresh:
        session.last_seen_at = now
        audit(
            db, user, "care.import_confirmed", body.journal_id, imported=0, already_imported=skipped
        )
        return identity.Result(
            200, {"imported": 0, "already_imported": skipped, "replayed": False, "entries": []}
        )
    result = apply_items(
        db,
        user,
        session,
        body.journal_id,
        body.submission_key,
        digest,
        fresh,
        now,
        provenance=[
            {
                "kind": "note_import",
                "format": REVIEWED,
                "source_sha256": body.source_sha256,
                "ref": item.ref,
                "content": content(item),
                "paragraph": item.line,
                "reading": "as_written",
            }
            for item in fresh
        ],
        any_actor=True,
        reviewed_source=body.source_sha256,
        event="care.import_confirmed",
        extra={"already_imported": skipped},
    )
    if result.status == 201:
        result.payload["imported"] = len(fresh)
        result.payload["already_imported"] = skipped
    return result
