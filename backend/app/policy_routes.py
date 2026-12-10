from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import policy
from app.auth_routes import get_db
from app.task_routes import execute

router = APIRouter(prefix="/api/v1/policy", tags=["connector permissions"])
DB = Annotated[Session, Depends(get_db)]


@router.post("/query")
def query(body: policy.Query, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: policy.listing(db, token, csrf, body))


@router.post("/grant")
def grant(body: policy.Change, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: policy.grant(db, token, csrf, body))


@router.post("/revoke")
def revoke(body: policy.Change, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: policy.revoke(db, token, csrf, body))
