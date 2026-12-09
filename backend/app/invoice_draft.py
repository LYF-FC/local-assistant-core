"""Ground local model selections in deterministic invoice evidence. A draft grants no authority."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy import select

from app import answer_adapter, documents, identity
from app import invoice_fields as fields
from app import invoice_review as invoices
from app.invoice_fields import FIELDS
from app.manual_tasks import Scoped, authority, stamp
from app.models import DocumentRecord as Source
from app.models import InvoiceReview as Review
from app.models import User

ADAPTER = "invoice-lines-v1"
LIFETIME = timedelta(seconds=60)
LABELS = {
    "issuer": "issuer",
    "invoice_number": "invoice number",
    "issued_on": "invoice date",
    "due_on": "due date",
    "total": "total",
    "currency": "currency",
}


def candidate_references(candidates):
    """Offer one clear, supported candidate per field; conflicts stay manual."""
    references = []
    suggestions = {}
    for number, name in enumerate(FIELDS, 1):
        choices = candidates[name]
        if len(choices) != 1 or choices[0]["issue"] is not None or choices[0]["value"] is None:
            continue
        choice = choices[0]
        line, quote = choice["evidence"]["line"], choice["evidence"]["quote"]
        # The model selects references. The field, value and displayed quote come from Butler.
        references.append({"source": number, "start_line": line, "end_line": line, "text": quote})
        suggestions[number] = (name, {"value": choice["value"], "line": line, "quote": quote})
    return references, suggestions


def ground_selection(selection, offered):
    """Return suggestions only when every structured reference matches its exact source line."""
    if not isinstance(selection, dict) or set(selection) != {"status", "passages"}:
        return None
    status, passages = selection["status"], selection["passages"]
    if not isinstance(passages, list) or len(passages) > len(offered):
        return None
    if status in ("insufficient", "conflicting"):
        return {} if not passages else None
    if status != "answer" or not passages:
        return None
    result = {}
    for item in passages:
        if (
            not isinstance(item, dict)
            or set(item) != {"source", "start_line", "end_line"}
            or any(type(value) is not int for value in item.values())
            or item["source"] not in offered
        ):
            return None
        name, suggestion = offered[item["source"]]
        if (
            name in result
            or item["start_line"] != suggestion["line"]
            or item["end_line"] != suggestion["line"]
        ):
            return None
        result[name] = suggestion
    return result


class Draft(Scoped):
    expected_document_revision: int = Field(strict=True, ge=1)
    expected_review_revision: int = Field(strict=True, ge=1)


@dataclass
class Plan:
    actor_id: UUID
    document_id: UUID
    request_id: str
    source_sha256: str
    text_sha256: str
    references: list = field(repr=False)
    offered: dict = field(repr=False)
    valid_until: datetime
    configuration: tuple


@dataclass
class Bound:
    user: User
    session: object
    source: Source
    row: Review
    parsed: dict = field(repr=False)


def bind(db, token, csrf, identifier, body):
    """Current owner, permission and exact source/review revision, under shared row locks."""
    current = authority(db, token, csrf, body.scope, event_prefix="invoices")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    source = db.scalar(
        select(Source)
        .where(Source.id == identifier, *documents.visible(user, body.scope))
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    row = (
        None
        if source is None
        else db.scalar(
            select(Review)
            .where(Review.document_id == source.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    )
    # Checked after both row waits, so a session that ended while waiting gets nothing.
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "invoices.session_denied", user=user)

    def refuse(status, event):
        return identity.denied(db, status, "invoices." + event, user=user)

    if source is None:
        return refuse(404, "not_found")
    if source.owner_id != user.id or (row is not None and row.owner_id != user.id):
        return refuse(403, "owner_denied")
    if source.state == "forgotten" or (row is not None and row.state == "forgotten"):
        return refuse(410, "draft_forgotten")
    if source.revision != body.expected_document_revision:
        return refuse(409, "source_changed")
    if row is None or row.revision != body.expected_review_revision:
        return refuse(409, "review_changed")
    if not invoices.eligible(source):
        return refuse(409, "source_review_required")
    if row.state != "draft" or row.source_revision != source.revision:
        return refuse(409, "draft_review_required")
    # The saved candidates must still be exactly what Butler extracts from the current source.
    parsed = fields.prepare(source)
    if any(row.data.get(key) != parsed[key] for key in ("extractor", "source", "candidates")):
        return refuse(409, "candidates_changed")
    return Bound(user, session, source, row, parsed)


def offer(parsed):
    # A truncated scan may have missed a conflicting line, so uniqueness is unknown.
    return ([], {}) if parsed["truncated"] else candidate_references(parsed["candidates"])


def audit(db, bound, event, request_id, configuration, **metadata):
    invoices.audit(
        db,
        bound.user,
        bound.source,
        bound.row,
        event,
        request_id=request_id,
        adapter=ADAPTER,
        model=configuration[2] or None,
        digest=configuration[3] or None,
        **metadata,
    )


def response(body, bound, request_id, expiry, status, *, invoked=False, suggestions=None):
    return {
        "schema_version": 1,
        "request_id": request_id,
        "document_id": str(bound.source.id),
        "scope": body.scope,
        "source_revision": bound.source.revision,
        "source_sha256": bound.source.sha256,
        "review_revision": bound.row.revision,
        "status": status,
        "model_invoked": invoked,
        "execution_allowed": False,
        "valid_until": stamp(expiry),
        "suggestions": suggestions or {},
    }


def prepare(db, token, csrf, identifier, body):
    """First transaction: authorize and commit the intent before any evidence leaves the process."""
    bound = bind(db, token, csrf, identifier, body)
    if isinstance(bound, identity.Result):
        return bound, None
    now = identity.now_utc()
    if not identity.attempt(db, "invoice-drafts:" + str(bound.user.id), 30, now):
        return identity.denied(db, 429, "invoices.draft_rate_limited", user=bound.user), None
    configuration = answer_adapter.invoice_configuration()
    references, offered = offer(bound.parsed)
    status = "disabled" if not configuration[0] else "prepared" if references else "no_candidates"
    request_id = str(uuid4())
    expiry = min(now + LIFETIME, identity.aware(bound.session.expires_at))
    sent = references if status == "prepared" else []
    lines = [{"field": offered[item["source"]][0], "line": item["start_line"]} for item in sent]
    audit(db, bound, "draft_" + status, request_id, configuration, offered=lines)
    plan = (
        Plan(
            bound.user.id,
            bound.source.id,
            request_id,
            bound.source.sha256,
            bound.parsed["source"]["text_sha256"],
            references,
            offered,
            expiry,
            configuration,
        )
        if status == "prepared"
        else None
    )
    return identity.Result(200, response(body, bound, request_id, expiry, status)), plan


def verify(db, token, csrf, body, plan):
    """Re-establish everything the plan was bound to; used before dispatch and before release."""
    bound = bind(db, token, csrf, plan.document_id, body)
    if isinstance(bound, identity.Result):
        return bound
    if (
        bound.user.id != plan.actor_id
        or plan.configuration != answer_adapter.invoice_configuration()
        or (bound.source.sha256, bound.parsed["source"]["text_sha256"])
        != (plan.source_sha256, plan.text_sha256)
        or offer(bound.parsed) != (plan.references, plan.offered)
    ):
        return identity.denied(db, 409, "invoices.draft_preparation_changed", user=bound.user)
    if identity.now_utc() >= plan.valid_until:
        return identity.denied(db, 409, "invoices.draft_preparation_expired", user=bound.user)
    return bound


def withheld(db, plan, refusal, phase, invoked):
    identity.audit(
        db,
        "invoices.draft_withheld",
        "denied",
        user=db.get(User, plan.actor_id),
        entity_type="document",
        entity=str(plan.document_id),
        metadata={
            "request_id": plan.request_id,
            "phase": phase,
            "status_code": refusal.status,
            "model_invoked": invoked,
            "model": plan.configuration[2],
            "digest": plan.configuration[3],
        },
    )
    return refusal


def authorize_dispatch(db, token, csrf, body, plan):
    bound = verify(db, token, csrf, body, plan)
    if isinstance(bound, identity.Result):
        return withheld(db, plan, bound, "dispatch", False)
    return identity.Result(200, {})


def infer(plan):
    """Runs outside any transaction: manual review, forgetting and revocation never wait on it."""
    asked = ", ".join(LABELS[name] for name, _ in plan.offered.values())
    return answer_adapter.select_invoice_lines(
        f"What is the invoice {asked}? Cite only a separate supplied line for each field.",
        plan.references,
    )


def release(db, token, csrf, body, plan, outcome):
    """Last transaction: authority again, grounding, then audit committed before any suggestion."""
    bound = verify(db, token, csrf, body, plan)
    if isinstance(bound, identity.Result):
        return withheld(db, plan, bound, "release", outcome["invoked"])
    status, suggestions = "unavailable", {}
    if outcome["status"] == "selected":
        grounded = ground_selection(outcome["selection"], plan.offered)
        if grounded is None:
            status = "invalid"
        else:
            status, suggestions = "drafted" if grounded else "abstained", grounded
    audit(
        db,
        bound,
        "draft_released",
        plan.request_id,
        plan.configuration,
        outcome=status,
        model_invoked=outcome["invoked"],
        selected=[{"field": name, "line": item["line"]} for name, item in suggestions.items()],
    )
    return identity.Result(
        200,
        response(
            body,
            bound,
            plan.request_id,
            min(plan.valid_until, identity.aware(bound.session.expires_at)),
            status,
            invoked=outcome["invoked"],
            suggestions=suggestions,
        ),
    )
