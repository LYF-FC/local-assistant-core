"""Spec 114 helpers: an unlisted synthetic invoice PDF above 128 KiB, filed through the family-alpha consent.

Synthetic bytes only. The parser exchange is a stub that answers like the real worker.
"""

import base64
import hashlib
import json
from uuid import uuid4

from pdf_fixtures import pdf
from test_documents import call
from test_invoice_filing import approved
from test_invoice_review import TEXT, confirm

from app import pdf_ingestion

KIB = 1024
ALPHA_SIZE = 200 * KIB  # above the 128 KiB of the earlier limit, far below the 8 MiB bound


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sized_pdf(text, size):
    """One page holding ``text``, padded with an unreferenced stream to exactly ``size`` bytes."""
    padding = size - len(pdf((text,)))
    for _ in range(5):
        raw = pdf((text,), padding=padding)
        if len(raw) == size:
            return raw
        padding += size - len(raw)
    raise AssertionError("size not reached")


def parsed_as(text):
    lines = text.count("\n") + 1

    def exchange(original):
        return {
            "schema_version": 1,
            "source_sha256": sha(original),
            "engine": "poppler-text-v1",
            "version": "25.03.0",
            "status": "ready",
            "pages": 1,
            "page_spans": [{"page": 1, "start_line": 1, "end_line": lines}],
            "empty_pages": [],
            "text": text,
        }

    return exchange


def upload_pdf(client, h, raw, **changes):
    meta = {
        "scope": "household_shared",
        "title": "Synthetic alpha invoice",
        "filename": "alpha.pdf",
        "source_reference": "Synthetic manual source",
        "ingest_key": str(uuid4()),
    } | changes
    header = base64.urlsafe_b64encode(json.dumps(meta).encode()).decode().rstrip("=")
    return client.post(
        "/api/v1/documents/upload",
        headers={
            **h,
            "Content-Type": "application/pdf",
            "X-Butler-Upload": header,
            "X-Butler-Sha256": sha(raw),
        },
        content=raw,
    )


def alpha_source(client, h, monkeypatch, size=ALPHA_SIZE):
    """A reviewed, approved synthetic PDF of ``size`` bytes whose hash no list contains."""
    text = TEXT + "\nSynthetic alpha fixture " + uuid4().hex
    raw = sized_pdf(text, size)
    monkeypatch.setattr(pdf_ingestion, "exchange", parsed_as(text))
    uploaded = upload_pdf(client, h, raw)
    assert uploaded.status_code == 201, uploaded.text
    doc = call(client, h, uploaded.json(), "correct").json()
    receipt = approved(client, h, doc, confirm(client, h, doc))
    return doc, receipt, receipt["review"]["data"]["filing_plan"]["relative_path"], raw


def consent(raw, path, root_id, **changes):
    return {
        "acknowledge_exact_pdf": True,
        "source_sha256": sha(raw),
        "source_byte_size": len(raw),
        "relative_path": path,
        "folder_root_id": root_id,
    } | changes
