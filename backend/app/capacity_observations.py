"""Spec 096: latest recorded capacity sample per closed category.

This is the writer boundary only. No probe ships and nothing in the application calls it: what a
probe measures is its author's statement, and activating a real one is a separate owner/host step.
"""

from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import CapacityObservation

# Closed catalogue (also a database constraint).
CATEGORIES = ("database_storage", "disk_headroom")
# The largest integer a browser reads exactly (also a database constraint).
MAX_BYTES = 2**53 - 1


def valid_bytes(value):
    return type(value) is int and 0 <= value <= MAX_BYTES


def record(category, value_bytes, maker=None):
    """Overwrite the category's row at the database's own time. Returns whether it was written."""
    if category not in CATEGORIES:
        raise ValueError("Unregistered capacity category")
    if not valid_bytes(value_bytes):
        raise ValueError("Capacity value out of range")
    try:
        with (maker or SessionLocal).begin() as db:
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                db.execute(text("SET LOCAL lock_timeout='2s'"))
                db.execute(text("SET LOCAL statement_timeout='5s'"))
            insert = (postgresql if dialect == "postgresql" else sqlite).insert
            values = {"value_bytes": value_bytes, "recorded_at": func.now()}
            db.execute(
                insert(CapacityObservation)
                .values(category=category, **values)
                .on_conflict_do_update(index_elements=["category"], set_=values)
            )
    except SQLAlchemyError:
        # No SQL, credentials or exception text.
        print("Capacity sample not recorded", flush=True)
        return False
    return True


def sample(probes, maker=None):
    """Run injected ``{category: () -> bytes}`` probes; return ``{category: written}``.

    A probe that raises or returns an invalid value records nothing, so the previous sample ages
    into ``stale``. Its error text is never printed or stored.
    """
    if not set(probes) <= set(CATEGORIES):
        raise ValueError("Unregistered capacity category")
    written = {}
    for category, probe in probes.items():
        try:
            value = probe()
        except Exception:  # noqa: BLE001 - any probe failure means "no sample"
            value = None
        if valid_bytes(value):
            written[category] = record(category, value, maker)
        else:
            print("Capacity sample not recorded", flush=True)
            written[category] = False
    return written
