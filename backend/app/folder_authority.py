"""Write authority for the synthetic local-folder pilot (spec 081; design.md, restore authority).

Folder writes need one *current* activation, held in two places that must agree: an append-only database row
bound to the database as it physically exists, and a file in the pilot folder, outside every database backup.
A logical restore of the database invalidates the row by itself. Every request is bound to the activation that
was current when the owner made it, so a later activation releases the worker but revives no older request.

``revoke`` removes the folder file first; use it before any restore that copies the database physically, which
the database alone cannot recognise. Activation is an explicit local operator action with the database owner;
the application role can only read the authority.
"""

import argparse
import json
import secrets
import sys
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import folder_destination, identity
from app.config import settings
from app.db import SessionLocal
from app.models import AuditEvent, FilingFolderAuthority, Scope, User, UserScope

LOCK_KEY = (
    810_040  # advisory: writers and requests share it, activation and revocation exclude them
)
ACTIVATE = "activate_folder_writes"
REVOKE = "revoke_folder_writes"


def _postgres(db):
    return db.get_bind().dialect.name == "postgresql"


def shared(db):
    """Hold the authority stable until this transaction ends. Take it after the owner lock."""
    if _postgres(db):
        db.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": LOCK_KEY})


def exclusive(db):
    if _postgres(db):
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LOCK_KEY})


def current_epoch(db):
    """The one epoch that may be written for, or None. PostgreSQL decides it in ``butler_folder_epoch``."""
    if _postgres(db):
        return db.scalar(text("SELECT public.butler_folder_epoch()"))
    if settings.env != "test":
        return None  # only the in-process test database has no physical identity to bind to
    row = db.execute(
        select(FilingFolderAuthority.kind, FilingFolderAuthority.epoch)
        .order_by(FilingFolderAuthority.sequence.desc())
        .limit(1)
    ).first()
    return row.epoch if row is not None and row.kind == "activated" else None


def stale(db, row):
    """True when this folder request was not made under the current authority."""
    epoch = current_epoch(db)
    return epoch is None or row.folder_epoch != epoch


def _operator(db, operator_id):
    """An active technical admin as the audit reference; a local operator action, not a web session."""
    user = db.scalar(
        select(User)
        .join(UserScope, UserScope.user_id == User.id)
        .join(Scope, Scope.id == UserScope.scope_id)
        .where(User.id == operator_id, User.is_active.is_(True), Scope.key == "technical_admin")
        .with_for_update(read=True, of=User)
    )
    if user is None:
        raise folder_destination.FolderError(
            "An active technical-admin audit reference is required"
        )
    return user


def _record(db, kind, root_id, operator_id, epoch):
    sequence = (db.scalar(select(func.max(FilingFolderAuthority.sequence))) or 0) + 1
    values = {
        "sequence": sequence,
        "kind": kind,
        "epoch": epoch,
        "root_id": root_id,
        "operator_id": operator_id,
        "recorded_at": identity.now_utc(),
    }
    if epoch is not None and _postgres(db):
        # Not in a savepoint: the row's xmin must be this transaction.
        binding = db.execute(
            text(
                "SELECT (SELECT system_identifier::text FROM pg_control_system()) AS system_identifier, "
                "(SELECT oid::bigint FROM pg_database WHERE datname=current_database()) AS database_oid, "
                "'public.filing_executions'::regclass::oid::bigint AS filing_oid, "
                "pg_current_xact_id()::xid::text AS activation_xid"
            )
        ).one()
        values.update(binding._mapping)
    elif epoch is not None:
        values.update(system_identifier="test", database_oid=0, filing_oid=0, activation_xid="0")
    db.add(FilingFolderAuthority(**values))
    db.add(
        AuditEvent(
            environment=settings.env,
            initiator_type="local_admin",
            initiator_id=str(operator_id),
            scope_key="technical_admin",
            event_type=f"admin.filing_folder_writes_{kind}",
            entity_type="filing_folder_authority",
            entity_id=str(sequence),
            result_status="success",
            before_json=None,
            after_json={"sequence": sequence, "kind": kind},
            metadata_json={},
            source_context={},
        )
    )
    db.flush()
    return sequence


def activate(maker, destination, operator_id):
    """Release folder writes under a new epoch. Requests made before this call stay without authority."""
    epoch = secrets.token_hex(32)
    with maker.begin() as db:
        _operator(db, operator_id)
        exclusive(db)
        sequence = _record(db, "activated", destination.root_id, operator_id, epoch)
        # Written before the commit: until both agree nothing is released, whichever side fails.
        destination.write_authority(epoch)
    return sequence


def revoke(maker, destination, operator_id):
    """Withdraw folder writes. The folder file goes first, so it is gone even if the database step fails."""
    destination.remove_authority()
    with maker.begin() as db:
        _operator(db, operator_id)
        exclusive(db)
        return _record(db, "revoked", destination.root_id, operator_id, None)


def status(maker, destination):
    """Whether the two sides agree. No epoch value is printed."""
    with maker.begin() as db:
        epoch = current_epoch(db)
    held = destination.authority_epoch()
    return {
        "database_authority": epoch is not None,
        "folder_authority": held is not None,
        "writes_released": epoch is not None and held == epoch,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Local-folder write authority; development, test or the configured family installation only"
    )
    parser.add_argument("action", choices=["status", "activate", "revoke"])
    parser.add_argument("--database", help="the exact configured database name, repeated")
    parser.add_argument("--operator", type=UUID, help="active technical-admin user id")
    parser.add_argument("--decision", choices=[ACTIVATE, REVOKE])
    args = parser.parse_args(argv)
    try:
        if settings.env == "test" and not settings.postgres_db.startswith("butler_test"):
            raise folder_destination.FolderError("Disposable test database required")
        destination = folder_destination.FolderDestination()
        if args.action == "status":
            print(json.dumps(status(SessionLocal, destination), sort_keys=True))
            return
        wanted = ACTIVATE if args.action == "activate" else REVOKE
        if (
            args.decision != wanted
            or args.database != settings.postgres_db
            or args.operator is None
        ):
            raise folder_destination.FolderError(
                "The exact database, an operator and the matching decision are required"
            )
        action = activate if args.action == "activate" else revoke
        sequence = action(SessionLocal, destination, args.operator)
        print(json.dumps({"action": args.action, "sequence": sequence}, sort_keys=True))
    except folder_destination.FolderError as error:
        print(f"Refused: {error}", file=sys.stderr)
        raise SystemExit(2) from error
    except SQLAlchemyError as error:
        print("Refused: the database step failed; folder writes are not released", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
