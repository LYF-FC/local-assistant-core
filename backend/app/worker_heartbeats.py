"""Spec 095: latest heartbeat per resident worker.

A beat says a worker's ``--loop`` reached an iteration, never that its pass succeeded. Recording is
best effort: a failed write is reported on stdout and never stops the worker's own work.
"""

from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import WorkerHeartbeat

# Closed catalogue of emitters (also a database constraint) and the workers that emit nothing.
OBSERVED = (
    "routine_worker",
    "reminder_worker",
    "notification_worker",
    "filing_worker",
    "calendar_worker",
)
NOT_OBSERVED = ("worker", "work_capture_worker", "work_confirmation_worker", "work_notes_worker")


def beat(worker, maker=None):
    """Overwrite this worker's row with the database's own time. Returns whether it was written."""
    if worker not in OBSERVED:
        raise ValueError("Unregistered heartbeat worker")
    try:
        with (maker or SessionLocal).begin() as db:
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                db.execute(text("SET LOCAL lock_timeout='2s'"))
                db.execute(text("SET LOCAL statement_timeout='5s'"))
            insert = (postgresql if dialect == "postgresql" else sqlite).insert
            db.execute(
                insert(WorkerHeartbeat)
                .values(worker=worker, last_heartbeat_at=func.now())
                .on_conflict_do_update(
                    index_elements=["worker"], set_={"last_heartbeat_at": func.now()}
                )
            )
    except SQLAlchemyError:
        # No SQL, credentials or exception text.
        print("Worker heartbeat not recorded", flush=True)
        return False
    return True
