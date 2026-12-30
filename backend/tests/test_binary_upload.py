"""Spec 112: bounded binary PDF upload, original download and the limits that must agree.

Synthetic bytes only. The parser exchange is replaced by a stub that answers like the real worker;
the real parser, the proxy and PostgreSQL are covered by the hosted container and disposable-database
suites, not here.
"""

import asyncio
import base64
import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

import pytest
from pdf_fixtures import large_pdf, large_texts, pdf
from sqlalchemy import func, select
from test_approvals import signin
from test_documents import call, upload

from app import document_upload, documents, pdf_ingestion, upload_limits
from app.models import AuditEvent, DocumentRecord, DocumentVersion

URL = "/api/v1/documents/upload"
MIB = 1024 * 1024
ROOT = Path(__file__).resolve().parents[2]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parsed(original, pages=12):
    texts = large_texts(pages)
    spans = [
        {"page": n + 1, "start_line": n * 20 + 1, "end_line": n * 20 + 20} for n in range(pages)
    ]
    return {
        "schema_version": 1,
        "source_sha256": sha(original),
        "engine": "poppler-text-v1",
        "version": "25.03.0",
        "status": "ready",
        "pages": pages,
        "page_spans": spans,
        "empty_pages": [],
        "text": "\n".join(texts),
    }


@pytest.fixture(autouse=True)
def stub_parser(monkeypatch):
    monkeypatch.setattr(pdf_ingestion, "exchange", parsed)


def header(**changes):
    body = {
        "scope": "household_shared",
        "title": "Synthetic report",
        "filename": "report.pdf",
        "source_reference": "Synthetic manual source",
        "ingest_key": str(uuid4()),
    } | changes
    return base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")


def send(client, h, data, *, digest=None, meta=None, headers=None, **changes):
    return client.post(
        URL,
        headers={
            **h,
            "Content-Type": "application/pdf",
            "X-Butler-Upload": meta or header(**changes),
            "X-Butler-Sha256": digest or sha(data),
            **(headers or {}),
        },
        content=data,
    )


def counts(auth_store):
    with auth_store() as db:
        return (
            db.scalar(select(func.count()).select_from(DocumentRecord)),
            db.scalar(select(func.count()).select_from(DocumentVersion)),
        )


def denials(auth_store, event):
    with auth_store() as db:
        return db.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.event_type == event, AuditEvent.result_status == "denied")
        )


def download(client, h, row, **changes):
    body = {
        "scope": row["scope"],
        "expected_revision": row["revision"],
        "acknowledge_copy_limits": True,
    } | changes
    return client.post(f"/api/v1/documents/{row['id']}/original/download", headers=h, json=body)


def test_large_digital_pdf_goes_from_upload_to_review_and_exact_download(auth_client):
    h = signin(auth_client)
    raw = large_pdf(12, 1_572_864)
    assert len(raw) == 12 * upload_limits.LEGACY_BYTES  # twelve times the old limit
    response = send(auth_client, h, raw)
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["byte_size"] == len(raw) and row["sha256"] == sha(raw)
    assert row["text_origin"] == "pdf_text" and row["extraction"]["pages"] == 12
    assert row["extraction"]["status"] == "ready" and row["reviewed"] is False
    assert row["revision"] == 1 and row["line_count"] == 240
    # The encoded JSON route refuses to build an 11 MB reply and says where to go.
    refused = call(auth_client, h, row, "original")
    assert refused.status_code == 413
    exact = download(auth_client, h, row)
    assert exact.status_code == 200 and exact.content == raw
    assert exact.headers["content-type"] == "application/pdf"
    assert exact.headers["x-butler-sha256"] == sha(raw)
    assert exact.headers["cache-control"] == "no-store"
    assert exact.headers["x-content-type-options"] == "nosniff"
    assert exact.headers["content-disposition"] == (f'attachment; filename="{row["id"]}-v1.pdf"')
    # Review, then a cited page excerpt: the same path a small PDF takes.
    row = call(auth_client, h, row, "correct").json()
    assert row["reviewed"] and row["revision"] == 2
    cited = call(auth_client, h, row, "excerpt", start_line=21, end_line=22).json()
    assert cited["page_spans"] == [{"page": 2, "start_line": 21, "end_line": 22}]
    assert "page 2 line 1" in cited["excerpt"]
    # The older revision is still the same exact bytes.
    first = download(auth_client, h, row, version=1)
    assert first.status_code == 200 and first.content == raw
    forgotten = call(auth_client, h, row, "forget")
    assert forgotten.status_code == 200
    assert download(auth_client, h, forgotten.json()).status_code == 410


