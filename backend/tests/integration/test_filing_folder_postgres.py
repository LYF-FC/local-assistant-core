"""Spec 081 on a disposable PostgreSQL with the restricted runtime role (synthetic PDFs, temp roots only).

Evidence here is process-level: real worker processes killed with SIGKILL, real transactions and locks.
It is not power-loss evidence and not an acceptance of anything.
"""

import os
import threading
from pathlib import Path

import pytest
from folder_support import FolderWorker, enable_folder, folder_request, pdf_source, release_writes
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from test_documents import call as document_call
from test_filing import body
from test_filing_fence_postgres import age, due, edit
from test_filing_postgres import forget_owned_test_sources  # noqa: F401

from app import filing, filing_worker, folder_destination, identity
from app.models import FilingExecution, FilingExecutionEvent

pytestmark = pytest.mark.integration

PENDING = (
    FilingExecution.id,
    FilingExecution.owner_id,
    FilingExecution.scope_key,
    FilingExecution.document_id,
    FilingExecution.state,
    FilingExecution.attempt_started_at,
)


@pytest.fixture(autouse=True)
def retire_folder_rows(postgres_engine):
    """Sealed rows are normally permanent; a disposable database must stay downgradable for later tests."""
    yield
    with postgres_engine.begin() as db:
        db.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
        db.execute(text("ALTER TABLE filing_execution_events DISABLE TRIGGER USER"))
        db.execute(
            text(
                "DELETE FROM filing_execution_events WHERE execution_id IN "
                "(SELECT id FROM filing_executions WHERE destination='local_folder')"
            )
        )
        db.execute(text("DELETE FROM filing_executions WHERE destination='local_folder'"))
        db.execute(text("ALTER TABLE filing_executions ENABLE TRIGGER USER"))
        db.execute(text("ALTER TABLE filing_execution_events ENABLE TRIGGER USER"))


class Env:
    pass


@pytest.fixture
def env(scenario, runtime_engine, monkeypatch, tmp_path):
    client, h, _, admin, _ = scenario
    doc, receipt, path, raw = pdf_source(client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path, raw)
    release_writes(admin, folder, root_id)
    e = Env()
    e.client, e.h, e.admin, e.doc, e.receipt, e.path, e.raw = (
        client,
        h,
        admin,
        doc,
        receipt,
        path,
        raw,
    )
    e.folder, e.root_id = folder, root_id
    e.maker = sessionmaker(bind=runtime_engine, expire_on_commit=False)
    e.url = runtime_engine.url.render_as_string(hide_password=False)
    e.allowed = filing.settings.filing_folder_allowed_sha256
    e.destination = folder_destination.FolderDestination(folder, root_id)
    created = folder_request(client, h, doc, receipt)
    assert created.status_code == 201, created.json()
    e.id = created.json()["filing"]["id"]
    e.row = lambda: next_row(admin, e.id)
    e.state = lambda: state_of(admin, e.id)
    return e


def next_row(admin, identifier):
    with admin() as db:
        return db.execute(select(*PENDING).where(FilingExecution.id == identifier)).one()


def state_of(admin, identifier):
    with admin() as db:
        row = db.get(FilingExecution, identifier)
        return {
            c: getattr(row, c)
            for c in (
                "state",
                "reason",
                "attempts",
                "folder_proof",
                "folder_target",
                "revision",
                "scrubbed_at",
            )
        }


def published(env):
    target = Path(env.folder, env.path)
    return target.read_bytes() if target.exists() else None


def evidence(env):
    """Proof files only (their publication markers and scratch copies are separate entries)."""
    return sorted(n for n in os.listdir(Path(env.folder, ".evidence")) if len(n) == 64)


