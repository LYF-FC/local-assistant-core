"""Spec 121 routes. Every route is POST with the session cookie, exact Origin and ``X-CSRF-Token``."""

from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app import (
    care_answers,
    care_captures,
    care_changes,
    care_corrections,
    care_import,
    care_model,
    care_questions,
    care_reviewed,
    identity,
)
from app import care_journal as care
from app import care_reminders as reminders
from app import care_types as t
from app.auth_routes import get_db, run
from app.config import settings

router = APIRouter(prefix="/api/v1/care", tags=["childcare journal"])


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


@router.post("/journals")
def journals(request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.journals(db, token, csrf))


@router.post("/timeline")
def timeline(body: t.TimelineRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.timeline(db, token, csrf, body))


@router.post("/foods")
def foods(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.foods(db, token, csrf, body))


@router.post("/foods/decide")
def decide_food(
    body: t.FoodDecisionRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: care.decide_food(db, token, csrf, body))


@router.post("/vaccines")
def vaccines(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.vaccines(db, token, csrf, body))


@router.post("/nights")
def nights(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.nights(db, token, csrf, body))


@router.post("/reminders")
def read_reminders(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: reminders.overview(db, token, csrf, body))


@router.post("/reminders/mark")
def mark_reminder(
    body: t.ReminderMarkRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: reminders.mark(db, token, csrf, body))


@router.post("/plans")
def save_plan(body: t.PlanRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: reminders.save_plan(db, token, csrf, body))


@router.post("/plans/history")
def plan_history(
    body: t.PlanHistoryRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: reminders.plan_history(db, token, csrf, body))


@router.post("/doses")
def doses(body: t.DoseHistoryRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: reminders.doses(db, token, csrf, body))


def allowed_to_ask(db, request, body) -> identity.Result:
    """Before a text leaves for the model: who asks, the journal's timezone and which database this is."""
    token, csrf = request.cookies.get(identity.COOKIE), request.headers.get("x-csrf-token")

    def operation():
        found = care.draft_allowed(db, token, csrf, body)
        if found.status == 200:
            found.payload["stamp"] = care_model.database_stamp(db)
        return found

    return run(db, request, operation, unsafe=True)


