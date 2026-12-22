"""Restart-safe background OCR jobs (spec 120, provisional number). Isolated development/test candidate.

The API side queues, shows and retries a job. The worker side claims (committed first), parses outside any
transaction, and applies the result under a fence. Lock order everywhere: the advisory queue lock (queue writes, claims and reaping only), owner, document, job.

Fence: every job change adds one to ``OcrJob.revision``. A worker applies its result only if the job still
carries exactly the revision its own claim produced and is still ``running``; the comparison is part of the
locking read, so the database decides it against the latest committed version. A job that was reaped,
retried or cancelled meets another revision and is skipped without any write; the stale result is discarded
on purpose, because the newer attempt owns the outcome.

The result and the job's final state are written in ONE transaction, so an expired ``running`` job has by
construction no recorded result: reconciliation is to requeue it (or fail it after the last attempt).
"""

import argparse
import time
from datetime import timedelta
from uuid import UUID

from pydantic import Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import documents, identity, pdf_ingestion
from app import upload_limits as limits
from app.config import settings
from app.db import SessionLocal
from app.manual_tasks import Scoped, authority, stamp
from app.models import DocumentRecord as Record
from app.models import DocumentVersion as Version
from app.models import OcrJob
from app.notification_worker import lock_owner

ACTIVE = ("queued", "running")
CLAIM_LOCK = (
    1_200_000_056  # one transaction-scoped advisory lock serializes claims and the queue count
)


class Retry(Scoped):
    job_id: UUID
    expected_job_revision: int = Field(strict=True, ge=1)


def enabled():
    return bool(settings.ocr_background_enabled)


def serialize(db):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": CLAIM_LOCK})


def serialize_first(db, token):
    """Queue writes take the advisory lock BEFORE the owner and document locks, the order the worker's claim
    uses, so the two can never wait on each other. A missing or malformed session never takes it."""
    if token and 40 <= len(token) <= 128:
        serialize(db)


def lock_document(db, document_id, *, shared=False):
    return db.scalar(
        select(Record)
        .where(Record.id == document_id)
        .with_for_update(read=shared)
        .execution_options(populate_existing=True)
    )


def change(db, job, state, now, **values):
    """One fenced transition: the revision rises by exactly one (the seal trigger insists)."""
    job.state = state
    job.revision += 1
    job.updated_at = now
    for name, value in values.items():
        setattr(job, name, value)
    db.flush()


def finish(db, job, state, now, **values):
    change(
        db,
        job,
        state,
        now,
        next_attempt_at=None,
        lease_expires_at=None,
        finished_at=now,
        **values,
    )


def presented(job, current_revision):
    return {
        "id": str(job.id),
        "document_id": str(job.document_id),
        "state": job.state,
        "revision": job.revision,
        "attempts": job.attempts,
        "max_attempts": limits.OCR_MAX_ATTEMPTS,
        "retries": job.retries,
        "max_retries": limits.OCR_MAX_RETRIES,
        "reason": job.reason,
        "outcome": job.outcome,
        "pages": job.pages,
        "source_revision": job.source_revision,
        "result_revision": job.result_revision,
        "created_at": stamp(job.created_at),
        "updated_at": stamp(job.updated_at),
        "next_attempt_at": stamp(job.next_attempt_at),
        "finished_at": stamp(job.finished_at),
        "can_retry": job.state == "failed"
        and job.retries < limits.OCR_MAX_RETRIES
        and job.source_revision == current_revision,
    }


def preamble(db, token, csrf, identifier, body, *, write):
    """Owner authority for one document: (user, row) or a refusal result."""
    current = authority(db, token, csrf, body.scope, exclusive_user=write, event_prefix="documents")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    row = db.scalar(
        select(Record)
        .where(Record.id == identifier, *documents.visible(user, body.scope))
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "documents.session_denied", user=user)
    if row is None:
        return identity.denied(db, 404, "documents.not_found", user=user)
    if row.owner_id != user.id:
        return identity.denied(db, 403, "documents.owner_denied", user=user, scope=body.scope)
    session.last_seen_at = identity.now_utc()
    return user, row