def test_the_runtime_role_publishes_once_and_the_intent_is_committed_and_sealed_before_the_effect(
    env,
):
    seen = {}

    def hook(point):
        if point == "before_stage":
            # Another connection already sees the claim and the sealed intent: it was committed first.
            seen.update(env.state())

    destination = folder_destination.FolderDestination(env.folder, env.root_id, hook)
    assert filing_worker.process(env.maker, env.row(), destination) == "filed"
    assert seen["state"] == "pending" and seen["attempts"] == 1 and len(seen["folder_proof"]) == 64
    assert published(env) == env.raw and evidence(env) == [seen["folder_proof"]]
    assert env.state()["state"] == "filed"
    with env.admin() as db:
        ops = [
            e.operation
            for e in db.scalars(
                select(FilingExecutionEvent)
                .where(FilingExecutionEvent.execution_id == env.id)
                .order_by(FilingExecutionEvent.revision)
            )
        ]
    assert ops == ["requested", "attempted", "filed"]
    assert filing_worker.process(env.maker, env.row(), env.destination) == "skipped"


BUMP = "revision=revision+1, updated_at=now()"


@pytest.mark.parametrize(
    "statement,message",
    [
        (
            f"UPDATE filing_executions SET {BUMP}, destination='synthetic' WHERE id=:id",
            "identity or revision is sealed",
        ),
        (
            f"UPDATE filing_executions SET {BUMP}, folder_root_id=repeat('0',36) WHERE id=:id",
            "identity or revision is sealed",
        ),
        # the intent is chosen only by the first claim, as one update with all four values
        (
            f"UPDATE filing_executions SET {BUMP}, folder_proof=repeat('f',64) WHERE id=:id",
            "proof is sealed",
        ),
        (
            f"UPDATE filing_executions SET {BUMP}, folder_sha256=repeat('f',64) WHERE id=:id",
            "proof is sealed",
        ),
        (
            (
                f"UPDATE filing_executions SET {BUMP}, attempts=1, attempt_started_at=now(), "
                "authorization_consumed_at=now(), folder_proof=repeat('f',64) WHERE id=:id"
            ),
            "proof is sealed",
        ),
    ],
)
def test_the_destination_and_the_intent_cannot_be_changed_outside_the_first_claim(
    env, runtime_engine, statement, message
):
    before = env.state()
    with pytest.raises(DBAPIError, match=message), runtime_engine.begin() as db:
        db.execute(text(statement), {"id": env.id})
    assert env.state() == before


@pytest.mark.parametrize(
    "column", ["folder_proof", "folder_sha256", "folder_size", "folder_target"]
)
def test_the_intent_of_a_claimed_filing_is_sealed(env, runtime_engine, column):
    with env.maker.begin() as db:
        assert filing_worker.claim(db, env.row(), filing.LOCAL_FOLDER)[0] == "apply"
    claimed = env.state()
    value = "'" + "e" * 64 + "'" if column != "folder_size" else "5"
    with pytest.raises(DBAPIError, match="proof is sealed"), runtime_engine.begin() as db:
        db.execute(
            text(f"UPDATE filing_executions SET {BUMP}, {column}={value} WHERE id=:id"),
            {"id": env.id},
        )
    with pytest.raises(DBAPIError, match="proof is sealed"), runtime_engine.begin() as db:
        db.execute(
            text(f"UPDATE filing_executions SET {BUMP}, {column}=NULL WHERE id=:id"), {"id": env.id}
        )
    assert env.state() == claimed


def test_a_synthetic_row_can_never_carry_folder_fields_or_gain_them(
    env, runtime_engine, scenario, monkeypatch
):
    client, h, _, _, _ = scenario
    doc, receipt, _path, _raw = pdf_source(client, h, monkeypatch)
    created = client.post("/api/v1/filing/request", headers=h, json=body(doc, receipt))
    assert created.status_code == 201
    identifier = created.json()["filing"]["id"]
    for statement in (
        f"UPDATE filing_executions SET {BUMP}, folder_proof=repeat('a',64) WHERE id=:id",
        f"UPDATE filing_executions SET {BUMP}, destination='local_folder', folder_root_id=repeat('a',36) WHERE id=:id",
    ):
        with pytest.raises(DBAPIError), runtime_engine.begin() as db:
            db.execute(text(statement), {"id": identifier})
    # and the folder worker cannot see it
    assert filing_worker.candidates(env.maker(), 100, filing.LOCAL_FOLDER) is not None
    with env.maker() as db:
        assert identifier not in {
            str(r.id) for r in filing_worker.candidates(db, 100, filing.LOCAL_FOLDER)
        }


