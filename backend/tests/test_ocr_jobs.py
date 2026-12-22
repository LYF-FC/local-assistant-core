"""Spec 120 (provisional number): restart-safe background OCR jobs, isolated 12-page candidate.

In-process tests on SQLite with a fake parser. They prove the application logic (claim, fence, rechecks,
retries, reaping, limits, gate, the unchanged synchronous path). They do NOT prove the PostgreSQL seal, the
grants or a real parse; see integration/test_ocr_jobs_postgres.py and the browser phase.
"""

import hashlib
import importlib.util
import re
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from conftest import SYNTHETIC_PASSWORD
from pydantic import ValidationError
from sqlalchemy import select, update
from test_approvals import signin
from test_documents import call
from test_pdf_ingestion import pdf_upload

from app import documents, identity, ocr_jobs, pdf_ingestion
from app import upload_limits as limits
from app.config import Settings, settings
from app.manage import provision
from app.models import DocumentVersion, OcrJob

ROOT = Path(__file__).resolve().parents[2]


def parsed(pages=12, status="ready"):
    """A fake background parser reply (the validated pair of extraction and text)."""
    base = {
        "engine": "poppler-tesseract-v1",
        "version": "25.03.0",
        "status": status,
        "pages": 0,
        "page_spans": [],
        "empty_pages": [],
    }
    if status == "ready":
        base.update(
            pages=pages,
            page_spans=[{"page": p, "start_line": p, "end_line": p} for p in range(1, pages + 1)],
        )
        return base, "\n".join(f"Synthetic OCR page {p}" for p in range(1, pages + 1))
    return base, ""


class Parser:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, original, *, background=False):
        assert background is True and original.startswith(b"%PDF-")
        self.calls.append(len(original))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "ocr_background_enabled", True)


def queue(client, h, row, **changes):
    body = {"scope": row["scope"], "expected_revision": row["revision"]} | changes
    return client.post(f"/api/v1/documents/{row['id']}/ocr-jobs", headers=h, json=body)


def view(client, h, row):
    response = client.post(
        f"/api/v1/documents/{row['id']}/ocr-jobs/status", headers=h, json={"scope": row["scope"]}
    )
    assert response.status_code == 200, response.text
    return response.json()


def again(client, h, row, job, **changes):
    body = {"scope": row["scope"], "job_id": job["id"], "expected_job_revision": job["revision"]}
    return client.post(
        f"/api/v1/documents/{row['id']}/ocr-jobs/retry", headers=h, json=body | changes
    )


def rows(store):
    with store() as db:
        return list(db.scalars(select(OcrJob).order_by(OcrJob.created_at, OcrJob.id)))


def patch(store, job_id, **values):
    """Change a job outside the application, as time passing would (SQLite has no seal trigger)."""
    with store.begin() as db:
        db.execute(update(OcrJob).where(OcrJob.id == UUID(str(job_id))).values(**values))


def due(store, job_id):
    patch(store, job_id, next_attempt_at=identity.now_utc() - timedelta(seconds=1))


def document(client, h, row):
    return call(client, h, row, "read").json()


def test_default_off_and_closed(auth_client):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, row).status_code == 404
    shown = view(auth_client, h, row)
    assert shown["enabled"] is False and shown["jobs"] == []
    assert settings.ocr_background_enabled is False


@pytest.mark.parametrize("env", ["family_alpha", "staging", "production"])
def test_gate_refuses_every_environment_but_development_and_test(env):
    with pytest.raises(ValidationError):
        Settings(env=env, ocr_background_enabled=True)
    for allowed in ("development", "test"):
        assert Settings(env=allowed, ocr_background_enabled=True).ocr_background_enabled


def test_worker_refuses_to_start_when_off(monkeypatch):
    monkeypatch.setattr("sys.argv", ["ocr_worker", "--once"])
    with pytest.raises(RuntimeError, match="isolated"):
        ocr_jobs.main()


