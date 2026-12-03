# ruff: noqa: F811 - pytest fixtures shared with the spec 081 modules are imported by name
"""Spec 081 write authority on a disposable PostgreSQL: physical binding, guards, real roles and locks.

The real dump and restore is scripts/test-db-restore.sh; here a copied database stands for one other
physical identity. Process-level evidence only.
"""

import subprocess
import threading
from pathlib import Path

import pytest
from folder_support import folder_request, release_writes, technical_admin
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from test_filing_fence_postgres import age, due
from test_filing_folder_postgres import (  # noqa: F401
    BUMP,
    env,
    evidence,
    forget_owned_test_sources,
    fresh_process,
    kill_at,
    published,
    retire_folder_rows,
)
from test_invoice_filing import approved

from app import filing, filing_worker, folder_authority, folder_destination
from app.runtime_role import configure

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
COLUMNS = (
    "sequence,kind,epoch,root_id,operator_id,system_identifier,database_oid,filing_oid,"
    "activation_xid,recorded_at"
)


def replayed(sequence, letter, database_oid="database_oid", xid="activation_xid"):
    """SQL that puts the latest activation back with a few values replaced."""
    return (
        f"INSERT INTO filing_folder_authority ({COLUMNS}) SELECT {sequence},kind,repeat('{letter}',64),"
        f"root_id,operator_id,system_identifier,{database_oid},filing_oid,{xid},recorded_at "
        "FROM filing_folder_authority ORDER BY sequence DESC LIMIT 1"
    )


def epoch_of(engine):
    with engine.connect() as db:
        return db.scalar(text("SELECT public.butler_folder_epoch()"))


def revoke(env):
    folder_authority.revoke(env.admin, env.destination, technical_admin(env.admin))


def activate(env):
    release_writes(env.admin, env.folder, env.root_id)


def run(env, **options):
    return filing_worker.run_once(env.destination, env.maker, **options)


def nothing_written(env):
    assert published(env) is None and evidence(env) == []


def test_the_runtime_role_reads_the_authority_and_can_never_grant_it(env, runtime_engine):
    assert epoch_of(runtime_engine) == env.destination.authority_epoch()
    for statement in (
        replayed("sequence+1000", "a"),
        "UPDATE filing_folder_authority SET epoch=repeat('a',64)",
        "DELETE FROM filing_folder_authority",
        "TRUNCATE filing_folder_authority",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), runtime_engine.begin() as db:
            db.execute(text(statement))
    with (
        pytest.raises(DBAPIError, match="must be owner"),
        runtime_engine.begin() as db,
    ):
        db.execute(text("ALTER TABLE filing_folder_authority DISABLE TRIGGER USER"))


@pytest.mark.parametrize(
    "statement,message",
    [
        ("UPDATE filing_folder_authority SET epoch=repeat('a',64)", "append-only"),
        ("DELETE FROM filing_folder_authority", "append-only"),
        ("TRUNCATE filing_folder_authority", "append-only"),
        # an old activation row put back verbatim, as a data-only restore would, is refused
        (replayed("sequence+1", "b"), "must bind the database"),
        (
            replayed("sequence+1", "c", "database_oid+1", "pg_current_xact_id()::xid"),
            "must bind the database",
        ),
        (replayed("sequence", "d", xid="pg_current_xact_id()::xid"), "append-only"),
    ],
)
def test_even_the_owner_cannot_rewrite_or_replay_authority_history(
    env, postgres_engine, statement, message
):
    before = epoch_of(postgres_engine)
    with pytest.raises(DBAPIError, match=message), postgres_engine.begin() as db:
        db.execute(text(statement))
    assert epoch_of(postgres_engine) == before is not None


def test_an_activation_inserted_without_its_guards_is_still_not_current(
    env, postgres_engine, runtime_engine
):
    """What a restore leaves behind: the same values in a row that a different transaction inserted."""
    with postgres_engine.begin() as db:
        db.execute(text("ALTER TABLE filing_folder_authority DISABLE TRIGGER USER"))
        db.execute(text(replayed("sequence+1", "e")))
        db.execute(text("ALTER TABLE filing_folder_authority ENABLE TRIGGER USER"))
    assert epoch_of(runtime_engine) is None
    result = run(env)
    assert result["filed"] == 0 and result["skipped"] == 1
    refused = folder_request(env.client, env.h, env.doc, env.receipt)
    assert refused.status_code in {200, 422}  # a replay of the existing row, never a new one
    nothing_written(env)
    activate(env)  # a real activation supersedes it and withdraws the old request
    assert run(env)["cancelled"] == 1
    assert env.state()["reason"] == "authority_expired"
    nothing_written(env)


