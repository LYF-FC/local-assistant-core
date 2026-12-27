"""Spec 121 operator provisioning for the childcare journal. Never imported by a route.

These functions run on the privileged, table-owning connection (the restricted runtime role has only
SELECT on journals and members and could not run them). Membership writers take the same exclusive
per-journal advisory lock as runtime confirmation, so a revocation that commits first is always seen
by a confirmation that was waiting. `python -m app.care_provisioning` is the operator command with the same
guards as `app.manage` (environment, exact `--database`, table-owning connection). Who runs it on the family
installation, with which account and runbook, is open question Q6.
"""

import argparse
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from app import identity
from app.care_journal import SCOPE, lock_journal
from app.config import settings
from app.db import SessionLocal
from app.manage import require_owner_connection
from app.models import AuditEvent, CareJournal, CareJournalMember, User


def _record(db, event: str, journal_id, user: User | None = None, **after) -> None:
    db.add(
        AuditEvent(
            environment=settings.env,
            initiator_type="local_admin",
            initiator_id="trusted_host_operator",
            scope_key=SCOPE,
            event_type=event,
            entity_type="care_journal",
            entity_id=str(journal_id),
            result_status="success",
            before_json=None,
            after_json={"user_id": str(user.id), **after} if user else after or None,
            source_context={},
            metadata_json={},
        )
    )
    db.flush()


def create_journal(db, *, timezone: str, subject_id: uuid.UUID | None = None) -> CareJournal:
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError("Unknown IANA timezone") from None
    journal = CareJournal(
        id=uuid.uuid4(),
        subject_id=subject_id or uuid.uuid4(),
        timezone=timezone,
        created_at=identity.now_utc(),
    )
    db.add(journal)
    db.flush()
    _record(db, "admin.care_journal_created", journal.id)
    return journal


def add_member(db, journal_id: uuid.UUID, user: User) -> CareJournalMember:
    lock_journal(db, journal_id)
    if db.get(CareJournal, journal_id) is None:
        raise ValueError("Journal not found")
    if not user.is_active or SCOPE not in identity.memberships(db, user):
        raise ValueError("A member must be an active account holding the parents_child scope")
    if db.get(CareJournalMember, (journal_id, user.id), populate_existing=True) is not None:
        raise ValueError("Membership already exists; ended memberships are never reactivated here")
    member = CareJournalMember(
        journal_id=journal_id, user_id=user.id, active=True, granted_at=identity.now_utc()
    )
    db.add(member)
    db.flush()
    _record(db, "admin.care_member_added", journal_id, user)
    return member


def revoke_member(db, journal_id: uuid.UUID, user: User) -> CareJournalMember:
    lock_journal(db, journal_id)
    member = db.get(CareJournalMember, (journal_id, user.id), populate_existing=True)
    if member is None or not member.active:
        raise ValueError("No active membership to revoke")
    member.active = False
    member.ended_at = identity.now_utc()
    db.flush()
    _record(db, "admin.care_member_revoked", journal_id, user)
    return member


def find_user(db, slug: str) -> User:
    user = db.scalar(select(User).where(User.slug == slug))
    if user is None:
        raise ValueError("User not found")
    return user


def describe(db) -> list[str]:
    """Journals and members as plain lines: ids, slugs and state only, no entries, notes or secrets."""
    lines = []
    for journal in db.scalars(select(CareJournal).order_by(CareJournal.created_at, CareJournal.id)):
        lines.append(
            f"journal {journal.id} timezone {journal.timezone} subject {journal.subject_id}"
        )
        rows = db.execute(
            select(User.slug, CareJournalMember)
            .join(CareJournalMember, CareJournalMember.user_id == User.id)
            .where(CareJournalMember.journal_id == journal.id)
            .order_by(CareJournalMember.granted_at, User.slug)
        )
        for slug, member in rows:
            state = "active" if member.active else "ended"
            lines.append(f"  member {slug} {state} since {member.granted_at.isoformat()}")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--environment", required=True, choices=["development", "test", "family_alpha"]
    )
    parser.add_argument("action", choices=["create-journal", "add-member", "revoke-member", "list"])
    parser.add_argument("--database", help="family_alpha only: the exact dedicated database name")
    parser.add_argument("--timezone", help="create-journal: IANA timezone, e.g. Europe/Paris")
    parser.add_argument("--journal-id", type=uuid.UUID)
    parser.add_argument("--slug", help="add-member and revoke-member: the parent's account")
    args = parser.parse_args()
    if settings.env != args.environment:
        parser.error("Environment does not match the configured development/test target")
    if args.action == "create-journal" and not args.timezone:
        parser.error("--timezone is required")
    if args.action in {"add-member", "revoke-member"} and not (args.journal_id and args.slug):
        parser.error("--journal-id and --slug are required")
    family = args.environment == "family_alpha"
    if family:
        if args.database != settings.postgres_db:
            parser.error("family_alpha requires --database equal to the configured database")
        with SessionLocal() as db:  # refuse before anything is read or written
            require_owner_connection(db, args.database)
    elif args.database is not None:
        parser.error("--database applies to family_alpha only")
    with SessionLocal.begin() as db:
        if family:
            require_owner_connection(db, args.database)
        if args.action == "create-journal":
            journal = create_journal(db, timezone=args.timezone)
            print(f"Created journal {journal.id} ({args.timezone})")
        elif args.action == "list":
            print("\n".join(describe(db)) or "No journals")
        else:
            user = find_user(db, args.slug)
            if args.action == "add-member":
                add_member(db, args.journal_id, user)
            else:
                revoke_member(db, args.journal_id, user)
            print(f"Committed {args.action} for {args.slug} in journal {args.journal_id}")


if __name__ == "__main__":
    main()