def test_twelve_page_job_end_to_end_keeps_the_synchronous_record_semantics(
    auth_client, auth_store, on
):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    sha = row["sha256"]
    first = queue(auth_client, h, row)
    assert first.status_code == 201, first.text
    job = first.json()
    assert (job["state"], job["revision"], job["attempts"], job["replayed"]) == (
        "queued",
        1,
        0,
        False,
    )
    replay = queue(auth_client, h, row)
    assert (
        replay.status_code == 200 and replay.json()["id"] == job["id"] and replay.json()["replayed"]
    )
    assert len(rows(auth_store)) == 1
    parser = Parser(parsed(12))
    result = ocr_jobs.run_once(auth_store, parser)
    assert result["claimed"] == 1 and result["succeeded"] == 1 and result["errors"] == 0
    assert len(parser.calls) == 1
    done = view(auth_client, h, row)["jobs"][0]
    assert (done["state"], done["outcome"], done["pages"], done["revision"]) == (
        "succeeded",
        "ready",
        12,
        3,
    )
    assert done["attempts"] == 1 and done["result_revision"] == 2 and not done["can_retry"]
    shown = document(auth_client, h, row)
    assert shown["revision"] == 2 and shown["reviewed"] is False and shown["sha256"] == sha
    assert (
        shown["extraction"]["engine"] == "poppler-tesseract-v1"
        and shown["extraction"]["pages"] == 12
    )
    assert shown["content_text"].count("\n") == 11
    history = call(auth_client, h, shown, "history").json()["items"]
    assert [item["operation"] for item in history] == ["uploaded", "extracted"]
    # Review is reset and the result needs a new review, exactly as for the synchronous attempt.
    assert call(auth_client, h, shown, "excerpt", end_line=1).status_code == 409
    again_ = ocr_jobs.run_once(auth_store, parser)
    assert again_["idle"] == 1 and len(parser.calls) == 1


@pytest.mark.parametrize(
    "status",
    ["resource_limit", "no_text", "encrypted", "invalid"],
)
def test_refusals_are_recorded_like_the_synchronous_path_and_never_truncate(
    auth_client, auth_store, on, status
):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, row).status_code == 201
    ocr_jobs.run_once(auth_store, Parser(parsed(status=status)))
    done = view(auth_client, h, row)["jobs"][0]
    assert done["state"] == "succeeded" and done["outcome"] == status
    shown = document(auth_client, h, row)
    assert shown["extraction"]["status"] == status and shown["content_text"] == ""
    assert shown["reviewed"] is False and shown["revision"] == 2


def test_validator_page_caps_per_mode(monkeypatch):
    raw = b"%PDF-synthetic"

    def reply(pages):
        extraction, text = parsed(pages)
        return {
            "schema_version": 1,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            **extraction,
            "text": text,
        }

    assert pdf_ingestion.validated(reply(12), raw, ocr=True, background=True)[0]["pages"] == 12
    assert (
        pdf_ingestion.validated(reply(13), raw, ocr=True, background=True)[0]["status"]
        == "unavailable"
    )
    # The synchronous OCR cap is still two, and the native text cap is still twelve.
    assert pdf_ingestion.validated(reply(2), raw, ocr=True)[0]["pages"] == 2
    assert pdf_ingestion.validated(reply(3), raw, ocr=True)[0]["status"] == "unavailable"
    text_reply = reply(12) | {"engine": "poppler-text-v1"}
    assert pdf_ingestion.validated(text_reply, raw)[0]["pages"] == 12


def test_synchronous_path_still_sends_the_two_page_request(auth_client, monkeypatch):
    seen = []

    def exchange(raw, **kwargs):
        seen.append(kwargs)

    monkeypatch.setattr(pdf_ingestion, "exchange", exchange)
    pdf_ingestion.extract(b"%PDF-synthetic", ocr=True)
    pdf_ingestion.extract(b"%PDF-synthetic")
    pdf_ingestion.extract(b"%PDF-synthetic", background=True)
    assert seen == [{"ocr": True}, {}, {"ocr": True, "background": True}]


