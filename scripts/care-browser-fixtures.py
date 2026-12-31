"""CI-only synthetic fixtures for the childcare journal browser test (Spec 121).

Run through the privileged migration container, like scripts/browser-fixtures.py:

    compose run --rm -T migrate python - seed  < scripts/care-browser-fixtures.py
    compose run --rm -T migrate python - check < scripts/care-browser-fixtures.py

``seed`` creates synthetic accounts, one journal and two parent memberships through the operator
functions. ``check`` reads the committed result with the privileged connection and proves the browser
run changed what it should and leaked nothing into the audit trail. Synthetic data only.
"""

import sys

from sqlalchemy import func, select, text

from app import care_provisioning as ops
from app.config import settings
from app.db import SessionLocal
from app.manage import provision
from app.models import AuditEvent, CareConfirmationReceipt, CareEntry, CareEntryRevision, User

if settings.env != "test" or settings.postgres_db != "butler_test_container":
    raise RuntimeError("Care fixtures require the disposable container-test database")
PASSWORD = "synthetic-browser-password-only-0123456789"
action = sys.argv[1] if len(sys.argv) == 2 else ""
with SessionLocal.begin() as db:
    owner = db.scalar(
        text("SELECT pg_get_userbyid(relowner)=current_user FROM pg_class WHERE oid='public.users'::regclass")
    )
    if not owner:
        raise RuntimeError("Care provisioning requires the actual table owner")
    if action == "seed":
        parents = {
            slug: provision(db, slug, name, PASSWORD, {"parents_child"})
            for slug, name in (
                ("browser-care-parent-a", "Synthetic parent A"),
                ("browser-care-parent-b", "Synthetic parent B"),
            )
        }
        provision(db, "browser-care-household", "Synthetic household only", PASSWORD, {"household_shared", "member_a_private"})
        provision(db, "browser-care-admin", "Synthetic administrator", PASSWORD, {"technical_admin", "household_shared"})
        provision(db, "browser-care-outsider", "Synthetic non-member parent", PASSWORD, {"parents_child"})
        journal = ops.create_journal(db, timezone="Europe/Paris")
        for user in parents.values():
            ops.add_member(db, journal.id, user)
    elif action == "check":
        entries = db.scalar(select(func.count()).select_from(CareEntry))
        revisions = db.scalar(select(func.count()).select_from(CareEntryRevision))
        receipts = db.scalar(select(func.count()).select_from(CareConfirmationReceipt))
        merged = db.scalar(
            select(func.count()).select_from(CareEntryRevision).where(CareEntryRevision.source == "typed_merge")
        )
        # Two parents each saved at least once, a merge and a "different" decision both happened.
        if not (entries >= 6 and revisions > entries and receipts >= 4 and merged >= 1):
            raise RuntimeError(f"Unexpected journal state: {entries} entries, {revisions} revisions, {receipts} receipts, {merged} merges")
        voids = db.scalar(
            select(func.count()).select_from(CareEntryRevision).where(CareEntryRevision.source == "typed_void")
        )
        if voids != 4:  # one by hand, two with Undo after a save at once (spec 145), one by saying it (spec 146)
            raise RuntimeError(f"Expected exactly four voided entries from the browser run, found {voids}")
        authors = db.scalar(select(func.count(func.distinct(CareEntryRevision.actor_id))))
        if authors != 2:
            raise RuntimeError("Both synthetic parents should have contributed")
        audit = " ".join(
            f"{row.metadata_json} {row.before_json} {row.after_json}"
            for row in db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%")))
        )
        for marker in ("browser-care-note-marker", "She looked at the snow", "browser-care-void-marker", "synthetic-syrup", "browser-care-draft-only-marker", "carrot", "08:30 bottle", "line_key", "Dr Synthetic", "SYN-001"):
            if marker in audit:
                raise RuntimeError("Journal content reached the audit trail")
        # The note import test (care-import.spec.ts) ran after the typed test: four lines, one appended line
        # and one merged edit carry import provenance, and the confirmation was audited.
        imported = sum(
            1
            for snapshot in db.scalars(select(CareEntryRevision.snapshot))
            if isinstance(snapshot.get("provenance"), dict) and snapshot["provenance"].get("kind") == "note_import"
        )
        if imported < 6:
            raise RuntimeError(f"Expected at least 6 imported revisions, found {imported}")
        if not db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.event_type == "care.import_confirmed")):
            raise RuntimeError("The note import was not audited")
        if not db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.event_type == "care.journal_exported")):
            raise RuntimeError("The journal export was not audited")
        if not db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.event_type == "care.access_denied")):
            raise RuntimeError("Denied access was not audited")
        for slug in ("browser-care-household", "browser-care-admin", "browser-care-outsider"):
            user = db.scalar(select(User).where(User.slug == slug))
            if db.scalar(text("SELECT count(*) FROM care_journal_members WHERE user_id=:u"), {"u": user.id}):
                raise RuntimeError("An outsider became a member")
    else:
        raise RuntimeError("Unsupported synthetic fixture action")
print("Synthetic care journal fixture operation completed")
