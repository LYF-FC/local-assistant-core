"""CI-only synthetic fixtures for the OIDC browser phase (spec 122, provisional number).

Run through the privileged migration container, like the other browser fixtures:
  compose run --rm -T migrate python - seed < scripts/oidc-browser-fixtures.py
Actions: ``seed`` (two parents and a technical operator, synthetic names and password) and ``fresh-budget`` (clears the
disposable request-limit windows so each test starts with its own budget; the limiter itself is unchanged and a
dedicated test proves it still refuses).
"""

import sys

from sqlalchemy import delete, text

from app.config import settings
from app.db import SessionLocal
from app.manage import provision
from app.models import AuthRateWindow

if settings.env != "test" or settings.postgres_db != "butler_test_container":
    raise RuntimeError("OIDC browser fixtures require the disposable container-test database")
action = sys.argv[1] if len(sys.argv) == 2 else ""
PASSWORD = "synthetic-browser-password-only-0123456789"
with SessionLocal.begin() as db:
    if action == "seed":
        if not db.scalar(text("SELECT pg_get_userbyid(relowner)=current_user FROM pg_class WHERE oid='public.users'::regclass")):
            raise RuntimeError("OIDC browser provisioning requires the actual table owner")
        provision(db, "oidc-parent-a", "Synthetic Parent A", PASSWORD, {"household_shared", "member_a_private"})
        provision(db, "oidc-parent-b", "Synthetic Parent B", PASSWORD, {"household_shared", "member_b_private"})
        provision(db, "oidc-operator", "Synthetic Technical Operator", PASSWORD, {"technical_admin"})
        print("Seeded two synthetic parents and a technical operator for the OIDC browser phase")
    elif action == "fresh-budget":
        print(f"Cleared {db.execute(delete(AuthRateWindow)).rowcount} disposable request-limit windows")
    else:
        raise SystemExit("usage: seed | fresh-budget")
