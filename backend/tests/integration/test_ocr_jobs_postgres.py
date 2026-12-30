"""Spec 120 (provisional number) on a disposable PostgreSQL: migration 0056, the seal, the grants, the fence.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database ``ws`` or
``fresh_database`` fixtures: an ``ocr_jobs`` row can never be deleted (the seal and the grants forbid it),
so it must not reach the shared migrated database, whose later downgrade tests would then refuse (0056
refuses to go down while any job exists).
"""

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_ocr_jobs import Parser, again, parsed, queue, view
from test_pdf_ingestion import pdf_upload

from app import identity, ocr_jobs, pdf_ingestion
from app import upload_limits as limits
from app.config import settings
from app.models import DocumentVersion, OcrJob

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
HEAD = "0064_care_medicine_plans"  # the migration head; the OCR change is 0056 and spec 122 sits on top
PREVIOUS = "0055_filing_opaque_original"


def alembic(name, *args):
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "BUTLER_POSTGRES_DB": name},
        capture_output=True,
        text=True,
        check=False,
    )


def scalar(engine, statement, **values):
    with engine.connect() as connection:
        return connection.scalar(text(statement), values)


def execute(engine, statement, **values):
    with engine.begin() as connection:
        connection.execute(text(statement), values)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "ocr_background_enabled", True)


def background(extraction):
    """The marker only the background job writes (``ocr_jobs.apply``); the database lets only it pass two pages."""
    return {**extraction, "mode": "background"}


def clock_ahead(monkeypatch, seconds):
    """Move the application clock (``identity.now_utc``, which every job step reads) forward.

    The seal forbids rewriting a job into the state it is already in, so the test never edits timestamps in
    place: it lets the real lifecycle (claim, reap, retry backoff) see a later time instead.
    """
    real = identity.now_utc
    monkeypatch.setattr(identity, "now_utc", lambda: real() + timedelta(seconds=seconds))


def job_row(ws, identifier):
    with ws.db.owner() as db:
        return db.get(OcrJob, identifier)


def make_job(ws):
    row = pdf_upload(ws.client, ws.headers).json()
    job = queue(ws.client, ws.headers, row)
    assert job.status_code == 201, job.text
    return row, job.json()


