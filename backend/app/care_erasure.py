"""Spec 142: the operator's full erase of one childcare journal, and the guard against older backups. No route uses it.

It runs on the privileged, table-owning connection, like ``app.care_provisioning``. The application's own role still
cannot delete anything. A record of erased journals is kept in one file outside the database and outside its backups:
an older backup brings an erased journal back, and only something it does not contain can say so. The file holds
journal ids and times, nothing about a child.

    python -m app.care_erasure --environment <env> init      --record /erasures/erased-journals.jsonl
    python -m app.care_erasure --environment <env> erase     --record ... --journal-id <id> --confirm <id> < export.json
    python -m app.care_erasure --environment <env> check     --record ...
    python -m app.care_erasure --environment <env> reconcile --record ...
    python -m app.care_erasure --environment <env> serve     --record ...    (the guard, asked at every API start)
"""

import argparse
import fcntl
import json
import os
import re
import socketserver
import sys
import uuid
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import identity
from app.care_journal import SCOPE, export_bytes, export_document, lock_journal
from app.config import settings
from app.db import SessionLocal, engine
from app.erasure_gate import OK, PORT, REFUSED
from app.manage import require_owner_connection
from app.models import (
    AuditEvent,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    CareFoodDecision,
    CareJournal,
    CareJournalMember,
    CareMedicinePlan,
    CareReminderMark,
)

HEADER = {"format": "butler-care-erasures", "version": 1}
MAX_EXPORT = 256 * 1024 * 1024
ERASED, AGAIN = "admin.care_journal_erased", "admin.care_journal_erased_again"
# Children before the rows they point to. The journal itself comes last.
OWNED = (
    CareReminderMark,
    CareMedicinePlan,
    CareFoodDecision,
    CareConfirmationReceipt,
    CareEntryRevision,
    CareEntry,
    CareJournalMember,
)
TABLES = {model.__tablename__ for model in OWNED} | {CareJournal.__tablename__}


class Refused(ValueError):
    """A reason in plain words, without any content of the journal."""


# --- the record ---


def read_record(path: Path) -> dict[uuid.UUID, str]:
    """Journal id to the time of its erase. Anything unexpected refuses: a damaged record must not read as empty."""
    try:
        lines = path.read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeDecodeError):
        raise Refused("The record of erased journals is missing or unreadable") from None
    try:
        if not lines or json.loads(lines[0]) != HEADER:
            raise ValueError
        found = {}
        for line in lines[1:]:
            row = json.loads(line)
            if set(row) != {"journal_id", "erased_at"}:
                raise ValueError
            datetime.fromisoformat(row["erased_at"])
            found[uuid.UUID(row["journal_id"])] = row["erased_at"]
        return found
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Refused("The record of erased journals is damaged") from None


def _sync_folder(path: Path) -> None:
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def create_record(path: Path) -> None:
    try:
        with open(path, "x", encoding="ascii") as file:
            file.write(json.dumps(HEADER) + "\n")
            file.flush()
            os.fsync(file.fileno())
        _sync_folder(path)
    except FileExistsError:
        raise Refused("A record already exists there; it is never replaced") from None
    except OSError:
        raise Refused("The record cannot be written in that folder") from None


def _store_again(path: Path, file) -> None:
    """Write the same bytes again and wait for the disk.

    The lines may come from an attempt that stopped before its own wait ended. After a failed wait the system can take
    the lines for stored, so waiting a second time is not enough: they have to be written again.
    """
    file.seek(0)
    content = file.read()
    file.seek(0)
    file.write(content)
    file.flush()
    os.fsync(file.fileno())
    _sync_folder(path)


def store_record(path: Path) -> None:
    """The record as it is, on the disk before this returns. Needed before anything is deleted because of it."""
    try:
        with open(path, "r+", encoding="ascii") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            read_record(path)
            _store_again(path, file)
    except OSError:
        raise Refused("The record cannot be written; nothing was erased") from None


