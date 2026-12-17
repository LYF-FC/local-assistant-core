from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import manual_tasks, needs
from app.auth_routes import get_db
from app.task_routes import execute

router = APIRouter(prefix="/api/v1/needs", tags=["needs candidates"])
DB = Annotated[Session, Depends(get_db)]


@router.post("/confirm")
def confirm(body: needs.Choose, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: needs.choose(db, token, csrf, body, "confirm"))


@router.post("/dismiss")
def dismiss(body: needs.Choose, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: needs.choose(db, token, csrf, body, "dismiss"))


@router.post("/snooze")
def snooze(body: needs.Snooze, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: needs.choose(db, token, csrf, body, "snooze"))


@router.post("/undo")
def undo(body: needs.Choose, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: needs.undo(db, token, csrf, body))


@router.post("/choices")
def choices(body: manual_tasks.Scoped, request: Request, db: DB):
    return execute(db, request, lambda token, csrf: needs.choices(db, token, csrf, body))
