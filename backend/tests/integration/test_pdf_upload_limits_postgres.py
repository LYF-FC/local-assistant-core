"""Spec 112 on a disposable PostgreSQL: migration 0053, its bounds, and a large original filed to a folder.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database
``ws`` fixture: the large document rows and the sealed filing row created here can never be deleted,
so they must not reach the shared migrated database, whose later downgrade tests would then refuse
(migration 0053 refuses to go down while a row above 128 KiB exists).
"""

import base64
import hashlib
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from folder_support import enable_folder, folder_request, release_writes
from pdf_fixtures import pdf
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from test_documents import call, upload
from test_invoice_filing import approved
from test_invoice_review import TEXT, confirm

from app import filing_worker, folder_destination, pdf_ingestion
from app.models import AuditEvent, DocumentRecord, FilingExecution

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
URL = "/api/v1/documents/upload"
MIB = 1024 * 1024
OLD, NEW = 131072, 8388608


def sha(data):
    return hashlib.sha256(data).hexdigest()


def invoice_pdf(text_page, size):
    """Twelve pages, the first one the synthetic invoice, padded with an unreferenced stream to ``size``."""
    pages = (text_page, *[f"Synthetic appendix page {n}" for n in range(2, 13)])
    padding = size - len(pdf(pages))
    for _ in range(5):
        raw = pdf(pages, padding=padding)
        if len(raw) == size:
            return raw, pages
        padding += size - len(raw)
    raise AssertionError("size not reached")


def parsed_as(pages):
    lines = [page.count("\n") + 1 for page in pages]
    spans, start = [], 1
    for number, count in enumerate(lines, 1):
        spans.append({"page": number, "start_line": start, "end_line": start + count - 1})
        start += count

    def exchange(original):
        return {
            "schema_version": 1,
            "source_sha256": sha(original),
            "engine": "poppler-text-v1",
            "version": "25.03.0",
            "status": "ready",
            "pages": len(pages),
            "page_spans": spans,
            "empty_pages": [],
            "text": "\n".join(pages),
        }

    return exchange


def binary_upload(ws, raw, **changes):
    import base64 as b64
    import json

    meta = {
        "scope": "household_shared",
        "title": "Synthetic large report",
        "filename": "report.pdf",
        "source_reference": "Synthetic manual source",
        "ingest_key": str(uuid4()),
    } | changes
    return ws.client.post(
        URL,
        headers={
            **ws.headers,
            "Content-Type": "application/pdf",
            "X-Butler-Upload": b64.urlsafe_b64encode(json.dumps(meta).encode()).decode(),
            "X-Butler-Sha256": sha(raw),
        },
        content=raw,
    )


def alembic(ws, *args):
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "BUTLER_POSTGRES_DB": ws.db.name},
        capture_output=True,
        text=True,
        check=False,
    )


def version(ws):
    with ws.db.owner_engine.connect() as connection:
        return connection.scalar(text("SELECT version_num FROM alembic_version"))


def definition(ws, table, name):
    with ws.db.owner_engine.connect() as connection:
        return connection.scalar(
            text(
                "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c "
                "JOIN pg_class t ON t.oid=c.conrelid WHERE t.relname=:t AND c.conname=:n"
            ),
            {"t": table, "n": name},
        )


def bounded_update(ws, statement, **values):
    """Run one UPDATE with the seal triggers off so that only the CHECK constraint can answer; roll back."""
    with ws.db.owner_engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(text("ALTER TABLE document_records DISABLE TRIGGER USER"))
            connection.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
            connection.execute(text(statement), values)
        finally:
            transaction.rollback()