def test_head_and_schema_check(ws):
    assert scalar(ws.db.owner_engine, "SELECT version_num FROM alembic_version") == HEAD
    checked = alembic(ws.db.name, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_grants_are_bounded(ws):
    engine = ws.db.owner_engine
    for privilege, expected in (
        ("SELECT", True),
        ("INSERT", True),
        ("UPDATE", False),  # table-level: only the mutable columns below
        ("DELETE", False),
        ("TRUNCATE", False),
        ("REFERENCES", False),
        ("TRIGGER", False),
    ):
        assert (
            scalar(
                engine,
                "SELECT has_table_privilege('butler_runtime','public.ocr_jobs',:p)",
                p=privilege,
            )
            is expected
        ), privilege
    for column, expected in (
        ("state", True),
        ("revision", True),
        ("attempts", True),
        ("finished_at", True),
        ("id", False),
        ("document_id", False),
        ("owner_id", False),
        ("scope_key", False),
        ("source_revision", False),
        ("created_at", False),
    ):
        assert (
            scalar(
                engine,
                "SELECT has_column_privilege('butler_runtime','public.ocr_jobs',:c,'UPDATE')",
                c=column,
            )
            is expected
        ), column
    # Old jobs and the authorization outbox are not touched by this slice's grants or table.
    columns = scalar(
        engine,
        "SELECT string_agg(column_name,',') FROM information_schema.columns WHERE table_name='ocr_jobs'",
    )
    assert "approval_id" not in columns and "sha256" not in columns


def test_twelve_page_result_is_stored_by_the_runtime_role_and_thirteen_is_refused(ws, on):
    row, _ = make_job(ws)
    result = ocr_jobs.run_once(ws.db.runtime, Parser(parsed(12)))
    assert result["succeeded"] == 1 and result["errors"] == 0, result
    done = view(ws.client, ws.headers, row)["jobs"][0]
    assert (done["state"], done["pages"], done["outcome"]) == ("succeeded", 12, "ready")
    stored = scalar(
        ws.db.owner_engine,
        "SELECT extraction_json->>'pages' FROM public.document_records WHERE id=:i",
        i=row["id"],
    )
    assert stored == "12"
    # The stored receipt carries the background marker written by the real job, not by the test.
    marker = scalar(
        ws.db.owner_engine,
        "SELECT extraction_json->>'mode' FROM public.document_records WHERE id=:i",
        i=row["id"],
    )
    assert marker == "background"
    # The database validator: only a marked OCR result may pass two pages, and never more than twelve.
    ok = "SELECT public.butler_pdf_extraction_valid(CAST(:info AS jsonb), :content)"
    engine = ws.db.owner_engine
    extraction, content = parsed(13)
    assert scalar(engine, ok, info=json.dumps(background(extraction)), content=content) is False
    assert scalar(engine, ok, info=json.dumps(extraction), content=content) is False
    extraction, content = parsed(12)
    assert scalar(engine, ok, info=json.dumps(background(extraction)), content=content) is True
    # Explicit refusals stay: unmarked 12 pages, a wrong marker, and a marker on another engine.
    assert scalar(engine, ok, info=json.dumps(extraction), content=content) is False
    for wrong in ("sync", "", None, 1):
        assert (
            scalar(engine, ok, info=json.dumps({**extraction, "mode": wrong}), content=content)
            is False
        ), wrong
    text_engine = {**background(extraction), "engine": "poppler-text-v1"}
    assert scalar(engine, ok, info=json.dumps(text_engine), content=content) is False


def test_seal_refuses_unsafe_inserts_updates_and_deletes(ws, on):
    row, job = make_job(ws)
    engine = ws.db.owner_engine
    insert = (
        "INSERT INTO public.ocr_jobs (id, document_id, owner_id, scope_key, source_revision, state, revision,"
        " attempts, retries, created_at, updated_at, next_attempt_at) "
        "SELECT gen_random_uuid(), d.id, d.owner_id, d.scope_key, :rev, :state, :fence, :attempts, 0, now(), now(), now() "
        "FROM public.document_records d WHERE d.id = :doc"
    )
    base = {"doc": row["id"], "rev": row["revision"], "state": "queued", "fence": 1, "attempts": 0}
    # One queued or running job per document.
    with pytest.raises(IntegrityError):
        execute(engine, insert, **base)
    for changed in (
        {"rev": row["revision"] + 1},  # not the current revision
        {"state": "running"},
        {"fence": 2},
        {"attempts": 1},
    ):
        with pytest.raises(DBAPIError):
            execute(engine, insert, **(base | changed))
    update = "UPDATE public.ocr_jobs SET {} WHERE id = :id"
    ident = {"id": job["id"]}
    now = "updated_at = now()"
    for statement in (
        f"state='succeeded', revision=2, {now}, outcome='ready', pages=1, result_revision=2, finished_at=now()",  # skips running
        f"state='running', revision=3, {now}, attempts=1, lease_expires_at=now(), started_at=now(), next_attempt_at=NULL",  # fence +2
        f"state='running', revision=2, {now}, attempts=2, lease_expires_at=now(), started_at=now(), next_attempt_at=NULL",  # attempts +2
        f"revision=2, {now}, source_revision=9",
        f"revision=2, {now}, scope_key='member_a_private'",
    ):
        with pytest.raises(DBAPIError):
            execute(engine, update.format(statement), **ident)
    for statement in ("DELETE FROM public.ocr_jobs WHERE id = :id",):
        with pytest.raises(DBAPIError):
            execute(engine, statement, **ident)
    with pytest.raises(DBAPIError):
        execute(engine, "TRUNCATE public.ocr_jobs")
    # The runtime role cannot delete or truncate either, and cannot touch an identity column.
    for statement in (
        "DELETE FROM public.ocr_jobs",
        "TRUNCATE public.ocr_jobs",
        "UPDATE public.ocr_jobs SET owner_id = owner_id",
        "UPDATE public.ocr_jobs SET source_revision = 1",
    ):
        with pytest.raises(DBAPIError):
            execute(ws.db.runtime_engine, statement)
    assert job_row(ws, job["id"]).state == "queued"


def test_text_document_and_foreign_owner_cannot_be_queued_under_the_seal(ws, on):
    engine = ws.db.owner_engine
    note = ws.client.post(
        "/api/v1/documents",
        headers=ws.headers,
        json={
            "scope": "household_shared",
            "title": "Synthetic note",
            "filename": "note.txt",
            "original_base64": "U3ludGhldGljIG5vdGU=",
        },
    ).json()
    insert = (
        "INSERT INTO public.ocr_jobs (id, document_id, owner_id, scope_key, source_revision, state, revision,"
        " attempts, retries, created_at, updated_at, next_attempt_at) "
        "SELECT gen_random_uuid(), d.id, {owner}, d.scope_key, d.revision, 'queued', 1, 0, 0, now(), now(), now() "
        "FROM public.document_records d WHERE d.id = :doc"
    )
    with pytest.raises(DBAPIError):
        execute(engine, insert.format(owner="d.owner_id"), doc=note["id"])
    row = pdf_upload(ws.client, ws.headers).json()
    other = scalar(engine, "SELECT id FROM public.users WHERE id <> :o LIMIT 1", o=ws.uid)
    if other is not None:
        with pytest.raises(DBAPIError):
            execute(
                engine, insert.format(owner="CAST(:other AS uuid)"), doc=row["id"], other=str(other)
            )


def test_fence_and_serialized_claims_on_real_locks(ws, on, monkeypatch):
    first, _ = make_job(ws)
    second, _ = make_job(ws)
    maker = ws.db.runtime

    def claim():
        with maker.begin() as db:
            return ocr_jobs.claim(db)

    with ThreadPoolExecutor(2) as pool:
        outcomes = sorted(kind for kind, _ in pool.map(lambda _: claim(), range(2)))
    assert outcomes == ["busy", "claimed"], outcomes  # concurrency 1, decided by the database
    with ws.db.owner() as db:
        running = db.scalar(select(OcrJob).where(OcrJob.state == "running"))
        running_id = running.id
    # Hold the claim as it stands, then let the application clock pass the lease: the reaper's own sealed
    # requeue (running -> queued, revision +1) is what makes the held claim stale.
    with ws.db.owner() as db:
        running = db.get(OcrJob, running_id)
        held = ocr_jobs.Claim(running, _document(db, running))
    with maker.begin() as db:
        assert ocr_jobs.reap(db) == 0  # the lease is still valid at the real time
    clock_ahead(monkeypatch, limits.OCR_LEASE_SECONDS + 5)
    with maker.begin() as db:
        assert ocr_jobs.reap(db) == 1
    with ws.db.owner() as db:
        original = bytes(
            db.scalar(
                select(DocumentVersion.original_bytes).where(
                    DocumentVersion.document_id == held.document_id
                )
            )
        )
    extraction, content = parsed(12)
    with maker.begin() as db:
        assert ocr_jobs.apply(db, held, original, extraction, content) == "stale"
    assert first["id"] != second["id"]
    assert job_row(ws, held.job_id).state == "queued"


def _document(db, job):
    from app.models import DocumentRecord

    return db.get(DocumentRecord, job.document_id)


def test_retry_is_fenced_and_sealed(ws, on, monkeypatch):
    row, job = make_job(ws)
    down = Parser(pdf_ingestion.unavailable(ocr=True))
    real = identity.now_utc
    for attempt in range(3):
        # Each retry is due only after its backoff: advance the application clock past it (no row is edited).
        clock_ahead(monkeypatch, attempt * 3600)
        ocr_jobs.run_once(ws.db.runtime, down)
        monkeypatch.setattr(identity, "now_utc", real)
    failed = view(ws.client, ws.headers, row)["jobs"][0]
    assert (failed["state"], failed["reason"], failed["can_retry"]) == (
        "failed",
        "worker_unavailable",
        True,
    )
    assert again(ws.client, ws.headers, row, failed, expected_job_revision=1).status_code == 409
    assert again(ws.client, ws.headers, row, failed).status_code == 200
    assert again(ws.client, ws.headers, row, failed).status_code == 409
    assert job_row(ws, job["id"]).retries == 1


def test_downgrade_refused_while_jobs_or_long_ocr_results_exist(ws, on):
    make_job(ws)
    refused = alembic(ws.db.name, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "Refusing to downgrade" in refused.stdout + refused.stderr
    assert scalar(ws.db.owner_engine, "SELECT version_num FROM alembic_version") == HEAD
    ocr_jobs.run_once(ws.db.runtime, Parser(parsed(12)))
    still = alembic(ws.db.name, "downgrade", PREVIOUS)
    assert (
        still.returncode != 0
        and scalar(ws.db.owner_engine, "SELECT version_num FROM alembic_version") == HEAD
    )


def test_clean_round_trip_restores_the_two_page_validator(fresh_database):
    database = fresh_database()
    engine = database.owner_engine
    ok = "SELECT public.butler_pdf_extraction_valid(CAST(:info AS jsonb), :content)"
    extraction, content = parsed(12)
    args = {"info": json.dumps(background(extraction)), "content": content}
    unmarked = {"info": json.dumps(extraction), "content": content}
    assert scalar(engine, ok, **args) is True
    assert scalar(engine, ok, **unmarked) is False  # the two-page bound holds without the marker
    down = alembic(database.name, "downgrade", PREVIOUS)
    assert down.returncode == 0, down.stdout + down.stderr
    assert scalar(engine, "SELECT to_regclass('public.ocr_jobs') IS NULL") is True
    assert (
        scalar(engine, ok, **args) is False
    )  # the marker is unknown again; 0025's ceiling is back
    up = alembic(database.name, "upgrade", "head")
    assert up.returncode == 0, up.stdout + up.stderr
    assert scalar(engine, ok, **args) is True
    assert alembic(database.name, "check").returncode == 0
