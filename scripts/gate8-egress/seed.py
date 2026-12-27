"""Synthetic owner for the Gate 8 G8-A harness.

Run only through the privileged migration container of the disposable stack:

    compose run --rm -T -e G8_OWNER_PASSWORD migrate python - < seed.py

Prints nothing secret. The password comes from the environment and is never printed or written down.
"""

import os

from app.config import settings
from app.db import SessionLocal
from app.manage import provision
from sqlalchemy import text

if settings.postgres_db != "butler_g8":
    raise RuntimeError("These fixtures require the disposable Gate 8 database")
password = os.environ["G8_OWNER_PASSWORD"]
if len(password) < 32:
    raise RuntimeError("The synthetic password must be generated, not defaulted")
with SessionLocal.begin() as db:
    if not db.scalar(
        text("SELECT pg_get_userbyid(relowner)=current_user FROM pg_class WHERE oid='public.users'::regclass")
    ):
        raise RuntimeError("Provisioning requires the actual table owner")
    provision(db, "g8-owner", "Synthetic Gate 8 owner", password, {"household_shared", "member_a_private"})
print("g8-owner provisioned")