def test_a_copy_of_the_database_is_not_activated(env, postgres_engine, runtime_engine):
    """A different physical database with identical rows: the activation does not carry over."""
    assert epoch_of(postgres_engine) is not None
    copy = "butler_test_folder_copy"
    server = create_engine(
        postgres_engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    source = postgres_engine.url.database
    try:
        postgres_engine.dispose()
        runtime_engine.dispose()  # a template copy needs the source database idle
        with server.connect() as db:
            db.execute(text(f"DROP DATABASE IF EXISTS {copy}"))
            db.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname=:name AND pid<>pg_backend_pid()"
                ),
                {"name": source},
            )
            db.execute(text(f"CREATE DATABASE {copy} TEMPLATE {source}"))
        other = create_engine(postgres_engine.url.set(database=copy))
        try:
            with other.connect() as db:
                assert db.scalar(text("SELECT count(*) FROM filing_folder_authority")) >= 1
            assert epoch_of(other) is None
        finally:
            other.dispose()
    finally:
        with server.connect() as db:
            db.execute(text(f"DROP DATABASE IF EXISTS {copy}"))
        server.dispose()


def test_the_database_itself_refuses_an_attempt_or_a_new_request_without_authority(
    env, runtime_engine
):
    revoke(env)
    claim = (
        f"UPDATE filing_executions SET {BUMP}, attempts=1, attempt_started_at=now(), "
        "authorization_consumed_at=now(), folder_proof=repeat('f',64), folder_target='invoices/a/b.pdf', "
        "folder_sha256=repeat('f',64), folder_size=5 WHERE id=:id"
    )
    with pytest.raises(DBAPIError, match="current write authority"), runtime_engine.begin() as db:
        db.execute(text(claim), {"id": env.id})
    rebind = f"UPDATE filing_executions SET {BUMP}, folder_epoch=repeat('f',64) WHERE id=:id"
    with (
        pytest.raises(DBAPIError, match="authority binding is sealed"),
        runtime_engine.begin() as db,
    ):
        db.execute(text(rebind), {"id": env.id})
    activate(env)
    with pytest.raises(DBAPIError, match="current write authority"), runtime_engine.begin() as db:
        db.execute(text(claim), {"id": env.id})  # a newer authority does not cover the old request
    for epoch in ("NULL", "repeat('f',64)"):
        with (
            pytest.raises(DBAPIError, match="current write authority"),
            runtime_engine.begin() as db,
        ):
            db.execute(
                text(
                    "INSERT INTO filing_executions (id,document_id,owner_id,scope_key,plan_revision,"
                    "source_revision,destination_key,destination,folder_root_id,folder_epoch,revision,"
                    "state,attempts,next_attempt_at,created_at,updated_at) SELECT gen_random_uuid(),"
                    "document_id,owner_id,scope_key,plan_revision,source_revision,destination_key,"
                    f"destination,folder_root_id,{epoch},1,'pending',0,now(),now(),now() "
                    "FROM filing_executions WHERE id=:id"
                ),
                {"id": env.id},
            )
    assert env.state()["attempts"] == 0
    nothing_written(env)


def test_release_after_withdrawal_ends_the_old_request_and_a_new_exact_one_files(env):
    revoke(env)
    assert run(env)["skipped"] == 1
    assert env.state()["state"] == "pending"
    nothing_written(env)
    activate(env)
    assert run(env)["cancelled"] == 1
    assert env.state()["reason"] == "authority_expired" and env.state()["attempts"] == 0
    assert fresh_process(env) == "skipped"
    nothing_written(env)
    receipt = approved(env.client, env.h, env.doc, env.receipt)
    created = folder_request(
        env.client, env.h, env.doc, env.receipt, expected_review_revision=receipt["review_revision"]
    )
    assert created.status_code == 201, created.json()
    assert run(env)["filed"] == 1
    assert published(env) == env.raw and len(evidence(env)) == 1


def test_a_killed_attempt_that_published_nothing_is_not_retried_under_a_later_authority(env):
    kill_at(env, "after_stage")
    activate(env)
    age(env.admin, env.row())
    assert fresh_process(env) == "unknown"
    due(env.admin, env.row())
    assert fresh_process(env) == "cancelled"
    assert env.state()["reason"] == "authority_expired" and published(env) is None


def test_a_killed_publication_is_still_proven_read_only_after_withdrawal(env):
    kill_at(env, "after_link")
    inode = Path(env.folder, env.path).stat().st_ino
    revoke(env)
    age(env.admin, env.row())
    assert fresh_process(env) == "unknown"
    due(env.admin, env.row())
    assert fresh_process(env) == "filed"
    assert Path(env.folder, env.path).stat().st_ino == inode and len(evidence(env)) == 1