@router.post("/draft")
def draft(body: t.DraftRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    if not body.as_entry and not body.note_id and (change := care_changes.recognise(body.text)):
        # Spec 146: "no, it was 150". The rules alone read it, and nothing is changed here.
        return execute(
            db, request, lambda token, csrf: care_corrections.propose(db, token, csrf, body, change)
        )
    if body.reader == "rules" or not settings.childcare_model_enabled:
        return execute(db, request, lambda token, csrf: care.draft(db, token, csrf, body))
    allowed = allowed_to_ask(db, request, body)
    if allowed.status != 200:
        return JSONResponse(allowed.payload, status_code=allowed.status)
    # No transaction is open while the model reads. Access is checked again before anything is shown.
    try:
        zone = ZoneInfo(allowed.payload["timezone"])
        reading = care_model.read(
            body.text,
            allowed.payload["said_at"] or identity.now_utc(),
            zone,
            allowed.payload["stamp"],
        )
    except care_model.wire.Unavailable as error:
        reading = {"reader": care_model.rules_reader(error.reason)}
    return execute(db, request, lambda token, csrf: care.draft(db, token, csrf, body, reading))


@router.post("/ask")
def ask(body: t.AskRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    """Spec 144. The rules answer the common questions at once; only the others go to the local model."""
    if (
        body.reader == "rules"
        or not settings.childcare_model_enabled
        or care_questions.by_rules(body.text)
    ):
        return execute(db, request, lambda token, csrf: care_answers.ask(db, token, csrf, body))
    allowed = allowed_to_ask(db, request, body)
    if allowed.status != 200:
        return JSONResponse(allowed.payload, status_code=allowed.status)
    try:
        zone = ZoneInfo(allowed.payload["timezone"])
        reading = care_model.read_question(
            body.text, identity.now_utc(), zone, allowed.payload["stamp"]
        )
    except care_model.wire.Unavailable as error:
        reading = {"reader": care_model.rules_reader(error.reason)}
    return execute(
        db, request, lambda token, csrf: care_answers.ask(db, token, csrf, body, reading)
    )


@router.post("/handover")
def handover(body: t.HandoverRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care_answers.handover(db, token, csrf, body))


@router.post("/doctor")
def doctor(body: t.DoctorRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care_answers.doctor(db, token, csrf, body))


def capture(db, request, operation):
    """Spec 148 step B. Without its switch these routes are not there."""
    if not settings.childcare_capture_enabled:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return execute(db, request, operation)


@router.post("/notes")
def notes(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    return capture(db, request, lambda token, csrf: care_captures.listing(db, token, csrf, body))


@router.post("/notes/close")
def close_note(body: t.CloseNoteRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return capture(db, request, lambda token, csrf: care_captures.close(db, token, csrf, body))


@router.post("/notes/keys")
def make_key(body: t.NewKeyRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return capture(db, request, lambda token, csrf: care_captures.make_key(db, token, csrf, body))


@router.post("/notes/keys/end")
def end_key(body: t.EndKeyRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return capture(db, request, lambda token, csrf: care_captures.end_key(db, token, csrf, body))


@router.post("/note")
def note(body: t.NoteRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    """The only route that takes a phone's key. It never looks at the session cookie, so a page of another site
    gains nothing by calling it, and a Shortcut sends no Origin. TLS and the host are checked as everywhere."""
    if not settings.childcare_capture_enabled:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    outcome = run(
        db, request, lambda: care_captures.add(db, request.headers.get("authorization"), body)
    )
    return JSONResponse(outcome.payload, status_code=outcome.status)


@router.post("/confirm")
def confirm(body: t.ConfirmRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.confirm(db, token, csrf, body))


@router.post("/receipt")
def receipt(body: t.ReceiptRequest, request: Request, db: Annotated[Session, Depends(get_db)]):
    return execute(db, request, lambda token, csrf: care.find_receipt(db, token, csrf, body))


@router.post("/entries/{entry_id}/read")
def read_entry(
    entry_id: UUID,
    body: t.JournalOnly,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(
        db, request, lambda token, csrf: care.read_entry(db, token, csrf, entry_id, body)
    )


@router.post("/entries/{entry_id}/history")
def history(
    entry_id: UUID,
    body: t.JournalOnly,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: care.history(db, token, csrf, entry_id, body))


@router.post("/entries/{entry_id}/correct")
def correct(
    entry_id: UUID,
    body: t.CorrectRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: care.correct(db, token, csrf, entry_id, body))


@router.post("/entries/{entry_id}/void")
def void(
    entry_id: UUID,
    body: t.VoidRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    return execute(db, request, lambda token, csrf: care.void(db, token, csrf, entry_id, body))


@router.post("/import/preview")
def import_preview(
    body: t.ImportPreviewRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: care_import.preview(db, token, csrf, body))


@router.post("/import/confirm")
def import_confirm(
    body: t.ImportConfirmRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: care_import.confirm(db, token, csrf, body))


@router.post("/import/reviewed/preview")
def reviewed_preview(
    body: t.ReviewedPreviewRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: care_reviewed.preview(db, token, csrf, body))


@router.post("/import/reviewed/confirm")
def reviewed_confirm(
    body: t.ReviewedConfirmRequest, request: Request, db: Annotated[Session, Depends(get_db)]
):
    return execute(db, request, lambda token, csrf: care_reviewed.confirm(db, token, csrf, body))


@router.post("/export")
def export_journal(body: t.JournalOnly, request: Request, db: Annotated[Session, Depends(get_db)]):
    """One deterministic JSON download of the whole journal, for a current parent member only."""
    outcome = run(
        db,
        request,
        lambda: care.export_journal(
            db, request.cookies.get(identity.COOKIE), request.headers.get("x-csrf-token"), body
        ),
        unsafe=True,
    )
    if outcome.status != 200:
        return JSONResponse(outcome.payload, status_code=outcome.status)
    return Response(
        care.export_bytes(outcome.payload),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="butler-care-journal-{body.journal_id}.json"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