def add_to_record(path: Path, journal_id: uuid.UUID, at: datetime) -> None:
    """One journal, on the disk before this returns, also when an earlier attempt already wrote its line."""
    try:
        with open(path, "r+", encoding="ascii") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            if journal_id in read_record(path):
                _store_again(path, file)
                return
            file.seek(0, os.SEEK_END)
            row = {"journal_id": str(journal_id), "erased_at": at.isoformat()}
            file.write(json.dumps(row) + "\n")
            file.flush()
            os.fsync(file.fileno())
            _sync_folder(path)
    except OSError:
        raise Refused("The record cannot be written; nothing was erased") from None


# --- the database ---


def unknown_tables(db) -> list[str]:
    """Tables that point at a journal and that this command does not know. A later migration has to add them here."""
    found = inspect(db.connection())
    return sorted(
        name
        for name in found.get_table_names()
        if name not in TABLES
        and (
            name.startswith("care_")
            or any(key["referred_table"] in TABLES for key in found.get_foreign_keys(name))
            or any(column["name"] == "journal_id" for column in found.get_columns(name))
        )
    )


def remove(db, journal_id: uuid.UUID) -> dict[str, int]:
    """Delete every row of one journal. The caller holds its lock and commits."""
    unknown = unknown_tables(db)
    if unknown:
        raise Refused("This version does not know how to erase: " + ", ".join(unknown))
    counts = {}
    for model in OWNED:
        done = db.execute(delete(model).where(model.journal_id == journal_id))
        counts[model.__tablename__] = done.rowcount
    db.execute(delete(CareJournal).where(CareJournal.id == journal_id))
    for model in OWNED:
        if db.scalar(select(func.count()).select_from(model).where(model.journal_id == journal_id)):
            raise Refused("Rows of the journal were left; nothing was erased")
    return counts


def _audit(db, event: str, journal_id: uuid.UUID, counts: dict[str, int]) -> None:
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
            after_json=counts,
            source_context={},
            metadata_json={},
        )
    )
    db.flush()


def newest_record(db, record: Path) -> dict[uuid.UUID, str]:
    """The record, refused when this database knows of an erase, first or repeated, that it does not hold."""
    recorded = read_record(record)
    events = select(AuditEvent.entity_id).where(AuditEvent.event_type.in_((ERASED, AGAIN)))
    if set(db.scalars(events)) - {str(i) for i in recorded}:
        raise Refused(
            "This database knows of an erase that the record does not hold. The record is an old copy: use the newest"
        )
    return recorded


def erase(db, journal_id: uuid.UUID, export: bytes, record: Path) -> dict[str, int]:
    """Erase one journal, if ``export`` is its complete file as of now. The caller commits.

    The record is written first. If the commit then fails, ``check`` finds the journal and says so, and the same command
    finishes the work. The other order could lose the record of an erase that happened.
    """
    lock_journal(db, journal_id)
    recorded = newest_record(db, record)
    journal = db.get(CareJournal, journal_id, populate_existing=True)
    if journal is None:
        raise Refused(
            "That journal is already erased" if journal_id in recorded else "Journal not found"
        )
    document, _ = export_document(db, journal)
    if export != export_bytes(document):
        raise Refused(
            "The file is not the complete export of the journal as it is now. Export it again, keep that file, "
            "and repeat. Nothing was erased"
        )
    counts = remove(db, journal_id)
    _audit(db, ERASED, journal_id, counts)
    add_to_record(record, journal_id, identity.now_utc())
    return counts


def returned(db, record: Path) -> list[uuid.UUID]:
    """Erased journals that are in this database again, as after the restore of an older backup."""
    recorded = newest_record(db, record)
    return sorted(set(db.scalars(select(CareJournal.id))) & set(recorded))


def reconcile(db, record: Path) -> int:
    """Erase again what an older backup brought back. The caller commits."""
    found = returned(db, record)
    if found:
        store_record(record)
    for journal_id in found:
        lock_journal(db, journal_id)
        _audit(db, AGAIN, journal_id, remove(db, journal_id))
    return len(found)


def compact(target) -> bool:
    """Rewrite the tables, so that the deleted rows leave the database files. The erase stands without it."""
    if target.dialect.name != "postgresql":
        return True
    try:
        with target.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            connection.execute(text("SET lock_timeout='30s'"))
            for name in sorted(TABLES):
                if not re.fullmatch(r"care_[a-z_]+", name):
                    return False
                connection.execute(text(f"VACUUM (FULL) public.{name}"))
        return True
    except SQLAlchemyError:  # only the outcome is reported
        return False


