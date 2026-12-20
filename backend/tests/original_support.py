"""Spec 119 helpers: a synthetic copy-restricted PDF uploaded as the PDF worker would report it, and its request.

Synthetic bytes only. The parser exchange is a stub that answers ``encrypted`` with no text, like the real
worker does for a PDF that opens without a password but forbids copying.
"""

import base64
import hashlib
from uuid import uuid4

from pdf_fixtures import pdf
from test_documents import upload

from app import pdf_ingestion


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encrypted_exchange(original):
    return {
        "schema_version": 1,
        "source_sha256": sha(original),
        "engine": "poppler-text-v1",
        "version": "25.03.0",
        "status": "encrypted",
        "pages": 0,
        "page_spans": [],
        "empty_pages": [],
        "text": "",
    }


def restricted_source(client, h, monkeypatch, tag=None, **changes):
    """Upload a synthetic restricted PDF; the stored document has status ``encrypted`` and no text."""
    raw = pdf(("Synthetic restricted " + (tag or uuid4().hex),), encrypted=True)
    monkeypatch.setattr(pdf_ingestion, "exchange", encrypted_exchange)
    response = upload(
        client,
        h,
        filename="synthetic.pdf",
        original_base64=base64.b64encode(raw).decode(),
        ingest_key=str(uuid4()),
        **changes,
    )
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["extraction"]["status"] == "encrypted" and doc["content_text"] == ""
    return doc, raw


def original_path_of(doc):
    return f"invoices/originals/{doc['id']}.pdf"


def original_consent(raw, doc, root_id, **changes):
    return {
        "acknowledge_exact_original": True,
        "source_sha256": sha(raw),
        "source_byte_size": len(raw),
        "relative_path": original_path_of(doc),
        "folder_root_id": root_id,
    } | changes


def original_body(doc, raw, root_id, consent_changes=None, **changes):
    return {
        "scope": doc["scope"],
        "document_id": doc["id"],
        "expected_document_revision": doc["revision"],
        "acknowledge_local_folder": True,
        "acknowledge_unchanged_original": True,
        "consent": original_consent(raw, doc, root_id, **(consent_changes or {})),
        **changes,
    }


def original_request(client, h, doc, raw, root_id, consent_changes=None, **changes):
    return client.post(
        "/api/v1/filing/request-original",
        headers=h,
        json=original_body(doc, raw, root_id, consent_changes, **changes),
    )