def test_exact_bound_is_accepted_and_one_byte_more_is_refused_with_nothing_stored(
    auth_client, auth_store
):
    h = signin(auth_client)
    exact = large_pdf(12, upload_limits.MAX_PDF_BYTES)
    assert len(exact) == 8 * MIB
    assert send(auth_client, h, exact).status_code == 201
    before = counts(auth_store)
    over = send(auth_client, h, exact + b"0")
    assert over.status_code == 413
    assert counts(auth_store) == before
    assert denials(auth_store, "documents.upload_too_large") == 1
    assert b"report" not in over.content


def test_replay_is_one_document_and_a_changed_request_conflicts(auth_client, auth_store):
    h = signin(auth_client)
    raw = large_pdf(12, 400_000)
    key = str(uuid4())
    first = send(auth_client, h, raw, ingest_key=key)
    again = send(auth_client, h, raw, ingest_key=key)
    assert first.status_code == 201 and again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    assert counts(auth_store) == (1, 1)
    other = large_pdf(12, 400_001)
    assert send(auth_client, h, other, ingest_key=key).status_code == 409
    assert send(auth_client, h, raw, ingest_key=key, title="Another title").status_code == 409
    # The base64 route keeps its own request hash; the same key through it is a conflict, not a duplicate.
    small = pdf()
    through_json = upload(
        auth_client,
        h,
        filename="report.pdf",
        title="Synthetic report",
        original_base64=base64.b64encode(small).decode(),
        ingest_key=key,
    )
    assert through_json.status_code == 409
    assert counts(auth_store) == (1, 1)


@pytest.mark.parametrize(
    ("kind", "status", "event"),
    [
        ("type", 415, "documents.upload_type"),
        ("chunked", 411, "documents.upload_length_required"),
        ("empty", 422, "documents.upload_empty"),
        ("meta", 422, "documents.upload_header"),
        ("meta_extra", 422, "documents.upload_header"),
        ("meta_path", 422, "documents.upload_header"),
        ("meta_name", 422, "documents.upload_header"),
        ("meta_nokey", 422, "documents.upload_header"),
        ("digest_form", 422, "documents.upload_header"),
        ("digest", 422, "documents.upload_digest"),
        ("not_pdf", 422, "documents.upload_not_pdf"),
        ("truncated", 400, "documents.upload_incomplete"),
    ],
)
def test_invalid_input_is_refused_audited_and_leaves_nothing(
    auth_client, auth_store, kind, status, event
):
    h = signin(auth_client)
    raw = large_pdf(12, 300_000)
    before = counts(auth_store)
    args = {"data": raw}
    match kind:
        case "type":
            args["headers"] = {"Content-Type": "text/plain"}
        case "chunked":
            args["data"] = iter([raw[:1000], raw[1000:]])
        case "empty":
            args["data"] = b""
        case "meta":
            args["meta"] = "not*base64"
        case "meta_extra":
            args["extra"] = "x"
        case "meta_path":
            args["filename"] = "../report.pdf"
        case "meta_name":
            args["filename"] = "report.txt"
        case "meta_nokey":
            args["meta"] = base64.urlsafe_b64encode(
                json.dumps(
                    {"scope": "household_shared", "title": "t", "filename": "a.pdf"}
                ).encode()
            ).decode()
        case "digest_form":
            args["digest"] = "ABC"
        case "digest":
            args["digest"] = "0" * 64
        case "not_pdf":
            args["data"] = b"GIF89a" + raw[6:]
        case "truncated":
            args["headers"] = {"Content-Length": str(len(raw) + 500)}
    data = args.pop("data")
    extra = args.pop("extra", None)
    if extra:
        args["meta"] = base64.urlsafe_b64encode(
            json.dumps(
                {
                    "scope": "household_shared",
                    "title": "t",
                    "filename": "a.pdf",
                    "ingest_key": str(uuid4()),
                    "path": "/etc",
                }
            ).encode()
        ).decode()
    digest = args.pop("digest", None) or (sha(raw) if kind == "chunked" else None)
    response = send(auth_client, h, data, digest=digest, **args)
    assert response.status_code == status, response.text
    assert counts(auth_store) == before
    assert denials(auth_store, event) == 1
    assert "report" not in response.text and "/etc" not in response.text