def test_large_original_goes_from_upload_to_folder_receipt_and_the_checks_hold(
    ws, monkeypatch, tmp_path
):
    page_one = TEXT + "\nSynthetic large source " + uuid4().hex
    raw, pages = invoice_pdf(page_one, 3 * MIB)
    monkeypatch.setattr(pdf_ingestion, "exchange", parsed_as(pages))
    assert version(ws) == "g121_care_journal_provisional"
    assert OLD < len(raw) <= NEW
    # Upload on the restricted runtime role, through the real constraints and seal triggers.
    response = binary_upload(ws, raw)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["byte_size"] == len(raw) and row["sha256"] == sha(raw)
    assert binary_upload(ws, raw + b"0" * NEW, ingest_key=str(uuid4())).status_code == 413
    exact = ws.client.post(
        f"/api/v1/documents/{row['id']}/original/download",
        headers=ws.headers,
        json={
            "scope": row["scope"],
            "expected_revision": 1,
            "acknowledge_copy_limits": True,
        },
    )
    assert exact.status_code == 200 and exact.content == raw
    # Review, an approved plan, then the separate filing request with its own consent.
    doc = call(ws.client, ws.headers, row, "correct").json()
    receipt = approved(ws.client, ws.headers, doc, confirm(ws.client, ws.headers, doc))
    path = receipt["review"]["data"]["filing_plan"]["relative_path"]
    folder, root_id = enable_folder(monkeypatch, tmp_path, raw)
    release_writes(ws.db.owner, folder, root_id)
    created = folder_request(ws.client, ws.headers, doc, receipt)
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    with ws.db.owner() as db:
        pending = db.execute(
            select(
                FilingExecution.id,
                FilingExecution.owner_id,
                FilingExecution.scope_key,
                FilingExecution.document_id,
                FilingExecution.state,
                FilingExecution.attempt_started_at,
            ).where(FilingExecution.id == identifier)
        ).one()
    destination = folder_destination.FolderDestination(folder, root_id)
    assert filing_worker.process(ws.db.runtime, pending, destination) == "filed"
    assert Path(folder, path).read_bytes() == raw  # identical bytes, never overwritten
    with ws.db.owner() as db:
        filed = db.get(FilingExecution, identifier)
        assert (filed.state, filed.folder_size, filed.folder_sha256) == (
            "filed",
            len(raw),
            sha(raw),
        )
    # The CHECK constraints: the bound itself passes, one byte more is refused, on both tables.
    for table, column, statement, name in (
        (
            "document_records",
            "byte_size",
            "UPDATE document_records SET byte_size=:size WHERE id=CAST(:id AS uuid)",
            "ck_document_content",
        ),
        (
            "filing_executions",
            "folder_size",
            "UPDATE filing_executions SET folder_size=:size WHERE id=CAST(:id AS uuid)",
            "ck_filing_folder",
        ),
    ):
        assert f"{column} <= {NEW}" in definition(ws, table, name).replace("(", "").replace(")", "")
        target = row["id"] if table == "document_records" else str(identifier)
        bounded_update(ws, statement, size=NEW, id=target)
        with pytest.raises(IntegrityError, match=name):
            bounded_update(ws, statement, size=NEW + 1, id=target)
        with pytest.raises(IntegrityError, match=name):
            bounded_update(ws, statement, size=0, id=target)
    # The runtime role gained no right to delete either table.
    with ws.db.owner_engine.connect() as connection:
        for table in ("document_records", "filing_executions", "document_versions"):
            for privilege in ("DELETE", "TRUNCATE"):
                assert not connection.scalar(
                    text("SELECT has_table_privilege('butler_runtime', :t, :p)"),
                    {"t": table, "p": privilege},
                )
    # The downgrade refuses, changing nothing, while the large original and filing exist.
    with ws.db.owner() as db:
        counts = (
            db.scalar(text("SELECT count(*) FROM document_versions")),
            db.scalar(select(func.count()).select_from(AuditEvent)),
        )
    refused = alembic(ws, "downgrade", "0052_needs_choice_undo")
    assert refused.returncode != 0 and "Refusing to downgrade" in refused.stdout + refused.stderr
    assert version(ws) == "g121_care_journal_provisional"
    with ws.db.owner() as db:
        assert db.scalar(
            select(DocumentRecord.byte_size).where(DocumentRecord.id == row["id"])
        ) == len(raw)
        assert counts == (
            db.scalar(text("SELECT count(*) FROM document_versions")),
            db.scalar(select(func.count()).select_from(AuditEvent)),
        )
    # Forgetting the document clears its size and bytes, but the sealed filing row keeps the refusal.
    forgotten = call(
        ws.client, ws.headers, call(ws.client, ws.headers, doc, "read").json(), "forget"
    )
    assert forgotten.status_code == 200
    again = alembic(ws, "downgrade", "0052_needs_choice_undo")
    assert again.returncode != 0 and "Refusing to downgrade" in again.stdout + again.stderr
    assert version(ws) == "g121_care_journal_provisional"


def test_small_rows_survive_the_round_trip_and_the_older_bounds_return(ws):
    small = pdf(("Synthetic invoice 100.00",))
    row = upload(
        ws.client,
        ws.headers,
        filename="small.pdf",
        original_base64=base64.b64encode(small).decode(),
        ingest_key=str(uuid4()),
    ).json()
    assert row["byte_size"] == len(small) < OLD
    migrate = alembic(ws, "downgrade", "0052_needs_choice_undo")
    assert migrate.returncode == 0, migrate.stdout + migrate.stderr
    assert version(ws) == "0052_needs_choice_undo"
    assert str(OLD) in definition(ws, "document_records", "ck_document_content")
    assert str(OLD) in definition(ws, "filing_executions", "ck_filing_folder")
    with pytest.raises(IntegrityError, match="ck_document_content"):
        bounded_update(
            ws,
            "UPDATE document_records SET byte_size=:size WHERE id=CAST(:id AS uuid)",
            size=OLD + 1,
            id=row["id"],
        )
    upgraded = alembic(ws, "upgrade", "head")
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
    checked = alembic(ws, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert version(ws) == "g121_care_journal_provisional"
    with ws.db.owner() as db:
        kept = db.get(DocumentRecord, row["id"])
        assert kept.byte_size == len(small) and kept.sha256 == sha(small)