# --- the guard ---


def check(record: Path) -> tuple[int, str]:
    """The outcome for the operator and for the guard: 0 when Butler may start. It only reads."""
    try:
        with SessionLocal() as db:
            found = returned(db, record)
    except Refused as error:
        return 2, f"Refused: {error}."
    except SQLAlchemyError:  # its message could quote a statement
        return 4, "The database refused or could not be reached. Butler must not start."
    if found:
        return 3, (
            f"{len(found)} erased journal(s) are back, as after an older backup. "
            "Butler must not start. Run reconcile first."
        )
    return 0, "No erased journal is in this database."


class Guard(socketserver.TCPServer):
    """Checks anew for every connection and answers yes or no, nothing else.

    The check needs the audit trail, which the API's own account cannot read. So the API asks here at each of its
    starts (``app.erasure_gate``) and gets neither the privileged password nor a new right.
    """

    allow_reuse_address = True

    def __init__(self, address, record: Path):
        self.record, self.said = record, ""
        super().__init__(address, Answer)


class Answer(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        code, said = check(self.server.record)
        if said != self.server.said:  # a changed outcome once, not one line per question
            print(said, file=sys.stderr, flush=True)
            self.server.said = said
        engine.dispose()  # no idle connection that would hold up a restore
        self.request.sendall(REFUSED if code else OK)


# --- the command ---


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--environment", required=True, choices=["development", "test", "family_alpha"]
    )
    parser.add_argument("action", choices=["init", "erase", "check", "reconcile", "serve"])
    parser.add_argument("--database", help="family_alpha only: the exact dedicated database name")
    parser.add_argument("--record", required=True, type=Path, help="the record of erased journals")
    parser.add_argument("--journal-id", type=uuid.UUID)
    parser.add_argument("--confirm", type=uuid.UUID, help="erase: the journal id a second time")
    args = parser.parse_args(argv)
    if settings.env != args.environment:
        parser.error("Environment does not match the configured target")
    # ``check`` and ``serve`` only read, and decide about every start: they take the configured database as it is.
    family = args.environment == "family_alpha" and args.action in {"erase", "reconcile"}
    if family and args.database != settings.postgres_db:
        parser.error("family_alpha requires --database equal to the configured database")
    if not family and args.database is not None:
        parser.error("--database applies to erase and reconcile in family_alpha only")
    if args.action == "erase" and (args.journal_id is None or args.confirm != args.journal_id):
        parser.error("erase needs --journal-id and the same id in --confirm")
    if args.action != "erase" and (args.journal_id or args.confirm):
        parser.error("--journal-id and --confirm belong to erase")
    if args.action == "serve":
        with Guard(("0.0.0.0", PORT), args.record) as guard:  # nosec B104 - internal network only
            guard.serve_forever()
        return 0
    if args.action == "check":
        code, said = check(args.record)
        print(said, file=sys.stderr if code else sys.stdout)
        return code
    try:
        if args.action == "init":
            create_record(args.record)
            print("Created the record. Copy it to a second place outside the database backups.")
            return 0
        export = b""
        if args.action == "erase":
            export = sys.stdin.buffer.read(MAX_EXPORT + 1)
            if not export or len(export) > MAX_EXPORT:
                raise Refused("Give the exported file on standard input")
        with SessionLocal.begin() as db:
            target = db.get_bind()
            if family:
                require_owner_connection(db, args.database)
            if args.action == "reconcile":
                done = reconcile(db, args.record)
            else:
                erase(db, args.journal_id, export, args.record)
                done = 1
    except Refused as error:
        print(f"Refused: {error}.", file=sys.stderr)
        return 2
    except ValueError as error:  # the owner-connection check
        print(f"Refused: {error}.", file=sys.stderr)
        return 2
    except SQLAlchemyError:  # its message could quote a statement
        print(
            "The database refused or could not be reached. Run check before anything else.",
            file=sys.stderr,
        )
        return 4
    if not done:
        print("Nothing to erase again.")
        return 0
    print(
        "Erased. "
        + ("" if compact(target) else "The database files were not compacted: run VACUUM. ")
    )
    print(
        "Copy the record to its second place now. Older backups still hold the journal until they are deleted."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