def test_authority_is_checked_before_the_body_is_read(auth_client, auth_store, monkeypatch):
    async def must_not_read(*_):
        raise AssertionError("The body was read without authority")

    monkeypatch.setattr(document_upload, "read", must_not_read)
    raw = large_pdf(12, 300_000)
    plain = {
        "Content-Type": "application/pdf",
        "X-Butler-Upload": header(),
        "X-Butler-Sha256": sha(raw),
    }
    assert auth_client.post(URL, headers=plain, content=raw).status_code == 401
    h = signin(auth_client)
    assert (
        auth_client.post(URL, headers={**plain, "X-CSRF-Token": "wrong"}, content=raw).status_code
        == 403
    )
    assert (
        auth_client.post(
            URL, headers={**plain, **h, "Origin": "https://elsewhere.invalid"}, content=raw
        ).status_code
        == 403
    )
    assert counts(auth_store) == (0, 0)
    # A scope the member does not hold is refused before reading too.
    assert auth_client.post(
        URL,
        headers={**plain, **h, "X-Butler-Upload": header(scope="member_b_private")},
        content=raw,
    ).status_code in {403, 404}


def test_concurrent_reads_are_bounded(auth_client, auth_store, monkeypatch):
    h = signin(auth_client)
    monkeypatch.setattr(document_upload.Gate, "active", upload_limits.UPLOAD_CONCURRENCY)
    response = send(auth_client, h, large_pdf(12, 300_000))
    assert response.status_code == 429
    assert counts(auth_store) == (0, 0)
    assert denials(auth_store, "documents.upload_busy") == 1


class FakeRequest:
    def __init__(self, chunks, *, stall=0.0, fail=None):
        self.chunks, self.stall, self.fail = chunks, stall, fail

    async def stream(self):
        for chunk in self.chunks:
            if self.stall:
                await asyncio.sleep(self.stall)
            yield chunk
        if self.fail:
            raise self.fail


def test_reader_refuses_disconnect_timeout_overrun_and_shortfall_and_always_releases_its_slot(
    monkeypatch,
):
    from starlette.requests import ClientDisconnect

    async def attempt(request, declared):
        try:
            return await document_upload.read(request, declared)
        except document_upload.Refused as refused:
            return refused.status, refused.event

    def run(request, declared):
        return asyncio.run(attempt(request, declared))

    assert run(FakeRequest([b"abc", b"def"]), 6) == b"abcdef"
    assert run(FakeRequest([b"abc"], fail=ClientDisconnect()), 6) == (
        400,
        "documents.upload_incomplete",
    )
    assert run(FakeRequest([b"abc"]), 6) == (400, "documents.upload_incomplete")
    assert run(FakeRequest([b"abcdefg"]), 6) == (413, "documents.upload_too_large")
    monkeypatch.setattr(upload_limits, "UPLOAD_SECONDS", 0.05)
    assert run(FakeRequest([b"a", b"b"], stall=0.2), 2) == (408, "documents.upload_timeout")
    monkeypatch.setattr(upload_limits, "MAX_PDF_BYTES", 4)
    assert run(FakeRequest([b"abcde"]), 4) == (413, "documents.upload_too_large")
    assert document_upload.Gate.active == 0


def test_quota_counts_actual_bytes_and_retention_of_large_originals(auth_client, monkeypatch):
    h = signin(auth_client)
    raw = large_pdf(12, 1_000_000)
    monkeypatch.setattr(documents, "MAX_RETAINED_BYTES", 2 * len(raw) + 40_000)
    first = send(auth_client, h, raw)
    assert first.status_code == 201
    assert send(auth_client, h, large_pdf(12, 1_000_001)).status_code == 201
    third = send(auth_client, h, large_pdf(12, 1_000_002))
    assert third.status_code == 409
    # Forgetting frees the retained bytes so another upload fits again.
    assert call(auth_client, h, first.json(), "forget").status_code == 200
    assert send(auth_client, h, large_pdf(12, 1_000_003)).status_code == 201


