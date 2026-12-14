"""Spec 109: latest stated certificate expiry per closed key.

This is the writer boundary only. No probe ships and nothing in the application calls it: what an
expiry means is its writer's statement, and activating a real probe is a separate owner/host step.
"""

from datetime import UTC, datetime

from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import CertificateObservation

# Closed catalogue (also a database constraint).
KEYS = ("local_https", "remote_access")
# Also a database constraint.
EARLIEST = datetime(2000, 1, 1, tzinfo=UTC)
LATEST = datetime(2100, 1, 1, tzinfo=UTC)


def valid_expiry(value):
    return type(value) is datetime and value.tzinfo is not None and EARLIEST <= value <= LATEST


def record(key, expires_at, maker=None):
    """Overwrite the key's row at the database's own time. Returns whether it was written."""
    if key not in KEYS:
        raise ValueError("Unregistered certificate key")
    if not valid_expiry(expires_at):
        raise ValueError("Certificate expiry out of range")
    try:
        with (maker or SessionLocal).begin() as db:
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                db.execute(text("SET LOCAL lock_timeout='2s'"))
                db.execute(text("SET LOCAL statement_timeout='5s'"))
            insert = (postgresql if dialect == "postgresql" else sqlite).insert
            values = {"expires_at": expires_at, "recorded_at": func.now()}
            db.execute(
                insert(CertificateObservation)
                .values(certificate=key, **values)
                .on_conflict_do_update(index_elements=["certificate"], set_=values)
            )
    except SQLAlchemyError:
        # No SQL, credentials or exception text.
        print("Certificate observation not recorded", flush=True)
        return False
    return True
