"""Seeding for the fixture-poor surfaces of the leakage sweep. Synthetic, in-process data only.

Owner records are made through the public routes; what only a worker can produce (a delivered
reminder, a notification delivery, an executed filing) is produced by the application's own worker
functions, aimed at one record so that rows retained by other tests are never touched or counted.
"""

import hashlib
import os
import re
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from calendar_synthetic_writer import SyntheticWriter
from sqlalchemy import select

from app import (
    calendar_sync,
    document_archive,
    filing,
    filing_worker,
    identity,
    notification_worker,
    pdf_ingestion,
    reminder_worker,
    task_reminders,
    worker,
)
from app import notifications as notes
from app.config import settings
from app.models import DurableJob, FilingExecution, NotificationDelivery, TaskReminder


def temporary_directory(world):
    """A private directory that lives until the world is cleaned up. The path is resolved because
    the archive refuses symlinked components (macOS temporary directories have one)."""
    holder = world.resources.enter_context(tempfile.TemporaryDirectory(prefix="leakage-"))
    path = Path(os.path.realpath(holder))
    path.chmod(0o700)
    return path


# ------------------------------------------------------------------------------ calendar provider


def configure_provider(world):
    directory = temporary_directory(world)
    world.patch.setattr(settings, "calendar_synthetic_directory", directory)
    world.patch.setattr(settings, "calendar_lease_seconds", 120)
    world.patch.setattr(settings, "calendar_fetch_timeout_seconds", 30.0)
    world.patch.setattr(calendar_sync, "clock", identity.now_utc)
    return directory


def provider_store(directory, ref, title):
    """A synthetic provider file holding one series whose title is the record's content canary."""
    SyntheticWriter(directory / f"{ref}.sqlite").append(
        [
            {
                "entity": "series",
                "operation": "upsert",
                "uid": ref,
                "sequence": 1,
                "body": {
                    "title": title,
                    "dtstart": "TZID=Europe/Paris:20261025T090000",
                    "duration": 3600,
                    "rrule": "FREQ=WEEKLY;COUNT=2",
                },
            }
        ]
    )


# --------------------------------------------------------------------------- archive and PDF worker


def parser(original, *, ocr=False):
    """A stand-in for the isolated PDF worker, answering its exact contract from the synthetic
    PDF's own text operators."""
    lines = [m.decode("latin1") for m in re.findall(rb"\((.*?)\) Tj", original)]
    return {
        "schema_version": 1,
        "source_sha256": hashlib.sha256(original).hexdigest(),
        "engine": "poppler-text-v1",
        "version": "25.03.0",
        "status": "ready",
        "pages": 1,
        "page_spans": [{"page": 1, "start_line": 1, "end_line": len(lines)}],
        "empty_pages": [],
        "text": "\n".join(lines),
    }


def configure_archive(world):
    root = temporary_directory(world)
    document_archive.initialize(root)
    world.patch.setattr(settings, "document_archive_directory", root)
    world.patch.setattr(pdf_ingestion, "exchange", parser)


# ----------------------------------------------------------------------------------------- filing


def execute_filing(maker, execution_id):
    """One worker pass over exactly this filing, into a fresh synthetic destination."""
    with maker.begin() as db:
        candidate = db.execute(
            select(
                FilingExecution.id,
                FilingExecution.owner_id,
                FilingExecution.scope_key,
                FilingExecution.document_id,
                FilingExecution.state,
                FilingExecution.attempt_started_at,
            ).where(FilingExecution.id == UUID(execution_id))
        ).one()
    outcome = filing_worker.process(maker, candidate, filing.SyntheticDestination())
    assert outcome == "filed", outcome


# ---------------------------------------------------------------------------------- notifications


def open_policy(row=None):
    """The owner's policy without quiet hours or a daily cap: seeding must not depend on the time
    of day, and page-boundary cases need more than one day's cap of deliveries."""
    return {
        "schema_version": 1,
        "revision": row.revision if row else 0,
        "enabled": True,
        "timezone": "UTC",
        "quiet_start": 0,
        "quiet_end": 0,
        "daily_limit": 10**6,
    }


def deliver_notification(maker, reminder_id, when):
    """Deliver one scheduled reminder in-app, then enqueue and send its notification through the
    synthetic channel. Returns the delivery id."""
    reminder_id = UUID(reminder_id)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(identity, "now_utc", lambda: when)
        patch.setattr(task_reminders, "policy_document", open_policy)
        with maker.begin() as db:
            candidate = db.execute(
                select(
                    TaskReminder.id,
                    TaskReminder.owner_id,
                    TaskReminder.task_id,
                    TaskReminder.scope_key,
                ).where(TaskReminder.id == reminder_id)
            ).one()
        with maker.begin() as db:
            assert reminder_worker.process(db, candidate) == "delivered"
        with maker.begin() as db:
            delivery = notes.enqueue(db, db.get(TaskReminder, reminder_id), when)
            delivery_id = delivery.id
        with maker.begin() as db:
            queued = db.execute(
                select(
                    NotificationDelivery.id,
                    NotificationDelivery.owner_id,
                    NotificationDelivery.scope_key,
                ).where(NotificationDelivery.id == delivery_id)
            ).one()
        outcome = notification_worker.process(maker, queued, notes.SyntheticChannel())
        assert outcome == "delivered", outcome
    return str(delivery_id)


DUE_MARGIN = timedelta(seconds=5)


def due_time():
    """A time the schedule route still accepts as future when it reads its own clock. The request
    runs after this value is computed, so on a loaded runner a one-second margin can already be
    past (the route then answers its generic refusal for an invalid time). The remaining time is
    waited out in ``wait_until`` only if the scenario finished sooner."""
    return identity.now_utc() + DUE_MARGIN


def wait_until(when):
    """Return once the application clock has reached ``when``; at once if it already has."""
    while (remaining := (when - identity.now_utc()).total_seconds()) > 0:
        time.sleep(remaining)


# ------------------------------------------------------------------------------------------- jobs


def drain_job(maker, job_id):
    """Run the local no-op worker until this job has left the queue, so that a retained database
    holds no pending work of this suite."""
    for _ in range(200):
        with maker() as db:
            if db.get(DurableJob, UUID(job_id)).status not in {"queued", "running"}:
                return
        worker.run_once(maker)
    raise AssertionError("the queued job was not drained")


def idempotency_key():
    return "leakage-" + uuid4().hex
