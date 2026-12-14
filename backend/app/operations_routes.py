from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import operations
from app.auth_routes import get_db
from app.document_routes import execute

router = APIRouter(prefix="/api/v1/operations", tags=["operations observations"])


@router.post("/read")
def read(body: operations.Read, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: operations.read(db, token, csrf, body))


@router.post("/audit-summary")
def audit_summary(
    body: operations.AuditSummaryRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: operations.audit_summary(db, token, csrf, body))


@router.post("/work-status")
def work_status(
    body: operations.WorkStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: operations.work_status(db, token, csrf, body))


@router.post("/recovery-status")
def recovery_status(
    body: operations.RecoveryStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: operations.recovery_status(db, token, csrf, body)
    )


@router.post("/worker-status")
def worker_status(
    body: operations.WorkerStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: operations.worker_status(db, token, csrf, body))


@router.post("/capacity-status")
def capacity_status(
    body: operations.CapacityStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: operations.capacity_status(db, token, csrf, body)
    )


@router.post("/certificate-status")
def certificate_status(
    body: operations.CertificateStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: operations.certificate_status(db, token, csrf, body)
    )


@router.post("/model-status")
def model_status(
    body: operations.ModelStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: operations.model_status(db, token, csrf, body))


@router.post("/asset-version-status")
def asset_version_status(
    body: operations.AssetVersionStatusRead,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: operations.asset_version_status(db, token, csrf, body)
    )