def test_a_stale_revision_is_cancelled_without_parsing(auth_client, auth_store, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, row).status_code == 201
    assert call(auth_client, h, row, "correct", reviewed=False, title="Changed").status_code == 200
    parser = Parser(parsed())
    result = ocr_jobs.run_once(auth_store, parser)
    assert result["cancelled"] == 1 and parser.calls == []
    job = view(auth_client, h, row)["jobs"][0]
    assert (job["state"], job["reason"]) == ("cancelled", "source_changed")
    # A fresh job for the new revision is possible once the stale one is finished.
    current = document(auth_client, h, row)
    assert queue(auth_client, h, current).status_code == 201


def test_another_revision_while_a_job_is_active_is_a_conflict(auth_client, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, row).status_code == 201
    changed = call(auth_client, h, row, "correct", reviewed=False, title="Changed").json()
    assert queue(auth_client, h, changed).status_code == 409


def test_stale_expected_revision_and_non_pdf_are_refused(auth_client, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, row, expected_revision=9).status_code == 409
    text = auth_client.post(
        "/api/v1/documents",
        headers=h,
        json={
            "scope": "household_shared",
            "title": "Synthetic note",
            "filename": "note.txt",
            "original_base64": "U3ludGhldGljIG5vdGU=",
        },
    ).json()
    assert queue(auth_client, h, text).status_code == 409


