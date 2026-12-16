"""Spec 110: latest stated version per closed asset key.

This is the writer boundary only. No probe ships and nothing in the application calls it. It starts
nothing, contacts nothing and changes no approved target: what ``reported`` means is its writer's
statement, and activating a real check is a separate owner/host step.
"""

import re

from sqlalchemy import func, text
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import AssetVersionObservation

# Closed catalogue and vocabulary (also database constraints).
KEYS = ("application_backend", "application_frontend", "database_engine", "local_answer_model")
STATUSES = ("reported", "absent", "unreadable")
VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z._+-]{0,31}")


def valid_version(value):
    return type(value) is str and VERSION.fullmatch(value) is not None


def record(key, status, version=None, maker=None):
    """Overwrite the asset's observation at the database's own time. Returns whether written."""
    if key not in KEYS:
        raise ValueError("Unregistered asset key")
    if status not in STATUSES:
        raise ValueError("Unregistered observation status")
    if status == "reported":
        if not valid_version(version):
            raise ValueError("Observed version out of range")
    elif version is not None:
        raise ValueError("Only a reported observation carries a version")
    try:
        with (maker or SessionLocal).begin() as db:
            dialect = db.get_bind().dialect.name
            if dialect == "postgresql":
                db.execute(text("SET LOCAL lock_timeout='2s'"))
                db.execute(text("SET LOCAL statement_timeout='5s'"))
            insert = (postgresql if dialect == "postgresql" else sqlite).insert
            values = {"status": status, "observed_version": version, "recorded_at": func.now()}
            db.execute(
                insert(AssetVersionObservation)
                .values(asset=key, **values)
                .on_conflict_do_update(index_elements=["asset"], set_=values)
            )
    except SQLAlchemyError:
        # No SQL, credentials or exception text.
        print("Asset version observation not recorded", flush=True)
        return False
    return True
