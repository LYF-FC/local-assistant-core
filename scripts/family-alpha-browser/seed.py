"""Synthetic users for the Spec 117 family-install browser harness.

Run only through the privileged migration container of the disposable stack (BUTLER_ENV=family_alpha):

    compose run --rm -T -e S117_OWNER_PASSWORD -e S117_OPERATOR_PASSWORD migrate python - < seed.py

Prints only the technical-admin (operator) user id, which `app.folder_authority activate` needs as its audit reference.
Passwords come from the environment and are never printed or written down. `app.manage.provision` has no
environment guard of its own, so this needs no development/test value.
"""

import os

from sqlalchemy import select, text

from app.config import settings
from app.db import SessionLocal
from app.manage import provision
from app.models import User

if settings.env != "family_alpha" or settings.postgres_db != "butler_family_s117":
    raise RuntimeError("These fixtures require the disposable Spec 117 family_alpha database")
owner, operator = os.environ["S117_OWNER_PASSWORD"], os.environ["S117_OPERATOR_PASSWORD"]
if len(owner) < 32 or len(operator) < 32:
    raise RuntimeError("Synthetic passwords must be generated, not defaulted")
with SessionLocal.begin() as db:
    if not db.scalar(
        text("SELECT pg_get_userbyid(relowner)=current_user FROM pg_class WHERE oid='public.users'::regclass")
    ):
        raise RuntimeError("Provisioning requires the actual table owner")
    provision(db, "s117-owner", "Synthetic Spec 117 owner", owner, {"household_shared"})
    provision(db, "s117-operator", "Synthetic Spec 117 operator", operator, {"technical_admin"})
with SessionLocal() as db:
    print(db.scalar(select(User.id).where(User.slug == "s117-operator")))