def test_fence_discards_a_late_result_after_reap_and_reclaim(auth_client, auth_store, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    job = queue(auth_client, h, row).json()
    with auth_store.begin() as db:
        outcome, first = ocr_jobs.claim(db)
    assert outcome == "claimed" and first.fence == 2
    with auth_store() as db:
        original = bytes(
            db.scalar(
                select(DocumentVersion.original_bytes).where(
                    DocumentVersion.document_id == first.document_id
                )
            )
        )
    patch(auth_store, first.job_id, lease_expires_at=identity.now_utc() - timedelta(seconds=1))
    with auth_store.begin() as db:
        assert ocr_jobs.reap(db) == 1
    due(auth_store, first.job_id)
    with auth_store.begin() as db:
        outcome, second = ocr_jobs.claim(db)
    assert outcome == "claimed" and second.fence == first.fence + 2
    extraction, text = parsed(12)
    with auth_store.begin() as db:
        assert ocr_jobs.apply(db, first, original, extraction, text) == "stale"
    assert document(auth_client, h, row)["revision"] == 1
    with auth_store.begin() as db:
        assert ocr_jobs.apply(db, second, original, extraction, text) == "succeeded"
    assert document(auth_client, h, row)["revision"] == 2
    final = view(auth_client, h, row)["jobs"][0]
    assert final["id"] == job["id"] and final["attempts"] == 2 and final["state"] == "succeeded"
    # The worker holding the old fence cannot undo or repeat it either.
    with auth_store.begin() as db:
        assert ocr_jobs.apply(db, second, original, extraction, text) == "stale"
    assert document(auth_client, h, row)["revision"] == 2


def test_restart_after_a_crash_resumes_and_fails_after_the_last_attempt(
    auth_client, auth_store, on
):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    queue(auth_client, h, row)
    for attempt in (1, 2, 3):
        with auth_store.begin() as db:
            outcome, held = ocr_jobs.claim(db)  # the worker then "crashes": nothing else is written
        assert outcome == "claimed"
        assert rows(auth_store)[0].attempts == attempt
        patch(auth_store, held.job_id, lease_expires_at=identity.now_utc() - timedelta(seconds=1))
        with auth_store.begin() as db:
            assert ocr_jobs.reap(db) == 1
        if attempt < 3:
            due(auth_store, held.job_id)
    final = view(auth_client, h, row)["jobs"][0]
    assert (final["state"], final["reason"], final["attempts"]) == ("failed", "lease_expired", 3)
    assert document(auth_client, h, row)["revision"] == 1  # nothing was ever recorded
    assert final["can_retry"] is True


def test_a_live_lease_blocks_every_other_claim(auth_client, auth_store, on):
    h = signin(auth_client)
    first = pdf_upload(auth_client, h).json()
    second = pdf_upload(auth_client, h).json()
    queue(auth_client, h, first)
    queue(auth_client, h, second)
    with auth_store.begin() as db:
        assert ocr_jobs.claim(db)[0] == "claimed"
    with auth_store.begin() as db:
        assert ocr_jobs.claim(db) == ("busy", None)
    assert [job.state for job in rows(auth_store)] == ["running", "queued"]


def test_queue_depth_is_bounded(auth_client, on, monkeypatch):
    monkeypatch.setattr(limits, "OCR_QUEUE_DEPTH", 1)
    h = signin(auth_client)
    first = pdf_upload(auth_client, h).json()
    second = pdf_upload(auth_client, h).json()
    assert queue(auth_client, h, first).status_code == 201
    assert queue(auth_client, h, second).status_code == 409


def test_unavailable_parser_retries_then_fails_and_owner_retry_is_fenced(
    auth_client, auth_store, on
):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    job = queue(auth_client, h, row).json()
    down = Parser(pdf_ingestion.unavailable(ocr=True))
    first = ocr_jobs.run_once(auth_store, down)
    assert first["retried"] == 1
    waiting = rows(auth_store)[0]
    assert (
        waiting.state == "queued" and waiting.attempts == 1 and waiting.next_attempt_at is not None
    )
    assert ocr_jobs.run_once(auth_store, down)["idle"] == 1  # backoff: not due yet
    for expected in (2, 3):
        due(auth_store, job["id"])
        ocr_jobs.run_once(auth_store, down)
        assert rows(auth_store)[0].attempts == expected
    failed = view(auth_client, h, row)["jobs"][0]
    assert (failed["state"], failed["reason"], failed["can_retry"]) == (
        "failed",
        "worker_unavailable",
        True,
    )
    assert document(auth_client, h, row)["revision"] == 1  # no attempt was recorded on the document
    # A stale click (old fence) is refused; the right one requeues; a repeat of it is refused.
    assert again(auth_client, h, row, failed, expected_job_revision=1).status_code == 409
    ok = again(auth_client, h, row, failed)
    assert ok.status_code == 200
    assert (ok.json()["state"], ok.json()["attempts"], ok.json()["retries"]) == ("queued", 0, 1)
    assert again(auth_client, h, row, failed).status_code == 409
    assert len(rows(auth_store)) == 1
    ocr_jobs.run_once(auth_store, Parser(parsed(12)))
    assert view(auth_client, h, row)["jobs"][0]["state"] == "succeeded"


def test_owner_retries_are_bounded(auth_client, auth_store, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    job = queue(auth_client, h, row).json()
    down = Parser(pdf_ingestion.unavailable(ocr=True))
    for retry in range(limits.OCR_MAX_RETRIES + 1):
        for _ in range(limits.OCR_MAX_ATTEMPTS):
            due(auth_store, job["id"])
            ocr_jobs.run_once(auth_store, down)
        failed = view(auth_client, h, row)["jobs"][0]
        assert failed["state"] == "failed" and failed["retries"] == retry
        response = again(auth_client, h, row, failed)
        assert response.status_code == (200 if retry < limits.OCR_MAX_RETRIES else 409)
    assert view(auth_client, h, row)["jobs"][0]["can_retry"] is False


def test_rechecks_cancel_for_a_lost_owner_scope_forgotten_source_and_quota(
    auth_client, auth_store, on, monkeypatch
):
    h = signin(auth_client)
    # owner no longer active
    row = pdf_upload(auth_client, h).json()
    queue(auth_client, h, row)
    from app.models import User

    with auth_store.begin() as db:
        db.execute(update(User).values(is_active=False))
    parser = Parser(parsed())
    ocr_jobs.run_once(auth_store, parser)
    assert rows(auth_store)[0].reason == "owner_unavailable" and parser.calls == []
    with auth_store.begin() as db:
        db.execute(update(User).values(is_active=True))
    # forgotten before the claim
    other = pdf_upload(auth_client, h).json()
    queue(auth_client, h, other)
    assert call(auth_client, h, other, "forget").status_code == 200
    ocr_jobs.run_once(auth_store, parser)
    assert {job.reason for job in rows(auth_store)} == {"owner_unavailable", "source_changed"}
    assert queue(auth_client, h, other).status_code == 410
    # quota refused at apply: the parse ran, nothing is recorded, the job says why
    third = pdf_upload(auth_client, h).json()
    queue(auth_client, h, third)
    monkeypatch.setattr(documents, "quota", lambda *a, **k: False)
    ocr_jobs.run_once(auth_store, parser)
    assert [job.reason for job in rows(auth_store)][-1] == "quota"
    assert document(auth_client, h, third)["revision"] == 1


def test_change_during_the_parse_is_discarded_at_apply(auth_client, auth_store, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    queue(auth_client, h, row)

    def parse_then_edit(original, *, background=False):
        # The owner edits the document while the parser is busy.
        assert (
            call(auth_client, h, row, "correct", reviewed=False, title="Edited").status_code == 200
        )
        return parsed(12)

    result = ocr_jobs.run_once(auth_store, parse_then_edit)
    assert result["cancelled"] == 1
    assert rows(auth_store)[0].reason == "source_changed"
    shown = document(auth_client, h, row)
    assert shown["revision"] == 2 and shown["title"] == "Edited"
    assert shown["extraction"]["engine"] != "poppler-tesseract-v1"


def test_another_owner_or_scope_cannot_use_the_jobs(auth_client, auth_store, on):
    h = signin(auth_client)
    row = pdf_upload(auth_client, h).json()
    job = queue(auth_client, h, row).json()
    with auth_store.begin() as db:
        provision(db, "carol", "Synthetic Carol", SYNTHETIC_PASSWORD, {"household_shared"})
    status = f"/api/v1/documents/{row['id']}/ocr-jobs/status"
    # carol shares the scope but does not own the document; bob has no grant on the scope at all.
    for slug in ("carol", "bob"):
        headers = signin(auth_client, slug)
        assert queue(auth_client, headers, row).status_code == 403
        assert (
            auth_client.post(status, headers=headers, json={"scope": row["scope"]}).status_code
            == 403
        )
        assert again(auth_client, headers, row, job).status_code == 403
    headers = signin(auth_client, "alice")
    # Missing CSRF and an unknown document id never reach a job either.
    assert queue(auth_client, {}, row).status_code == 403
    missing = dict(row, id="00000000-0000-4000-8000-000000000001")
    assert queue(auth_client, headers, missing).status_code == 404
    assert [str(item.id) for item in rows(auth_store)] == [job["id"]]


def test_limits_match_the_pdf_worker_and_the_guard():
    spec = importlib.util.spec_from_file_location(
        "pdf_worker_limits", ROOT / "pdf-worker/worker.py"
    )
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    assert worker.OCR_SYNC_PAGES == limits.OCR_SYNC_PAGES == 2
    assert worker.OCR_BACKGROUND_PAGES == limits.OCR_BACKGROUND_PAGES == 12
    assert worker.OCR_BACKGROUND_SECONDS == limits.OCR_BACKGROUND_SECONDS
    assert worker.OCR_SYNC_SECONDS == 18
    assert (
        limits.OCR_LEASE_SECONDS > limits.OCR_BACKGROUND_API_SECONDS > limits.OCR_BACKGROUND_SECONDS
    )
    guard = (ROOT / "pdf-worker/guard.c").read_text()
    assert '"11", "12"' in guard and "render_page" in guard


def test_worker_page_caps_per_request_mode(monkeypatch):
    spec = importlib.util.spec_from_file_location("pdf_worker_modes", ROOT / "pdf-worker/worker.py")
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    renders = []

    def fake(pages):
        def command(mode, original=b"", output_limit=worker.MAX_OUTPUT, *, deadline=None):
            if mode == "info":
                return 0, f"Pages: {pages}\nEncrypted: no\n".encode(), b""
            if mode.startswith("render"):
                renders.append(mode)
                return 0, b"P5\n1 1\n255\nx", b""
            return 0, b"Synthetic\n", b""

        return command

    monkeypatch.setattr(worker, "command", fake(12))
    sync = worker.extract(b"%PDF-synthetic", "25.03.0", ocr=True)
    assert sync["status"] == "resource_limit" and renders == [] and sync["text"] == ""
    background = worker.extract(
        b"%PDF-synthetic",
        "25.03.0",
        ocr=True,
        ocr_pages=worker.OCR_BACKGROUND_PAGES,
        ocr_seconds=worker.OCR_BACKGROUND_SECONDS,
    )
    assert background["status"] == "ready" and background["pages"] == 12
    assert renders == [f"render{page}" for page in range(1, 13)]
    monkeypatch.setattr(worker, "command", fake(13))
    over = worker.extract(
        b"%PDF-synthetic",
        "25.03.0",
        ocr=True,
        ocr_pages=12,
        ocr_seconds=worker.OCR_BACKGROUND_SECONDS,
    )
    assert over["status"] == "resource_limit" and over["text"] == "" and over["page_spans"] == []


def test_migration_text_and_grants():
    path = ROOT / "backend/alembic/versions/0056_background_ocr_jobs.py"
    spec = importlib.util.spec_from_file_location("migration_0056", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "0055_filing_opaque_original"
    old = importlib.util.spec_from_file_location(
        "migration_0025", ROOT / "backend/alembic/versions/0025_pdf_ocr.py"
    )
    earlier = importlib.util.module_from_spec(old)
    old.loader.exec_module(earlier)
    assert migration.EARLIER_VALIDATION == earlier.VALIDATION
    # The two-page bound survives for unmarked OCR receipts; only the background mark lifts it.
    assert (
        "AND pages>2 AND NOT info ? 'mode'" in migration.VALIDATION
        and "pages>12" in migration.VALIDATION
    )
    assert (
        "'mode']<>'{}'" in migration.VALIDATION
        and "info->>'mode'<>'background'" in migration.VALIDATION
    )
    assert "'mode'" not in earlier.VALIDATION
    assert "BEFORE TRUNCATE ON public.ocr_jobs" in migration.SEAL and "'TRUNCATE'" in migration.SEAL
    assert "DELETE" in migration.SEAL and "durable_jobs" not in migration.TABLE
    grants = (ROOT / "backend/app/runtime_role.py").read_text()
    code = "\n".join(line for line in grants.splitlines() if not line.strip().startswith("#"))
    section = code[code.index("ON public.ocr_jobs") - 60 : code.index("worker_heartbeats")]
    assert "GRANT SELECT, INSERT ON public.ocr_jobs" in section
    assert not re.search(r"DELETE|TRUNCATE", section)
    columns = section.split("GRANT UPDATE (")[1].split(")")[0]
    assert "state, revision" in columns
    assert not {
        "id",
        "document_id",
        "owner_id",
        "scope_key",
        "source_revision",
        "created_at",
    } & set(columns.replace(" ", "").split(","))


def test_models_match_the_seal_columns():
    assert {c.name for c in OcrJob.__table__.columns} == {
        "id", "document_id", "owner_id", "scope_key", "source_revision", "state", "revision",
        "attempts", "retries", "reason", "outcome", "result_revision", "pages", "created_at",
        "updated_at", "next_attempt_at", "lease_expires_at", "started_at", "finished_at",
    }  # fmt: skip
    # No content-derived column: a job carries no text, hash, path or file name.
    assert not {c.name for c in OcrJob.__table__.columns} & {"sha256", "text", "path", "filename"}
