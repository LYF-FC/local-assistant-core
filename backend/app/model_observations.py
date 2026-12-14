"""Spec 109: latest stated model availability per closed key.

This is the writer boundary only. No probe ships and nothing in the application calls it. It starts
no model and contacts no provider: what "available" means is its writer's statement, and activating
a real check is a separate owner/host step.
"""

from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import ModelAvailabilityObservation

# Closed catalogues (also database constraints).
KEYS = ("local_answer_model", "embedding_model")
AVAILABILITY = ("available", "unavailable")


def record(key, availability, maker=None):
    """Overwrite the key's row at the database's own time. Returns whether it was written."""
    if key not in KEYS:
        raise ValueError("Unregistered model key")
    if availability not in AVAILABILITY:
        raise ValueError("Unregistered model availability")
    try:
        with (maker or SessionLocal).begin() as db:
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                db.execute(text("SET LOCAL lock_timeout='2s'"))
                db.execute(text("SET LOCAL statement_timeout='5s'"))
            insert = (postgresql if dialect == "postgresql" else sqlite).insert
            values = {"availability": availability, "recorded_at": func.now()}
            db.execute(
                insert(ModelAvailabilityObservation)
                .values(model=key, **values)
                .on_conflict_do_update(index_elements=["model"], set_=values)
            )
    except SQLAlchemyError:
        # No SQL, credentials or exception text.
        print("Model observation not recorded", flush=True)
        return False
    return True