def queue_depth(db):
    return db.scalar(select(func.count()).select_from(OcrJob).where(OcrJob.state.in_(ACTIVE)))


def audit(db, user, row, event, job):
    identity.audit(
        db,
        "documents." + event,
        "success",
        user=user,
        scope=row.scope_key,
        entity_type="document",
        entity=str(row.id),
        after={
            "job_revision": job.revision,
            "state": job.state,
            "source_revision": job.source_revision,
        },
    )


def submit(db, token, csrf, identifier, body):
    if not enabled():
        return identity.denied(db, 404, "documents.ocr_background_disabled")
    serialize_first(db, token)
    found = preamble(db, token, csrf, identifier, body, write=True)
    if isinstance(found, identity.Result):
        return found
    user, row = found
    if row.state == "forgotten":
        return identity.denied(db, 410, "documents.ocr_job_forgotten", user=user)
    if row.extraction_json is None:
        return identity.denied(db, 409, "documents.pdf_required", user=user)
    if body.expected_revision != row.revision:
        return identity.denied(db, 409, "documents.revision_conflict", user=user)
    active = db.scalar(select(OcrJob).where(OcrJob.document_id == row.id, OcrJob.state.in_(ACTIVE)))
    if active is not None:
        if active.source_revision == row.revision:
            return identity.Result(200, dict(presented(active, row.revision), replayed=True))
        return identity.denied(db, 409, "documents.ocr_job_active", user=user)
    if row.revision >= documents.MAX_VERSIONS:
        return identity.denied(db, 409, "documents.version_limit", user=user)
    if queue_depth(db) >= limits.OCR_QUEUE_DEPTH:
        return identity.denied(db, 409, "documents.ocr_queue_full", user=user)
    now = identity.now_utc()
    job = OcrJob(
        document_id=row.id,
        owner_id=user.id,
        scope_key=row.scope_key,
        source_revision=row.revision,
        state="queued",
        revision=1,
        attempts=0,
        retries=0,
        created_at=now,
        updated_at=now,
        next_attempt_at=now,
    )
    db.add(job)
    db.flush()
    audit(db, user, row, "ocr_job_requested", job)
    return identity.Result(201, dict(presented(job, row.revision), replayed=False))


def status(db, token, csrf, identifier, body):
    found = preamble(db, token, csrf, identifier, body, write=False)
    if isinstance(found, identity.Result):
        return found
    _, row = found
    jobs = []
    if enabled() and row.state == "active":
        jobs = list(
            db.scalars(
                select(OcrJob)
                .where(OcrJob.document_id == row.id)
                .order_by(OcrJob.created_at.desc(), OcrJob.id.desc())
                .limit(5)
            )
        )
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "enabled": enabled(),
            "document_id": str(row.id),
            "current_revision": row.revision,
            "limits": {
                "pages": limits.OCR_BACKGROUND_PAGES,
                "queue_depth": limits.OCR_QUEUE_DEPTH,
                "attempts": limits.OCR_MAX_ATTEMPTS,
                "retries": limits.OCR_MAX_RETRIES,
            },
            "jobs": [presented(job, row.revision) for job in jobs],
        },
    )


