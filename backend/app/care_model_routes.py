"""Spec 143 settings routes: which local model reads the childcare journal. Technical administrators only."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app import care_model, identity
from app import care_model_wire as wire
from app.auth_routes import get_db, run

router = APIRouter(prefix="/api/v1/childcare-model", tags=["childcare model"])


def guarded(db, request, event, *, outcome="success", **metadata):
    """Check the administrator now and write one audit row; the row commits before anything is released."""

    def operation():
        token, csrf = request.cookies.get(identity.COOKIE), request.headers.get("x-csrf-token")
        current = care_model.admin(db, token, csrf)
        if isinstance(current, identity.Result):
            return current
        care_model.record(db, current[0], event, outcome, **metadata)
        return identity.Result(200, {})

    return run(db, request, operation, unsafe=True)


def send(result: identity.Result) -> JSONResponse:
    return JSONResponse(result.payload, status_code=result.status)


@router.post("/read")
def read(body: care_model.Admin, request: Request, db: Annotated[Session, Depends(get_db)]):
    allowed = guarded(db, request, "listed")
    return send(allowed) if allowed.status != 200 else JSONResponse(care_model.settings_view())


@router.post("/select")
def select(body: care_model.Choice, request: Request, db: Annotated[Session, Depends(get_db)]):
    if (body.name is None) != (body.digest is None):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)
    chosen = {} if body.name is None else {"name": body.name, "digest": body.digest}
    allowed = guarded(db, request, "choice_requested", **chosen)
    if allowed.status != 200:
        return send(allowed)
    try:
        care_model.ask("POST", "/select", chosen, 4096, 15)
    except wire.Unavailable as error:
        done = guarded(
            db, request, "choice_failed", outcome="failed", reason=error.reason, **chosen
        )
        if done.status != 200:
            return send(done)
        return JSONResponse(
            {"detail": "The model was not changed", "code": error.reason}, status_code=409
        )
    done = guarded(db, request, "chosen", **chosen)
    return send(done) if done.status != 200 else JSONResponse(care_model.settings_view())


@router.post("/try")
def try_one(body: care_model.Chosen, request: Request, db: Annotated[Session, Depends(get_db)]):
    allowed = guarded(db, request, "tried", name=body.name, digest=body.digest)
    if allowed.status != 200:
        return send(allowed)
    return JSONResponse(care_model.try_model(body.name, body.digest))
