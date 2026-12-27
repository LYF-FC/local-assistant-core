"""Ephemeral scoped exact-source answers. Source text grants no execution authority."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, NamedTuple
from uuid import UUID, uuid4

from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import defer

from app import answer_adapter, document_retrieval, documents, identity
from app.manual_tasks import Scoped, authority, stamp
from app.models import DocumentRecord

# Life of a prepared answer. The one model call of an opted-in trial may use at most
# `MAX_ANSWER_DEADLINE` of it; the rest covers validation, session re-checks and the release audit.
PREPARATION_SECONDS = 60


class Question(Scoped):
    question: str = Field(min_length=2, max_length=500)
    language: Literal["en", "fr", "es"] = "en"
    max_bytes: int = Field(strict=True, ge=1024, le=16384, default=16384)

    @field_validator("question")
    @classmethod
    def safe_question(cls, value):
        if not value.strip() or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
            raise ValueError("Invalid question")
        return value.strip()


@dataclass
class Plan:
    actor_id: UUID
    request_id: str
    sources: list
    valid_until: datetime
    configuration: tuple


def encoded(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def evidence(row, source, start, end, user):
    lines = row.content_text.split("\n")
    spans = (
        []
        if row.extraction_json is None
        else [
            dict(
                span, start_line=max(start, span["start_line"]), end_line=min(end, span["end_line"])
            )
            for span in row.extraction_json["page_spans"]
            if span["start_line"] <= end and span["end_line"] >= start
        ]
    )
    return {
        "source": source,
        "document": documents.presented(row, user, text=False),
        "start_line": start,
        "end_line": end,
        "text": "\n".join(lines[start - 1 : end]),
        "page_spans": spans,
    }


def audit(db, user, scope, request_id, event, sources, **extra):
    identity.audit(
        db,
        "answers." + event,
        "success",
        user=user,
        scope=scope,
        entity_type="document_answer",
        entity=request_id,
        metadata={
            "sources": [
                {
                    "id": item["document"]["id"],
                    "revision": item["document"]["revision"],
                    "start_line": item["start_line"],
                    "end_line": item["end_line"],
                }
                for item in sources
            ],
            **extra,
        },
    )


def response(
    body, request_id, sources, expiry, status, *, invoked=False, passages=None, retrieval=None
):
    return {
        "schema_version": 1,
        "request_id": request_id,
        "scope": body.scope,
        "language": body.language,
        "status": status,
        "model_invoked": invoked,
        "execution_allowed": False,
        "generated_at": stamp(identity.now_utc()),
        "valid_until": stamp(expiry),
        "max_bytes": body.max_bytes,
        "sources": sources,
        "passages": passages or [],
        **(
            {}
            if retrieval is None
            else {
                "retrieval": {
                    "candidates": retrieval.candidates,
                    "capped": retrieval.capped,
                    "ambiguous": retrieval.ambiguous,
                    "unmatched": retrieval.unmatched,
                }
            }
        ),
        "notice": "Bounded word-based document selection (accents ignored for matching only); relevance and source truth are not independently verified. OCR recognition remains uncertain. No tool or external action is authorized.",
    }


class Retrieval(NamedTuple):
    """What the ranking reports besides the sources.

    `unmatched` holds word positions, not words: a response never repeats what was asked.
    """

    candidates: int
    capped: bool
    ambiguous: bool
    unmatched: list


def select_sources(db, user, body):
    """Rank authorized reviewed documents, then lock and rebuild the parts that are chosen.

    Returns (sources, Retrieval). sources is False when a match exists but the hard byte budget
    cannot hold even one part, and None when a chosen row changed or left scope between ranking
    and locking. Nothing is stored: the ranking is recomputed for every question.
    """
    rows = db.scalars(
        select(DocumentRecord)
        .options(defer(DocumentRecord.extraction_json))
        .where(
            *documents.visible(user, body.scope),
            DocumentRecord.state == "active",
            DocumentRecord.reviewed.is_(True),
            DocumentRecord.content_text.is_not(None),
        )
        .order_by(DocumentRecord.updated_at.desc(), DocumentRecord.id)
        .limit(document_retrieval.MAX_DOCUMENTS + 1)
    ).all()
    ranking = document_retrieval.rank(
        [
            (
                str(row.id),
                row.content_text,
                " ".join(filter(None, (row.title, row.filename))),
            )
            for row in rows
        ],
        body.question,
    )
    found = Retrieval(
        min(len(rows), document_retrieval.MAX_DOCUMENTS),
        ranking.capped,
        ranking.ambiguous,
        ranking.unmatched,
    )
    by_id = {str(row.id): row for row in rows}

    def built(parts):
        return [
            evidence(by_id[identifier], number, start, end, user)
            for number, (identifier, start, end) in enumerate(parts, 1)
        ]

    def fits(parts, share):
        return len(encoded(built(parts))) <= int(body.max_bytes * share)

    chosen = built(document_retrieval.select(ranking.matches, fits))
    if ranking.matches and not chosen:
        return False, found
    locked = {}
    if chosen:
        locked = {
            str(row.id): row
            for row in db.scalars(
                select(DocumentRecord)
                .where(
                    DocumentRecord.id.in_([UUID(item["document"]["id"]) for item in chosen]),
                    *documents.visible(user, body.scope),
                    DocumentRecord.state == "active",
                    DocumentRecord.reviewed.is_(True),
                )
                .order_by(DocumentRecord.id)
                .with_for_update(read=True)
                .execution_options(populate_existing=True)
            )
        }
    sources = []
    for item in chosen:
        row = locked.get(item["document"]["id"])
        if row is None:
            return None, found
        sources.append(evidence(row, item["source"], item["start_line"], item["end_line"], user))
    if sources != chosen:
        return None, found
    return sources, found


def prepare(db, token, csrf, body):
    current = authority(db, token, csrf, body.scope, event_prefix="answers")
    if isinstance(current, identity.Result):
        return current, None
    user, session = current
    now = identity.now_utc()
    if not identity.attempt(db, "document-answers:" + str(user.id), 30, now):
        return identity.denied(db, 429, "answers.rate_limited", user=user), None
    sources, found = select_sources(db, user, body)
    if sources is None:
        return identity.denied(db, 409, "answers.sources_changed", user=user), None
    if sources is False:
        return identity.denied(db, 413, "answers.context_limit", user=user, scope=body.scope), None
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "answers.session_denied", user=user), None
    expiry = min(now + timedelta(seconds=PREPARATION_SECONDS), identity.aware(session.expires_at))
    identifier = str(uuid4())
    configured = answer_adapter.configuration()
    enabled = configured[0]
    status = "no_sources" if not sources else "prepared" if enabled else "source_only"
    audit(
        db,
        user,
        body.scope,
        identifier,
        "prepared" if status == "prepared" else status,
        sources,
        items_bytes=len(encoded(sources)),
        candidates=found.candidates,
        capped=found.capped,
        ambiguous=found.ambiguous,
        adapter="local-passages-v1" if status == "prepared" else None,
        model=configured[2] if status == "prepared" else None,
        digest=configured[3] if status == "prepared" else None,
    )
    plan = Plan(user.id, identifier, sources, expiry, configured) if status == "prepared" else None
    return identity.Result(
        200, response(body, identifier, sources, expiry, status, retrieval=found)
    ), plan


def validate_selection(value, sources):
    if (
        not isinstance(value, dict)
        or set(value) != {"status", "passages"}
        or value["status"] not in {"answer", "insufficient", "conflicting"}
        or not isinstance(value["passages"], list)
        or len(value["passages"]) > 5
    ):
        raise ValueError("Invalid selection")
    if value["status"] != "answer":
        if value["passages"]:
            raise ValueError("Invalid abstention")
        return value["status"], []
    if not value["passages"]:
        raise ValueError("Missing citations")
    passages = []
    ranges = []
    for selected in value["passages"]:
        if (
            not isinstance(selected, dict)
            or set(selected) != {"source", "start_line", "end_line"}
            or any(type(v) is not int for v in selected.values())
        ):
            raise ValueError("Invalid citation")
        source, start, end = (selected[key] for key in ("source", "start_line", "end_line"))
        if not 1 <= source <= len(sources):
            raise ValueError("Unknown citation")
        original = sources[source - 1]
        if not original["start_line"] <= start <= end <= original["end_line"] or any(
            slot == source and a <= end and b >= start for slot, a, b in ranges
        ):
            raise ValueError("Invalid citation range")
        ranges.append((source, start, end))
        item = dict(
            original,
            start_line=start,
            end_line=end,
            text="\n".join(
                original["text"].split("\n")[
                    start - original["start_line"] : end - original["start_line"] + 1
                ]
            ),
            page_spans=[
                dict(
                    span,
                    start_line=max(start, span["start_line"]),
                    end_line=min(end, span["end_line"]),
                )
                for span in original["page_spans"]
                if span["start_line"] <= end and span["end_line"] >= start
            ],
        )
        passages.append(item)
    if len(encoded(passages)) > 8192:
        raise ValueError("Answer limit")
    return "answered", passages


def dispatch(db, token, csrf, body, plan):
    current = authority(db, token, csrf, body.scope, event_prefix="answers")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    if (
        user.id != plan.actor_id
        or plan.configuration != answer_adapter.configuration()
        or identity.now_utc() >= plan.valid_until
    ):
        return identity.denied(db, 409, "answers.preparation_changed", user=user)
    identifiers = [UUID(item["document"]["id"]) for item in plan.sources]
    rows = db.scalars(
        select(DocumentRecord)
        .where(
            DocumentRecord.id.in_(identifiers),
            *documents.visible(user, body.scope),
            DocumentRecord.state == "active",
            DocumentRecord.reviewed.is_(True),
        )
        .order_by(DocumentRecord.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).all()
    records = {str(row.id): row for row in rows}
    sources = []
    for old in plan.sources:
        row = records.get(old["document"]["id"])
        if row is None or row.revision != old["document"]["revision"]:
            return identity.denied(db, 409, "answers.sources_changed", user=user)
        rebuilt = evidence(row, old["source"], old["start_line"], old["end_line"], user)
        if rebuilt != old:
            return identity.denied(db, 409, "answers.sources_changed", user=user)
        sources.append(rebuilt)
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "answers.session_denied", user=user)
    outcome = answer_adapter.select_passages(body.question, body.language, sources)
    status, passages = "unavailable", []
    if outcome["status"] == "selected":
        try:
            status, passages = validate_selection(outcome["selection"], sources)
        except (ValueError, TypeError):
            status = "invalid_answer"
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "answers.session_denied", user=user)
    if identity.now_utc() >= plan.valid_until:
        return identity.denied(db, 409, "answers.preparation_expired", user=user)
    audit(
        db,
        user,
        body.scope,
        plan.request_id,
        status,
        sources,
        model_invoked=outcome["invoked"],
        model=plan.configuration[2],
        digest=plan.configuration[3],
        passages=[
            {key: item[key] for key in ("source", "start_line", "end_line")} for item in passages
        ],
    )
    return identity.Result(
        200,
        response(
            body,
            plan.request_id,
            sources,
            min(plan.valid_until, identity.aware(session.expires_at)),
            status,
            invoked=outcome["invoked"],
            passages=passages,
        ),
    )
