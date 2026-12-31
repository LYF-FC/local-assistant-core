"""Spec 143 settings routes: which local model reads the childcare journal. Technical administrators only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import care_model, identity
from app import care_model_wire as wire
from app.auth_routes import get_db, run

router = APIRouter(prefix="/api/v1/childcare-model", tags=["childcare model"])


def guarded(db, request, event, *, outcome="success", **metadata):
    """Check the administrator now and write one audit row; the row commits before anything is released.

    The payload of a success is for this module only: the stamp of the database in use.
    """

    def operation():
        token, csrf = request.cookies.get(identity.COOKIE), request.headers.get("x-csrf-token")
        current = care_model.admin(db, token, csrf)
        if isinstance(current, identity.Result):
            return current
        care_model.record(db, current[0], event, outcome, **metadata)
        return identity.Result(200, {"stamp": care_model.database_stamp(db)})

    return run(db, request, operation, unsafe=True)


def send(result: identity.Result) -> JSONResponse:
    return JSONResponse(result.payload, status_code=result.status)


@router.post("/read")
def read(body: care_model.Admin, request: Request, db: Annotated[Session, Depends(get_db)]):
    allowed = guarded(db, request, "listed")
    if allowed.status != 200:
        return send(allowed)
    return JSONResponse(care_model.settings_view(allowed.payload["stamp"]))


@router.post("/select")
def select(body: care_model.Choice, request: Request, db: Annotated[Session, Depends(get_db)]):
    if (body.name is None) != (body.digest is None):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)
    chosen = {} if body.name is None else {"name": body.name, "digest": body.digest}
    allowed = guarded(db, request, "choice_requested", **chosen)
    if allowed.status != 200:
        return send(allowed)
    asked = {**chosen, "stamp": allowed.payload["stamp"]} if chosen else {}
    attempt = uuid.uuid4().hex
    event, noted = "chosen", {}
    try:
        care_model.ask("POST", "/select", {"attempt": attempt, **asked}, 4096, 15)
    except wire.Unavailable as error:
        # The answer can be lost before or after the choice was written. Settling ends the change first, so that "not
        # changed" stays true. The other reasons are the relay's own refusal.
        now = (
            care_model.settled(attempt, asked) if error.reason in ("slow", "failed") else "not_made"
        )
        if now in (None, "not_made"):
            event, code, detail = "choice_failed", error.reason, "The model was not changed"
            if now is None:
                event, code, detail = "choice_unknown", "unknown", "The result is not known"
            done = guarded(db, request, event, outcome="failed", reason=error.reason, **chosen)
            if done.status != 200:
                return send(done)
            return JSONResponse({"detail": detail, "code": code}, status_code=409)
        # The same choice in use does not prove that this request made it: the audit keeps the two apart.
        event = "chosen" if now == "made" else "choice_in_force"
        noted = {"confirmed_after": error.reason}
    done = guarded(db, request, event, **chosen, **noted)
    if done.status != 200:
        return send(done)
    return JSONResponse(care_model.settings_view(done.payload["stamp"]))


@router.post("/try")
def try_one(body: care_model.Chosen, request: Request, db: Annotated[Session, Depends(get_db)]):
    allowed = guarded(db, request, "tried", name=body.name, digest=body.digest)
    if allowed.status != 200:
        return send(allowed)
    return JSONResponse(care_model.try_model(body.name, body.digest, allowed.payload["stamp"]))
