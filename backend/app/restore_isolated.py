"""Restored-session and no-op execution quarantine on an explicitly isolated production-class restore.

The development/test commands (`app.restore_sessions`, `app.restore_execution`) are unchanged. This entry point
reuses their reviewed plan, apply, hash, lock and audit code, and adds only a proof of the target: the operator names
the environment, the restored database, its OID and the live database it must not be. The live database must not
exist on the server, and the server must hold nothing but that restored database with no other client connected.
These server facts only corroborate: that this is a separate restore server with stopped services is the operator's
own evidence. A review is bound to the cluster and environment it was made on. Nothing is relabelled.
"""

import argparse
from datetime import datetime
from uuid import UUID

import psycopg
from pydantic import Field, model_validator

from app import restore_execution, restore_sessions, work_lifecycle
from app.config import settings
from app.work_suppression_file import canonical

CLASSES = frozenset({"family_alpha", "staging", "production"})
PREFIX = "butler_restore_"
# Ordinary user databases start above this OID; a smaller one is a system or template database.
FIRST_USER_OID = 16384


class Rejected(ValueError):
    """A fixed, data-free reason the target was refused."""


class Identity(work_lifecycle.Contract):
    environment: str
    database: str = Field(pattern=r"^butler_restore_[a-z0-9_]{1,40}$")
    database_oid: int = Field(strict=True, ge=FIRST_USER_OID, le=4294967295)
    live_database: str = Field(min_length=1, max_length=63, pattern=r"^[a-zA-Z0-9_]+$")

    @model_validator(mode="after")
    def valid(self):
        if self.environment not in CLASSES:
            raise ValueError("Production-class environment required")
        if self.live_database == self.database or self.live_database.startswith(PREFIX):
            raise ValueError("The live database must be a different, non-restore database")
        return self


def check_configuration(identity: Identity) -> None:
    """Before any connection: the process must be configured for exactly this restored target."""
    if settings.env != identity.environment:
        raise Rejected("Configured environment differs from the named target")
    if settings.postgres_db != identity.database:
        raise Rejected("Configured database differs from the named target")


def target_check(identity: Identity):
    """The database-side check inside the reviewed plan; returns what binds the review to this target."""

    def check(db, name, oid):
        if name != identity.database or oid != identity.database_oid:
            raise Rejected("Database name or OID differs from the named target")
        # Before the exceptions below: the named live database may be `postgres` or a template.
        live = db.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname=%s)", (identity.live_database,)
        ).fetchone()[0]
        if live:
            raise Rejected("The named live database exists on this server")
        others = db.execute(
            "SELECT count(*) FROM pg_database WHERE NOT datistemplate AND datname NOT IN ('postgres',current_database())"
        ).fetchone()[0]
        if others:
            raise Rejected("Server must hold only the restored database (another database exists)")
        # NULL backend type counts as a client: fail closed. Autovacuum is the server's own work.
        clients = db.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND COALESCE(backend_type,'client backend')='client backend'"
        ).fetchone()[0]
        if clients:
            raise Rejected(
                "Another client is connected to the restored database; stop every consumer"
            )
        cluster = db.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[
            0
        ]
        if not cluster:
            raise Rejected("The database cluster cannot be identified")
        return {"environment": identity.environment, "cluster_id": cluster}

    return check


def run(kind: str, identity: Identity, request):
    check_configuration(identity)
    module = restore_sessions if kind == "sessions" else restore_execution
    with (
        psycopg.connect(
            settings.database_url.replace("postgresql+psycopg", "postgresql", 1),
            connect_timeout=3,
        ) as db,
        db.transaction(),
    ):
        return module.reconcile(db, request, target_check(identity))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)
    for name in ("sessions", "execution"):
        p = sub.add_parser(name)
        p.add_argument("--environment", required=True)
        p.add_argument("--restored-database", required=True)
        p.add_argument("--database-oid", required=True, type=int)
        p.add_argument("--live-database", required=True)
        p.add_argument("--operator", required=True, type=UUID)
        p.add_argument("--issued-at", type=datetime.fromisoformat)
        p.add_argument("--reviewed-hash")
        if name == "sessions":
            p.add_argument("--limit", type=int, default=100)
            p.add_argument(
                "--decision", choices=["preview", "revoke_restored_sessions"], default="preview"
            )
        else:
            p.add_argument("--scope", required=True)
            p.add_argument("--approval", action="append", default=[], type=UUID)
            p.add_argument("--job", action="append", default=[], type=UUID)
            p.add_argument(
                "--decision",
                choices=["preview", "quarantine_restored_execution"],
                default="preview",
            )
    args = parser.parse_args()
    try:
        identity = Identity(
            environment=args.environment,
            database=args.restored_database,
            database_oid=args.database_oid,
            live_database=args.live_database,
        )
        check_configuration(identity)
        common = {
            "restored_database": args.restored_database,
            "operator_id": args.operator,
            "issued_at": args.issued_at,
            "reviewed_hash": args.reviewed_hash,
            "decision": args.decision,
        }
        if args.kind == "sessions":
            request = restore_sessions.Request(**common, limit=args.limit)
        else:
            request = restore_execution.Request(
                **common,
                scope_key=args.scope,
                approval_ids=tuple(sorted(args.approval)),
                job_ids=tuple(sorted(args.job)),
            )
        result = run(args.kind, identity, request)
    except Rejected as error:
        parser.exit(2, f"Isolated recovery target rejected: {error}\n")
    except (psycopg.Error, ValueError):
        parser.exit(
            1,
            "Isolated recovery quarantine failed; inspect metadata/receipt, keep consumers stopped and preview before retry\n",
        )
    print(canonical(result).decode())


if __name__ == "__main__":
    main()
