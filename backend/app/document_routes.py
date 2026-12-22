import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app import document_upload, identity, ocr_jobs
from app import documents as tasks
from app.auth_routes import get_db, run
from app.manual_tasks import History, authority

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def execute(db, request, operation):
    outcome = run(
        db,
        request,
        lambda: operation(
            request.cookies.get(identity.COOKIE), request.headers.get("x-csrf-token")
        ),
        unsafe=True,
    )
    return JSONResponse(outcome.payload, status_code=outcome.status)


@router.post("")
def create(body: tasks.Upload, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: tasks.create(db, token, csrf, body))


def refusal(db, request, why, user=None):
    """One audited, fixed refusal. The reply never echoes a header, a name or a byte."""
    outcome = run(db, request, lambda: identity.denied(db, why.status, why.event, user=user), True)
    return JSONResponse(outcome.payload, status_code=outcome.status)


def stored(db, request, meta, digest, data, user):
    if hashlib.sha256(data).hexdigest() != digest:
        return refusal(db, request, document_upload.Refused(422, "documents.upload_digest"), user)
    if not data.startswith(b"%PDF-"):
        return refusal(db, request, document_upload.Refused(422, "documents.upload_not_pdf"), user)
    return execute(db, request, lambda token, csrf: tasks.create(db, token, csrf, meta, data))


@router.post("/upload")
async def upload(request: Request, db: Annotated[Session, Depends(get_db)]):
    """A PDF as the raw body (spec 112). Authority is checked before the body is read and again after."""
    try:
        declared, meta, digest = document_upload.inspect(request)
    except document_upload.Refused as why:
        return await run_in_threadpool(refusal, db, request, why)
    probe = await run_in_threadpool(
        run,
        db,
        request,
        lambda: authority(
            db,
            request.cookies.get(identity.COOKIE),
            request.headers.get("x-csrf-token"),
            meta.scope,
            event_prefix="documents",
        ),
        True,
    )
    if isinstance(probe, identity.Result):
        return JSONResponse(probe.payload, status_code=probe.status)
    user = probe[0]
    try:
        data = await document_upload.read(request, declared)
    except document_upload.Refused as why:
        return await run_in_threadpool(refusal, db, request, why, user)
    return await run_in_threadpool(stored, db, request, meta, digest, data, user)


@router.post("/query")
def query(body: tasks.Query, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: tasks.listing(db, token, csrf, body))


@router.post("/export")
def export(body: tasks.Export, request: Request, db: Annotated[Session, Depends(get_db)]):
    response = execute(
        db, request, lambda token, csrf: tasks.listing(db, token, csrf, body, export=True)
    )
    if response.status_code == 200:
        response.headers["Content-Disposition"] = 'attachment; filename="butler-documents-v1.json"'
    return response


@router.post("/{identifier}/read")
def read(
    identifier: UUID, body: tasks.Scoped, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "read")
    )


@router.post("/{identifier}/history")
def history(
    identifier: UUID, body: History, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "history")
    )


@router.post("/{identifier}/correct")
def correct(
    identifier: UUID, body: tasks.Correct, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "correct")
    )


@router.post("/{identifier}/forget")
def forget(
    identifier: UUID,
    body: tasks.Expected,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "forget")
    )


@router.post("/{identifier}/replace")
def replace(
    identifier: UUID, body: tasks.Replace, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "replace")
    )


@router.post("/{identifier}/original")
def original(
    identifier: UUID,
    body: tasks.Original,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db,
        request,
        lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "original"),
    )


@router.post("/{identifier}/original/download")
def original_download(
    identifier: UUID,
    body: tasks.Original,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """The stored bytes themselves (spec 112), for originals too large for the encoded JSON reply."""
    outcome = run(
        db,
        request,
        lambda: tasks.operate(
            db,
            request.cookies.get(identity.COOKIE),
            request.headers.get("x-csrf-token"),
            identifier,
            body,
            "original_download",
        ),
        unsafe=True,
    )
    if outcome.status != 200:
        return JSONResponse(outcome.payload, status_code=outcome.status)
    item = outcome.payload
    return Response(
        item["bytes"],
        media_type=item["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{item["download_filename"]}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Butler-Sha256": item["sha256"],
            "X-Butler-Revision": str(item["revision"]),
            "X-Butler-Current-Revision": str(item["current_revision"]),
        },
    )


@router.post("/{identifier}/ocr-jobs")
def ocr_job_submit(
    identifier: UUID,
    body: tasks.Expected,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Queue one isolated background OCR (spec 120, provisional number); default off."""
    return execute(
        db, request, lambda token, csrf: ocr_jobs.submit(db, token, csrf, identifier, body)
    )


@router.post("/{identifier}/ocr-jobs/status")
def ocr_job_status(
    identifier: UUID,
    body: tasks.Scoped,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: ocr_jobs.status(db, token, csrf, identifier, body)
    )


@router.post("/{identifier}/ocr-jobs/retry")
def ocr_job_retry(
    identifier: UUID,
    body: ocr_jobs.Retry,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: ocr_jobs.retry(db, token, csrf, identifier, body)
    )


@router.post("/{identifier}/excerpt")
def excerpt(
    identifier: UUID, body: tasks.Excerpt, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "excerpt")
    )


@router.post("/{identifier}/archive/status")
def archive_status(
    identifier: UUID,
    body: tasks.Expected,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db,
        request,
        lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "archive_status"),
    )


@router.post("/{identifier}/archive")
def archive_copy(
    identifier: UUID,
    body: tasks.Expected,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    # Never copy bytes until the cleanup obligation AND its audit have committed.
    prepared = execute(
        db,
        request,
        lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "archive_bind"),
    )
    if prepared.status_code != 200:
        return prepared
    # Re-resolve session, permissions, ownership and revision after the first commit.
    return execute(
        db,
        request,
        lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "archive_write"),
    )


@router.post("/{identifier}/extract")
def extract(
    identifier: UUID,
    body: tasks.Extraction,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: tasks.operate(db, token, csrf, identifier, body, "extract")
    )