def test_default_quota_holds_three_reviewed_maximum_documents_not_four():
    # A maximum original and its review revision each keep a full copy of the bytes.
    assert documents.MAX_RETAINED_BYTES == 64 * MIB
    per_document = 2 * upload_limits.MAX_PDF_BYTES + 2 * 4 * 32_000
    assert 3 * per_document <= documents.MAX_RETAINED_BYTES < 4 * per_document


def test_unavailable_parser_still_stores_the_exact_original_for_a_later_retry(
    auth_client, monkeypatch
):
    monkeypatch.setattr(pdf_ingestion, "exchange", lambda raw: None)
    h = signin(auth_client)
    raw = large_pdf(12, 700_000)
    row = send(auth_client, h, raw).json()
    assert row["extraction"]["status"] == "unavailable" and row["byte_size"] == len(raw)
    assert download(auth_client, h, row).content == raw


def test_only_the_owner_reads_a_private_original(auth_client, auth_store):
    from sqlalchemy import select as pick

    from app.manage import set_scope
    from app.models import User

    with auth_store() as db, db.begin():
        alice = db.scalar(pick(User).where(User.slug == "alice"))
        bob = db.scalar(pick(User).where(User.slug == "bob"))
        set_scope(db, alice, "member_a_private", True)
        set_scope(db, bob, "member_a_private", True)
    raw = large_pdf(12, 300_000)
    owner = signin(auth_client)
    row = send(auth_client, owner, raw, scope="member_a_private").json()
    assert download(auth_client, owner, row).status_code == 200
    other = signin(auth_client, "bob")
    assert download(auth_client, other, row).status_code in {403, 404}
    assert download(auth_client, other, row, version=1).status_code in {403, 404}


def test_small_json_upload_and_original_keep_their_contract(auth_client):
    h = signin(auth_client)
    small = pdf(("Synthetic invoice 100.00",))
    response = upload(
        auth_client,
        h,
        filename="small.pdf",
        original_base64=base64.b64encode(small).decode(),
        ingest_key=str(uuid4()),
    )
    assert response.status_code == 201
    row = response.json()
    original = call(auth_client, h, row, "original")
    assert original.status_code == 200
    assert base64.b64decode(original.json()["original_base64"]) == small
    # The base64 route still refuses anything above 128 KiB.
    big = large_pdf(12, upload_limits.LEGACY_BYTES + 1)
    refused = upload(
        auth_client,
        h,
        filename="big.pdf",
        original_base64=base64.b64encode(big).decode(),
        ingest_key=str(uuid4()),
    )
    assert refused.status_code == 422


def test_limits_agree_across_api_parser_filing_worker_and_proxy():
    assert pdf_ingestion.MAX_ORIGINAL == upload_limits.MAX_PDF_BYTES == 8 * MIB
    from app import folder_destination

    assert folder_destination.MAX_PDF == upload_limits.MAX_PDF_BYTES
    worker = (ROOT / "pdf-worker/worker.py").read_text()
    assert re.search(r"^MAX_INPUT = 8 \* 1024 \* 1024\b", worker, re.MULTILINE)
    models = (ROOT / "backend/app/models.py").read_text()
    assert models.count("BETWEEN 1 AND 8388608") == 2 and "BETWEEN 1 AND 131072" not in models
    # The encoded route keeps its own bound: 131,072 raw bytes are 174,764 base64 characters.
    assert upload_limits.LEGACY_BYTES == 131072
    assert any(
        getattr(item, "max_length", None) == 174764
        for item in documents.File.model_fields["original_base64"].metadata
    )


def test_proxy_bounds_only_the_dedicated_route():
    text = (ROOT / "infra/core/Caddyfile").read_text()
    blocks = re.findall(r"handle (@\w+|)\s*\{\s*request_body \{\s*max_size (\w+)", text)
    assert blocks == [
        ("@document_binary_upload", "8MiB"),
        ("@care_note_import", "1MiB"),
        ("@document_upload", "192KB"),
        ("", "64KB"),
    ]
    dedicated = re.search(r"@document_binary_upload \{([^}]*)\}", text).group(1)
    assert "method POST" in dedicated and "path /api/v1/documents/upload" in dedicated
    assert "*" not in dedicated
    legacy = re.search(r"@document_upload \{([^}]*)\}", text).group(1)
    assert "/api/v1/documents/upload" not in legacy
    # The dedicated handler is first, so the general 64 KB bound cannot shadow it.
    assert text.index("@document_binary_upload {") < text.index("@document_upload {")
