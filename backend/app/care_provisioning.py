"""Spec 121 operator provisioning for the childcare journal. Never imported by a route.

These functions run on the privileged, table-owning connection (the restricted runtime role has only
SELECT on journals and members and could not run them). Membership writers take the same exclusive
per-journal advisory lock as runtime confirmation, so a revocation that commits first is always seen
by a confirmation that was waiting. There is no family procedure yet: who runs this, with which
account and runbook, is open question Q6. Journals are created for synthetic engineering data only.
"""

import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from app import identity
from app.care_journal import SCOPE, lock_journal
from app.config import settings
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