def retry(db, token, csrf, identifier, body):
    if not enabled():
        return identity.denied(db, 404, "documents.ocr_background_disabled")
    serialize_first(db, token)
    found = preamble(db, token, csrf, identifier, body, write=True)
    if isinstance(found, identity.Result):
        return found
    user, row = found
    if row.state == "forgotten":
        return identity.denied(db, 410, "documents.ocr_job_forgotten", user=user)
    job = db.scalar(
        select(OcrJob)
        .where(OcrJob.id == body.job_id, OcrJob.document_id == row.id, OcrJob.owner_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        return identity.denied(db, 404, "documents.not_found", user=user)
    if (
        job.revision != body.expected_job_revision
        or job.state != "failed"
        or job.retries >= limits.OCR_MAX_RETRIES
        or job.source_revision != row.revision
    ):
        return identity.denied(db, 409, "documents.ocr_job_conflict", user=user)
    if db.scalar(select(OcrJob.id).where(OcrJob.document_id == row.id, OcrJob.state.in_(ACTIVE))):
        return identity.denied(db, 409, "documents.ocr_job_active", user=user)
    if queue_depth(db) >= limits.OCR_QUEUE_DEPTH:
        return identity.denied(db, 409, "documents.ocr_queue_full", user=user)
    now = identity.now_utc()
    change(
        db,
        job,
        "queued",
        now,
        attempts=0,
        retries=job.retries + 1,
        reason=None,
        next_attempt_at=now,
        finished_at=None,
    )
    audit(db, user, row, "ocr_job_retried", job)
    return identity.Result(200, presented(job, row.revision))


# ---- worker side ----


class Claim:
    """What a worker keeps after its claim committed: the job and the fence it must still hold to write."""

    def __init__(self, job, document):
        self.job_id = job.id
        self.fence = job.revision
        self.document_id = document.id
        self.owner_id = job.owner_id
        self.scope_key = job.scope_key
        self.source_revision = job.source_revision


def recheck(job, user, granted, document):
    """The fixed reason a job may no longer act for its owner and source, or None."""
    if user is None or not user.is_active:
        return "owner_unavailable"
    if not granted:
        return "scope_unavailable"
    if (
        document is None
        or document.state != "active"
        or document.revision != job.source_revision
        or document.owner_id != job.owner_id
        or document.scope_key != job.scope_key
        or document.extraction_json is None
    ):
        return "source_changed"
    return None


def reap(db):
    """Expired running jobs: no result can exist for them, so requeue, or fail after the last attempt."""
    now = identity.now_utc()
    serialize(db)
    expired = list(
        db.scalars(
            select(OcrJob)
            .where(OcrJob.state == "running", OcrJob.lease_expires_at < now)
            .order_by(OcrJob.id)
            .limit(limits.OCR_QUEUE_DEPTH)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    )
    for job in expired:
        if job.attempts >= limits.OCR_MAX_ATTEMPTS:
            finish(db, job, "failed", now, reason="lease_expired")
        else:
            change(
                db,
                job,
                "queued",
                now,
                lease_expires_at=None,
                next_attempt_at=now + timedelta(seconds=limits.OCR_BACKOFF_SECONDS * job.attempts),
            )
    return len(expired)


def claim(db):
    """Commit the claim before parsing. Returns (outcome, Claim or None)."""
    now = identity.now_utc()
    serialize(db)
    if db.scalar(
        select(func.count())
        .select_from(OcrJob)
        .where(OcrJob.state == "running", OcrJob.lease_expires_at >= now)
    ):
        return "busy", None  # concurrency 1
    candidate = db.execute(
        select(OcrJob.id, OcrJob.owner_id, OcrJob.scope_key, OcrJob.document_id)
        .where(OcrJob.state == "queued", OcrJob.next_attempt_at <= now)
        .order_by(OcrJob.next_attempt_at, OcrJob.id)
        .limit(1)
    ).first()
    if candidate is None:
        return "idle", None
    user, granted = lock_owner(db, candidate.owner_id, candidate.scope_key)
    document = lock_document(db, candidate.document_id, shared=True)
    job = db.scalar(
        select(OcrJob)
        .where(OcrJob.id == candidate.id, OcrJob.state == "queued")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        return "skipped", None
    why = recheck(job, user, granted, document)
    if why is not None:
        finish(db, job, "cancelled", now, reason=why)
        return "cancelled", None
    change(
        db,
        job,
        "running",
        now,
        attempts=job.attempts + 1,
        next_attempt_at=None,
        lease_expires_at=now + timedelta(seconds=limits.OCR_LEASE_SECONDS),
        started_at=now,
    )
    return "claimed", Claim(job, document)


def apply(db, held, original, extraction, text_):
    """Record the result and finish the job in one transaction, only under the held fence."""
    now = identity.now_utc()
    user, granted = lock_owner(db, held.owner_id, held.scope_key)
    document = lock_document(db, held.document_id)
    job = db.scalar(
        select(OcrJob)
        .where(OcrJob.id == held.job_id, OcrJob.revision == held.fence, OcrJob.state == "running")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        return "stale"
    why = recheck(job, user, granted, document)
    if why is None and original is None:
        why = "source_changed"
    if why is None and extraction["status"] == "unavailable":
        if job.attempts >= limits.OCR_MAX_ATTEMPTS:
            finish(db, job, "failed", now, reason="worker_unavailable")
            return "failed"
        change(
            db,
            job,
            "queued",
            now,
            lease_expires_at=None,
            next_attempt_at=now + timedelta(seconds=limits.OCR_BACKOFF_SECONDS * job.attempts),
        )
        return "retried"
    if why is None and document.revision >= documents.MAX_VERSIONS:
        why = "version_limit"
    if why is None and not documents.quota(db, user, len(original) + len(text_.encode("utf-8"))):
        why = "quota"
    if why is not None:
        finish(db, job, "cancelled", now, reason=why)
        return "cancelled"
    # The same record the synchronous extraction makes: a new unreviewed `extracted` version.
    before = document.revision
    document.content_text = text_
    # Only this path marks a result ``background``; the database lets only a marked result pass two pages.
    document.extraction_json = {**extraction, "mode": "background"}
    document.reviewed = False
    document.revision += 1
    document.updated_at = now
    db.flush()
    documents.snapshot(db, user, document, "extracted", original)
    documents.audit(db, user, document, "extracted", before)
    finish(
        db,
        job,
        "succeeded",
        now,
        outcome=extraction["status"],
        pages=extraction["pages"],
        result_revision=document.revision,
    )
    audit(db, user, document, "ocr_job_finished", job)
    return "succeeded"


def process(maker, held, parse=None):
    """Read the exact original, parse outside any transaction, then apply under the fence."""
    parse = parse or pdf_ingestion.extract
    with maker.begin() as db:
        stored = db.scalar(
            select(Version.original_bytes).where(
                Version.document_id == held.document_id, Version.revision == held.source_revision
            )
        )
    original = None if stored is None else bytes(stored)
    extraction, text_ = None, ""
    if original is not None:
        try:
            extraction, text_ = parse(original, background=True)
        except ValueError:
            extraction, text_ = pdf_ingestion.unavailable(ocr=True)
    if extraction is None:
        extraction = pdf_ingestion.unavailable(ocr=True)[0]
    with maker.begin() as db:
        return apply(db, held, original, extraction, text_)


def run_once(maker=SessionLocal, parse=None):
    result = {
        key: 0
        for key in (
            "reaped",
            "claimed",
            "idle",
            "busy",
            "skipped",
            "succeeded",
            "retried",
            "failed",
            "cancelled",
            "stale",
            "errors",
        )
    }
    try:
        with maker.begin() as db:
            result["reaped"] = reap(db)
        with maker.begin() as db:
            outcome, held = claim(db)
    except SQLAlchemyError:
        result["errors"] += 1
        return result
    if outcome == "claimed":
        result["claimed"] += 1
    elif outcome == "cancelled":
        result["cancelled"] += 1
    else:
        result[outcome] += 1
    if held is not None:
        try:
            result[process(maker, held, parse)] += 1
        except SQLAlchemyError:
            # The claim stays committed; its lease expires and the next pass reaps it.
            result["errors"] += 1
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Isolated background OCR worker (development/test)"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--once", action="store_true")
    group.add_argument("--loop", action="store_true")
    parser.add_argument("--interval", type=int, default=2, choices=range(1, 61))
    args = parser.parse_args()
    if settings.env not in {"development", "test"} or not settings.ocr_background_enabled:
        raise RuntimeError("Background OCR is an isolated development/test candidate")
    if settings.postgres_user != "butler_runtime":
        raise RuntimeError("OCR worker requires restricted runtime credentials")
    if settings.env == "test" and not settings.postgres_db.startswith("butler_test"):
        raise RuntimeError("Disposable test database required")
    while True:
        result = run_once()
        print("OCR pass: " + ", ".join(f"{k}={v}" for k, v in result.items()), flush=True)
        if args.once:
            if result["errors"]:
                raise SystemExit(1)
            return
        if not result["claimed"]:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