def test_withdrawal_waits_for_an_effect_in_progress(env):
    entered, release = threading.Event(), threading.Event()

    def hook(point):
        if point == "before_stage":
            entered.set()
            assert release.wait(30)

    outcome = {}
    destination = folder_destination.FolderDestination(env.folder, env.root_id, hook)
    worker = threading.Thread(
        target=lambda: outcome.update(
            result=filing_worker.process(env.maker, env.row(), destination)
        )
    )
    worker.start()
    assert entered.wait(30)
    operator = technical_admin(env.admin)
    withdrawn = threading.Thread(
        target=lambda: outcome.update(
            revoked=folder_authority.revoke(
                env.admin,
                folder_destination.FolderDestination(env.folder, env.root_id),
                operator,
            )
        )
    )
    withdrawn.start()
    withdrawn.join(1.0)
    assert withdrawn.is_alive(), "withdrawal must wait for the effect"
    release.set()
    worker.join(30)
    withdrawn.join(30)
    assert outcome["result"] == "filed" and "revoked" in outcome
    assert env.destination.authority_epoch() is None


def migrate(*args):
    return subprocess.run(
        ["alembic", *args], cwd=BACKEND, capture_output=True, text=True, check=False
    )


def test_a_pending_request_from_before_this_migration_can_never_be_written(env, postgres_engine):
    """An older backup at the previous revision, migrated forward: no binding, so no authority ever."""
    with postgres_engine.begin() as db:
        saved = db.execute(
            text(
                "SELECT document_id,owner_id,scope_key,plan_revision,source_revision,destination_key,"
                "folder_root_id FROM filing_executions WHERE id=:id"
            ),
            {"id": env.id},
        ).one()
        db.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
        db.execute(text("ALTER TABLE filing_execution_events DISABLE TRIGGER USER"))
        db.execute(
            text("DELETE FROM filing_execution_events WHERE execution_id=:id"), {"id": env.id}
        )
        db.execute(text("DELETE FROM filing_executions WHERE id=:id"), {"id": env.id})
        db.execute(text("ALTER TABLE filing_executions ENABLE TRIGGER USER"))
        db.execute(text("ALTER TABLE filing_execution_events ENABLE TRIGGER USER"))
    postgres_engine.dispose()
    down = migrate("downgrade", "0039_filing_local_folder")
    try:
        assert down.returncode == 0, down.stdout + down.stderr
        with postgres_engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO filing_executions (id,document_id,owner_id,scope_key,plan_revision,"
                    "source_revision,destination_key,destination,folder_root_id,revision,state,attempts,"
                    "next_attempt_at,created_at,updated_at) VALUES (:id,:d,:o,:s,:p,:r,:k,'local_folder',"
                    ":root,1,'pending',0,now(),now(),now())"
                ),
                {
                    "id": env.id,
                    "d": saved.document_id,
                    "o": saved.owner_id,
                    "s": saved.scope_key,
                    "p": saved.plan_revision,
                    "r": saved.source_revision,
                    "k": saved.destination_key,
                    "root": saved.folder_root_id,
                },
            )
    finally:
        postgres_engine.dispose()
        up = migrate("upgrade", "head")
        assert up.returncode == 0, up.stdout + up.stderr
    with postgres_engine.begin() as db:
        configure_runtime(db)
    # The folder still holds an authority file, but the migrated database holds no activation.
    assert run(env)["skipped"] == 1
    nothing_written(env)
    activate(env)
    assert run(env)["cancelled"] == 1
    assert env.state()["reason"] == "authority_expired"
    nothing_written(env)
    refused = migrate("downgrade", "0039_filing_local_folder")
    assert (
        refused.returncode != 0
        and "would regain write authority" in refused.stdout + refused.stderr
    )


def configure_runtime(db):
    from conftest import RUNTIME_PASSWORD

    configure(db.connection.driver_connection, RUNTIME_PASSWORD)


def test_a_synthetic_filing_runs_without_any_folder_authority(env, scenario, monkeypatch):
    from folder_support import pdf_source
    from test_filing import body

    revoke(env)
    client, h, _, _, _ = scenario
    doc, receipt, _path, _raw = pdf_source(client, h, monkeypatch)
    assert (
        client.post("/api/v1/filing/request", headers=h, json=body(doc, receipt)).status_code == 201
    )
    assert filing_worker.run_once(filing.SyntheticDestination(), env.maker)["filed"] >= 1