def test_forgetting_waits_for_an_effect_in_progress_and_never_recalls_it(env):
    entered, release = threading.Event(), threading.Event()

    def hook(point):
        if point == "before_stage":
            entered.set()
            assert release.wait(30)

    outcome = {}
    worker = threading.Thread(
        target=lambda: outcome.update(
            result=filing_worker.process(
                env.maker,
                env.row(),
                folder_destination.FolderDestination(env.folder, env.root_id, hook),
            )
        )
    )
    worker.start()
    assert entered.wait(30)
    forgotten = {}
    forgetter = threading.Thread(
        target=lambda: forgotten.update(
            response=document_call(env.client, env.h, env.doc, "forget")
        )
    )
    forgetter.start()
    forgetter.join(1.0)
    assert forgetter.is_alive(), "forgetting must wait for the effect (it needs the source lock)"
    release.set()
    worker.join(30)
    forgetter.join(30)
    assert outcome["result"] == "filed"
    assert forgotten["response"].status_code == 200, forgotten["response"].text
    assert published(env) == env.raw  # forgetting cannot recall the copy
    after = env.state()
    assert (
        after["state"] == "filed"
        and after["scrubbed_at"] is not None
        and after["folder_target"] is None
    )


def test_a_forget_that_committed_first_means_no_effect(env):
    assert document_call(env.client, env.h, env.doc, "forget").status_code == 200
    assert filing_worker.process(env.maker, env.row(), env.destination) == "skipped"
    assert published(env) is None and evidence(env) == []
    assert env.state()["state"] == "cancelled"


def test_a_stale_claimant_fails_the_fence_before_any_effect(env):
    maker = env.maker
    with maker.begin() as db:
        action, payload = filing_worker.claim(db, env.row(), filing.LOCAL_FOLDER)
    assert action == "apply"
    stale_fence = payload[-1]
    age(env.admin, env.row())
    with maker.begin() as db:
        assert filing_worker.claim(db, env.row(), filing.LOCAL_FOLDER)[0] == "unknown"
    assert filing_worker.publish_locked(maker, env.row(), stale_fence, env.destination) == "skipped"
    assert published(env) is None and evidence(env) == []


@pytest.mark.parametrize("point", ["before_stage", "during_stage", "after_stage", "after_link"])
def test_a_real_worker_kill_at_each_point_is_recovered_by_a_fresh_process(env, point):
    worker = FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id, point).start()
    try:
        assert worker.wait_reached() == point
        worker.kill()
    finally:
        worker.stop()
    assert env.state()["state"] == "pending" and env.state()["attempts"] == 1
    linked = point == "after_link"
    assert (published(env) == env.raw) is linked
    proof = env.state()["folder_proof"]
    age(env.admin, env.row())
    fresh = FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id).start()
    assert fresh.finish() == "unknown"
    due(env.admin, env.row())
    fresh = FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id).start()
    assert fresh.finish() == ("filed" if linked else "retried")
    if not linked:
        fresh = FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id).start()
        assert fresh.finish() == "filed"
    done = env.state()
    assert done["state"] == "filed" and done["folder_proof"] == proof
    assert published(env) == env.raw and evidence(env) == [proof]
    assert os.stat(Path(env.folder, env.path)).st_nlink == 2


def fresh_process(env):
    return FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id).start().finish()


def kill_at(env, point):
    worker = FolderWorker(env.url, env.folder, env.root_id, env.allowed, env.id, point).start()
    try:
        assert worker.wait_reached() == point
        worker.kill()
    finally:
        worker.stop()


def reconcile_twice_and_stay_held(env):
    age(env.admin, env.row())
    assert fresh_process(env) == "unknown"
    for _ in range(2):
        due(env.admin, env.row())
        assert fresh_process(env) == "unknown"
    held = env.state()
    assert held["state"] == "unknown" and held["reason"] == "ownership_unproven"
    assert held["attempts"] == 1


@pytest.mark.parametrize(
    "point,disturbance",
    [
        ("after_intent", "none"),
        ("after_link", "deleted"),
        ("after_link", "moved"),
        ("after_link", "replaced"),
    ],
)
def test_a_killed_publication_that_cannot_be_proven_stays_unknown_and_is_never_recreated(
    env, point, disturbance
):
    kill_at(env, point)
    target = Path(env.folder, env.path)
    if disturbance == "deleted":
        target.unlink()
    elif disturbance == "moved":
        target.rename(Path(env.folder, "moved.pdf"))
    elif disturbance == "replaced":
        target.unlink()
        target.write_bytes(env.raw)  # identical bytes, someone else's file
    inode = target.stat().st_ino if target.exists() else None
    reconcile_twice_and_stay_held(env)
    assert (target.stat().st_ino if target.exists() else None) == inode


def test_unreadable_proof_after_a_kill_holds_until_it_can_be_read_again(env):
    assert os.geteuid() != 0, "permission cases need an unprivileged user"
    kill_at(env, "after_stage")
    proof = Path(env.folder, ".evidence", env.state()["folder_proof"])
    proof.chmod(0)
    try:
        reconcile_twice_and_stay_held(env)
        assert published(env) is None and proof.exists()
    finally:
        proof.chmod(0o644)
    due(env.admin, env.row())
    assert fresh_process(env) == "retried"  # now non-publication is proven again
    assert fresh_process(env) == "filed" and published(env) == env.raw


def test_restoring_an_older_database_against_a_newer_folder_never_writes_or_adopts(env):
    assert filing_worker.process(env.maker, env.row(), env.destination) == "filed"
    proof = env.state()["folder_proof"]
    # Simulate the restore: the row returns to its unclaimed state; the folder keeps the newer evidence.
    edit(
        env.admin,
        env.id,
        state="pending",
        attempts=0,
        reason=None,
        folder_proof=None,
        folder_target=None,
        folder_sha256=None,
        folder_size=None,
        attempt_started_at=None,
        resolved_at=None,
        authorization_consumed_at=None,
        next_attempt_at=identity.now_utc(),
    )
    result = filing_worker.run_once(env.destination, env.maker)
    assert result["quarantined"] == 1 and result["filed"] == 0 and result["skipped"] >= 1
    assert env.state()["attempts"] == 0 and evidence(env) == [proof]
    # A reconcile-only pass never writes either, even once the quarantine is explained.
    assert filing_worker.run_once(env.destination, env.maker, reconcile_only=True)["filed"] == 0


def test_a_restored_in_flight_intent_is_matched_to_its_exact_evidence(env):
    def hook(point):
        if point == "after_link":
            raise SystemExit

    with pytest.raises(SystemExit):
        filing_worker.process(
            env.maker,
            env.row(),
            folder_destination.FolderDestination(env.folder, env.root_id, hook),
        )
    age(env.admin, env.row())
    assert filing_worker.run_once(env.destination, env.maker)["unknown"] == 1
    due(env.admin, env.row())
    result = filing_worker.run_once(env.destination, env.maker, reconcile_only=True)
    assert result["filed"] == 1 and result["quarantined"] == 0
    assert env.state()["state"] == "filed" and len(evidence(env)) == 1


def test_a_second_filing_for_a_taken_name_collides_and_the_first_copy_stays(
    env, monkeypatch, scenario
):
    assert filing_worker.process(env.maker, env.row(), env.destination) == "filed"
    # A later, different request can never replace the filed copy: plant a foreign file over a new name.
    assert published(env) == env.raw
    target = Path(env.folder, env.path)
    inode = target.stat().st_ino
    other = folder_destination.FolderDestination(env.folder, env.root_id)
    assert (
        other.publish("d" * 64, env.path, env.raw, other.authority_epoch())
        == filing.Outcome.COLLISION
    )
    assert target.stat().st_ino == inode


def test_the_migration_refuses_a_downgrade_while_a_local_folder_filing_exists(env):
    import subprocess

    backend = Path(__file__).resolve().parents[2]
    refused = subprocess.run(
        ["alembic", "downgrade", "0038_work_status_audit_category"],
        cwd=backend,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode != 0 and "Downgrade refused" in (refused.stdout + refused.stderr)
    assert env.state()["state"] == "pending"
