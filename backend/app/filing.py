"""Single-claim filing of approved invoice plans into a synthetic destination, with reconciliation.

An owner's explicit request is the separate, exact action authorization that plan approval
never grants: it binds one approved plan revision of one reviewed source revision. No file,
folder, network, mailbox or real destination exists here.
"""

import hashlib
import hmac
import json
import unicodedata
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import null, select, update
from sqlalchemy.exc import IntegrityError

from app import documents, family_profile, identity
from app import invoice_review as review
from app.config import settings
from app.manual_tasks import Scoped, authority, stamp
from app.models import AuditEvent, FilingExecution, FilingExecutionEvent
from app.models import DocumentRecord as Source
from app.models import InvoiceReview as Review
from app.notifications import BACKOFF, IN_FLIGHT_DEADLINE, MAX_ATTEMPTS, RECONCILE_INTERVAL
from app.upload_limits import MAX_PDF_BYTES

DESTINATION = "synthetic"
LOCAL_FOLDER = "local_folder"
DESTINATION_POLICY = "destination-v1"
MAX_PATH = 384
MODE_PILOT = "pilot"
MODE_ALPHA = "family_alpha"
CONSENT_VERSION = "family-alpha-v1"
# Spec 119: the unchanged original of a copy-restricted PDF is a different purpose with its own sealed record.
OPAQUE_VERSION = "family-alpha-opaque-v1"
OPAQUE_PURPOSE = "opaque-original"
OPAQUE_STATUS = "encrypted"
ORIGINAL_ROOT = "invoices/originals"
MAX_ORIGINAL_REQUESTS = 3
__all__ = ["BACKOFF", "IN_FLIGHT_DEADLINE", "MAX_ATTEMPTS", "RECONCILE_INTERVAL"]


class Outcome(StrEnum):
    ACCEPTED = "accepted"
    COLLISION = "collision"
    TRANSIENT = "transient"
    TIMEOUT = "timeout"


class Lookup(StrEnum):
    FILED = "filed"
    ABSENT = "absent"
    UNAVAILABLE = "unavailable"
    # A name held by something that is not this filing (never linked by us), and a file whose ownership
    # cannot be proven, respectively.
    COLLISION = "collision"
    UNPROVEN = "unproven"


class SyntheticDestination:
    """Deterministic in-memory destination: never overwrites, idempotent on the filing key.

    This is the contract a real local/Synology adapter spike must prove: a write is keyed,
    an existing path owned by another key is refused (not replaced) and a later lookup by key
    reveals whether a timed-out write was applied.
    """

    kind = DESTINATION

    def __init__(self, script=None, *, lookup_available=True):
        self.files = {}
        self.script = {canonical_path(p): list(steps) for p, steps in (script or {}).items()}
        self.writes = 0
        self.lookup_available = lookup_available

    def put(self, key, path, sha256, size):
        path = canonical_path(path)
        owner = self.files.get(path)
        if owner is not None:
            return Outcome.ACCEPTED if owner[0] == key else Outcome.COLLISION
        steps = self.script.get(path)
        step = steps.pop(0) if steps else "accepted"
        self.writes += 1
        if step == "timeout_applied":
            self.files[path] = (key, sha256, size)
            return Outcome.TIMEOUT
        if step == "timeout_lost":
            return Outcome.TIMEOUT
        if step == "transient":
            return Outcome.TRANSIENT
        self.files[path] = (key, sha256, size)
        return Outcome.ACCEPTED

    def lookup(self, key):
        if not self.lookup_available:
            return Lookup.UNAVAILABLE
        found = any(owner[0] == key for owner in self.files.values())
        return Lookup.FILED if found else Lookup.ABSENT


def canonical_path(path):
    """Destination policy ``destination-v1``: the one identity two paths must share to collide.

    Unicode is normalised to NFC, separators are '/', duplicate and trailing separators are
    dropped and comparison is case-insensitive (the destination is treated as case-folding, the
    safe assumption for a shared or removable volume). Absolute paths, drive or stream colons,
    backslashes, control characters and '.'/'..' segments are refused rather than rewritten.
    """
    if not isinstance(path, str):
        # One refusal type for every unusable path, so callers handle a single exception.
        raise ValueError("Invalid destination path")  # noqa: TRY004
    text = unicodedata.normalize("NFC", path)
    if (
        not text
        or len(text) > MAX_PATH
        or text.startswith("/")
        or "\\" in text
        or ":" in text
        or any(ord(char) < 32 or ord(char) == 127 for char in text)
    ):
        raise ValueError("Invalid destination path")
    parts = [part for part in text.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError("Invalid destination path")
    return "/".join(parts).lower()


def destination_key(scope, path):
    """Scope-qualified identity of a canonical destination; the readable path is never stored.

    This is a uniqueness and reconciliation handle, not a security boundary: authority comes from
    the owner, scope and exact approved plan revision, all re-checked under lock at claim time.
    """
    return hashlib.sha256(f"{scope}:{canonical_path(path)}".encode()).hexdigest()


def folder_allowed_hashes():
    """SHA-256 values of the published synthetic fixture PDFs the local-folder pilot may write."""
    return {
        item.strip().lower()
        for item in (settings.filing_folder_allowed_sha256 or "").split(",")
        if item.strip()
    }


def folder_mode():
    """The configured folder mode: ``pilot`` (default), ``family_alpha``, or None for anything else.

    None is ambiguous configuration and every caller treats it as closed (spec 114).
    """
    value = (settings.filing_folder_mode or "").strip()
    if value in {"", MODE_PILOT}:
        return MODE_PILOT
    if value == MODE_ALPHA:
        return MODE_ALPHA
    return None


def folder_advertised():
    """Whether the listing may advertise the pilot folder: static configuration only.

    It grants nothing. Request, claim and worker checks (source, name, activation, root) still decide.
    """
    if not family_profile.folder_environment_ok():
        return False
    mode = folder_mode()
    if mode is None:
        return False
    root = settings.filing_folder_root_id or ""
    try:
        root_id = UUID(root)
    except ValueError:
        return False
    listed = bool(folder_allowed_hashes()) or mode == MODE_ALPHA
    return root_id.int != 0 and str(root_id) == root and listed


def consent_digest(
    *, owner_id, scope, document_id, source_revision, plan_revision, sha256, size, key, root_id
):
    """One digest over everything a family-alpha consent names (spec 114).

    The request stores it; the claim and the publication recompute it from the locked row and source.
    """
    record = [
        CONSENT_VERSION,
        str(owner_id),
        scope,
        str(document_id),
        source_revision,
        plan_revision,
        sha256,
        size,
        key,
        root_id,
    ]
    return hashlib.sha256(json.dumps(record, separators=(",", ":")).encode()).hexdigest()


def row_consent_digest(row, source):
    return consent_digest(
        owner_id=row.owner_id,
        scope=row.scope_key,
        document_id=row.document_id,
        source_revision=row.source_revision,
        plan_revision=row.plan_revision,
        sha256=source.sha256,
        size=source.byte_size,
        key=row.destination_key,
        root_id=row.folder_root_id,
    )


def original_path(document_id):
    """The one destination of an unchanged original: derived from the document id, never typed or named."""
    return f"{ORIGINAL_ROOT}/{UUID(str(document_id))}.pdf"


def opaque_source_ok(source):
    """Whether this source revision is a copy-restricted PDF whose unchanged original may be filed (spec 119).

    Only the extraction status ``encrypted`` qualifies, only for an active, unreviewed document with a recorded
    digest and a size inside the bound. No text, page or metadata of the document is consulted.
    """
    extraction = None if source is None else source.extraction_json
    return (
        source is not None
        and source.state == "active"
        and source.reviewed is False
        and isinstance(extraction, dict)
        and extraction.get("status") == OPAQUE_STATUS
        and isinstance(source.sha256, str)
        and len(source.sha256) == 64
        and isinstance(source.byte_size, int)
        and 1 <= source.byte_size <= MAX_PDF_BYTES
    )


def opaque_digest(
    *, owner_id, scope, document_id, source_revision, request_revision, sha256, size, key, root_id
):
    """The sealed record of one original-filing consent: another version and purpose than the invoice record.

    An invoice digest and an opaque digest can never be equal, so a row made for one purpose is not
    authorized as the other at the request, the claim or the publication.
    """
    record = [
        OPAQUE_VERSION,
        OPAQUE_PURPOSE,
        str(owner_id),
        scope,
        str(document_id),
        source_revision,
        request_revision,
        sha256,
        size,
        key,
        root_id,
    ]
    return hashlib.sha256(json.dumps(record, separators=(",", ":")).encode()).hexdigest()


def row_opaque_digest(row, source):
    return opaque_digest(
        owner_id=row.owner_id,
        scope=row.scope_key,
        document_id=row.document_id,
        source_revision=row.source_revision,
        request_revision=row.plan_revision,
        sha256=source.sha256,
        size=source.byte_size,
        key=row.destination_key,
        root_id=row.folder_root_id,
    )


def is_opaque(row, source):
    """Whether this folder row is judged as an original-filing request: a consent value on an opaque source."""
    return row.folder_consent is not None and opaque_source_ok(source)


def consent_authorizes(row, source):
    """Whether this folder request's own provenance allows its exact bytes to be written now.

    A request without a consent digest was made under the pilot guard and needs its hash on the list, in
    either valid mode: a mode change never widens it. A request with one needs the family-alpha mode and a
    digest that still equals the consented record. Anything else, including an unknown mode, is refused.
    """
    mode = folder_mode()
    if (
        mode is None
        or not family_profile.folder_environment_ok()
        or not source.sha256
        or not source.byte_size
    ):
        return False
    if row.folder_consent is None:
        # The family installation has no fixture list: only a consented request can ever be written there.
        return not family_profile.is_family() and source.sha256 in folder_allowed_hashes()
    if mode != MODE_ALPHA:
        return False
    # The purpose follows the source: a copy-restricted source is judged by the original-filing record only,
    # any other source by the invoice record only, so neither digest authorizes the other purpose.
    expected = row_opaque_digest if is_opaque(row, source) else row_consent_digest
    return hmac.compare_digest(row.folder_consent, expected(row, source))


def explicit(value):
    if value is not True and value is not None:
        raise ValueError("Explicit acknowledgement required")
    return value


class AlphaConsent(BaseModel):
    """The separate, one-time consent to file this exact reviewed PDF in the family alpha (spec 114)."""

    model_config = ConfigDict(extra="forbid")
    acknowledge_exact_pdf: Literal[True]
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_byte_size: int = Field(strict=True, ge=1, le=MAX_PDF_BYTES)
    relative_path: str = Field(min_length=1, max_length=MAX_PATH)
    folder_root_id: str = Field(min_length=36, max_length=36)
    _explicit = field_validator("acknowledge_exact_pdf", mode="before")(explicit)


class Request(Scoped):
    document_id: UUID
    expected_document_revision: int = Field(strict=True, ge=1)
    expected_review_revision: int = Field(strict=True, ge=1)
    destination: Literal["synthetic", "local_folder"] = "synthetic"
    acknowledge_synthetic_destination: Literal[True] | None = None
    acknowledge_local_folder: Literal[True] | None = None
    acknowledge_exact_plan: Literal[True]
    alpha_consent: AlphaConsent | None = None
    _explicit = field_validator(
        "acknowledge_synthetic_destination",
        "acknowledge_local_folder",
        "acknowledge_exact_plan",
        mode="before",
    )(explicit)

    @model_validator(mode="after")
    def acknowledged_destination(self) -> Self:
        """Each destination needs its own acknowledgement; one never stands in for the other."""
        wanted = (
            self.acknowledge_local_folder
            if self.destination == LOCAL_FOLDER
            else self.acknowledge_synthetic_destination
        )
        other = (
            self.acknowledge_synthetic_destination
            if self.destination == LOCAL_FOLDER
            else self.acknowledge_local_folder
        )
        if wanted is not True or other is not None:
            raise ValueError("Acknowledge exactly the chosen destination")
        if self.alpha_consent is not None and self.destination != LOCAL_FOLDER:
            raise ValueError("The family-alpha consent applies to the local folder only")
        return self


class OpaqueConsent(BaseModel):
    """The separate, one-time consent to file this exact copy-restricted original, unchanged (spec 119)."""

    model_config = ConfigDict(extra="forbid")
    acknowledge_exact_original: Literal[True]
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_byte_size: int = Field(strict=True, ge=1, le=MAX_PDF_BYTES)
    relative_path: str = Field(min_length=1, max_length=MAX_PATH)
    folder_root_id: str = Field(min_length=36, max_length=36)
    _explicit = field_validator("acknowledge_exact_original", mode="before")(explicit)


class OriginalRequest(Scoped):
    """No review, plan or metadata field exists: nothing but the exact original is named."""

    document_id: UUID
    expected_document_revision: int = Field(strict=True, ge=1)
    acknowledge_local_folder: Literal[True]
    acknowledge_unchanged_original: Literal[True]
    consent: OpaqueConsent
    _explicit = field_validator(
        "acknowledge_local_folder", "acknowledge_unchanged_original", mode="before"
    )(explicit)


class Cancel(Scoped):
    execution_id: UUID
    expected_revision: int = Field(strict=True, ge=1)


class Query(Scoped):
    state: Literal["all", "pending", "filed", "failed", "unknown", "cancelled"] = "all"
    document_id: UUID | None = None
    after: UUID | None = None


class History(Scoped):
    execution_id: UUID
    after: int = Field(default=0, strict=True, ge=0)


def document(row):
    return {
        "id": str(row.id),
        "document_id": str(row.document_id),
        "owner_id": str(row.owner_id),
        "scope": row.scope_key,
        "destination": row.destination,
        "state": row.state,
        "revision": row.revision,
        "plan_revision": row.plan_revision,
        "source_revision": row.source_revision,
        "attempts": row.attempts,
        "next_attempt_at": stamp(row.next_attempt_at),
        "resolved_at": stamp(row.resolved_at),
        "reason": row.reason,
        "created_at": stamp(row.created_at),
        "updated_at": stamp(row.updated_at),
    }


def view(row):
    """API representation: a scrubbed filing no longer links to its document or plan."""
    record = document(row)
    record["scrubbed"] = row.scrubbed_at is not None
    if record["scrubbed"]:
        record["document_id"] = record["plan_revision"] = record["source_revision"] = None
    return record


def record_event(db, row, operation, actor=None, **notes):
    db.flush()
    db.add(
        FilingExecutionEvent(
            execution_id=row.id,
            owner_id=row.owner_id,
            revision=row.revision,
            operation=operation,
            actor_id=actor.id if actor else None,
            recorded_at=row.updated_at,
            snapshot=null() if operation == "scrubbed" else document(row),
        )
    )
    after = {
        "revision": row.revision,
        "state": row.state,
        "attempts": row.attempts,
        "reason": row.reason,
        **notes,
    }
    if actor is not None:
        identity.audit(
            db,
            "filing." + operation,
            "success",
            user=actor,
            scope=row.scope_key,
            entity_type="filing_execution",
            entity=str(row.id),
            metadata=after,
        )
    else:
        db.add(
            AuditEvent(
                environment=settings.env,
                initiator_type="system",
                initiator_id="filing_worker",
                scope_key=row.scope_key,
                event_type="filing." + operation,
                entity_type="filing_execution",
                entity_id=str(row.id),
                result_status="success",
                before_json=None,
                after_json=after,
                metadata_json={},
                source_context={},
            )
        )
    db.flush()


def change(db, row, operation, now, actor=None, **values):
    for name, value in values.items():
        setattr(row, name, value)
    row.revision += 1
    row.updated_at = now
    record_event(db, row, operation, actor)


def resolve(state, now, reason=None):
    return {
        "state": state,
        "reason": reason,
        "next_attempt_at": None,
        "attempt_started_at": None,
        "resolved_at": now,
    }


def current_plan(source, row):
    """The approved plan for this exact source and review revision, or None."""
    if source is None or row is None or source.state != "active" or row.state != "reviewed":
        return None
    plan = (row.data or {}).get("filing_plan")
    if (
        not plan
        or plan.get("state") != "approved"
        or plan.get("approved_revision") != row.revision
        or plan.get("source_revision") != source.revision
        or plan.get("source_sha256") != source.sha256
        or row.source_revision != source.revision
        or not review.eligible(source)
    ):
        return None
    return plan


def folder_refusal(source, plan, consented=False):
    """Why this approved plan can never be written to the pilot folder, or None (fail closed)."""
    from app import folder_destination as folder  # imported here: it imports this module

    if not family_profile.folder_environment_ok():
        return "filing.folder_environment_closed"
    mode = folder_mode()
    if mode is None:
        return "filing.folder_mode_invalid"
    if consented and mode != MODE_ALPHA:
        return "filing.alpha_not_enabled"
    if not settings.filing_folder_root_id or len(settings.filing_folder_root_id) != 36:
        return "filing.folder_not_configured"
    try:
        folder.parts_of(canonical_path(plan["relative_path"]))
    except (ValueError, folder.FolderError):
        return "filing.folder_name_refused"
    if not source.sha256 or not source.byte_size or source.byte_size > folder.MAX_PDF:
        return "filing.folder_source_refused"
    if not consented and source.sha256 not in folder_allowed_hashes():
        return (
            "filing.alpha_consent_required"
            if mode == MODE_ALPHA
            else "filing.folder_source_refused"
        )
    return None


def consent_matches(consent, source, plan, root_id):
    """Every value the owner consented to equals the current record (the owner and scope are the session's)."""
    try:
        path = canonical_path(consent.relative_path)
        return (
            consent.source_sha256 == source.sha256
            and consent.source_byte_size == source.byte_size
            and path == canonical_path(plan["relative_path"])
            and consent.folder_root_id == root_id
        )
    except ValueError:
        return False


def request(db, token, csrf, body):
    current = authority(db, token, csrf, body.scope, exclusive_user=True, event_prefix="filing")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    source = db.scalar(
        select(Source)
        .where(Source.id == body.document_id, *documents.visible(user, body.scope))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "filing.session_denied", user=user)
    if source is None:
        return identity.denied(db, 404, "filing.not_found", user=user)
    if source.owner_id != user.id:
        return identity.denied(db, 403, "filing.owner_denied", user=user)
    row = db.scalar(
        select(Review)
        .where(Review.document_id == source.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if source.revision != body.expected_document_revision:
        return identity.denied(db, 409, "filing.source_changed", user=user)
    if row is None or row.revision != body.expected_review_revision:
        return identity.denied(db, 409, "filing.review_changed", user=user)
    plan = current_plan(source, row)
    if plan is None:
        return identity.denied(db, 409, "filing.plan_not_approved", user=user)
    existing = db.scalar(
        select(FilingExecution).where(
            FilingExecution.document_id == source.id,
            FilingExecution.plan_revision == row.revision,
        )
    )
    if existing is not None and existing.destination != body.destination:
        return identity.denied(db, 409, "filing.destination_changed", user=user)
    if existing is not None and existing.destination == LOCAL_FOLDER:
        supplied = body.alpha_consent
        if (existing.folder_consent is None) != (supplied is None):
            return identity.denied(db, 409, "filing.consent_changed", user=user)
        if supplied is not None:
            if not consent_matches(supplied, source, plan, existing.folder_root_id):
                return identity.denied(db, 409, "filing.consent_mismatch", user=user)
            if not hmac.compare_digest(
                existing.folder_consent, row_consent_digest(existing, source)
            ):
                return identity.denied(db, 409, "filing.consent_changed", user=user)
    if existing is not None:
        record = view(existing)
        identity.audit(
            db,
            "filing.replayed",
            "success",
            user=user,
            scope=body.scope,
            entity_type="filing_execution",
            entity=str(existing.id),
            metadata={"revision": existing.revision, "state": existing.state},
        )
        return identity.Result(200, {"schema_version": 1, "replayed": True, "filing": record})
    try:
        key = destination_key(body.scope, plan["relative_path"])
    except ValueError:
        return identity.denied(db, 422, "filing.invalid_destination", user=user)
    if body.destination != LOCAL_FOLDER and family_profile.is_family():
        return identity.denied(db, 422, "filing.destination_closed", user=user)
    consent = None
    if body.destination == LOCAL_FOLDER:
        consented = body.alpha_consent is not None
        refusal = folder_refusal(source, plan, consented)
        if refusal:
            return identity.denied(db, 422, refusal, user=user)
        if consented:
            if not consent_matches(
                body.alpha_consent, source, plan, settings.filing_folder_root_id
            ):
                return identity.denied(db, 409, "filing.consent_mismatch", user=user)
            consent = consent_digest(
                owner_id=user.id,
                scope=body.scope,
                document_id=source.id,
                source_revision=source.revision,
                plan_revision=row.revision,
                sha256=source.sha256,
                size=source.byte_size,
                key=key,
                root_id=settings.filing_folder_root_id,
            )
    epoch = None
    if body.destination == LOCAL_FOLDER:
        from app import folder_authority  # imported here: it imports this module's adapter

        # The request is bound to the authority current now; no later activation extends to it.
        folder_authority.shared(db)
        epoch = folder_authority.current_epoch(db)
        if epoch is None:
            return identity.denied(db, 422, "filing.folder_not_activated", user=user)
    taken = db.scalar(
        select(FilingExecution.id).where(
            FilingExecution.scope_key == body.scope,
            FilingExecution.destination_key == key,
            FilingExecution.state.in_(("pending", "unknown", "filed")),
        )
    )
    if taken is not None:
        return identity.denied(db, 409, "filing.destination_taken", user=user)
    now = identity.now_utc()
    execution = FilingExecution(
        document_id=source.id,
        owner_id=user.id,
        scope_key=body.scope,
        plan_revision=row.revision,
        source_revision=source.revision,
        destination_key=key,
        destination=body.destination,
        folder_root_id=settings.filing_folder_root_id if body.destination == LOCAL_FOLDER else None,
        folder_epoch=epoch,
        folder_consent=consent,
        revision=1,
        state="pending",
        attempts=0,
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(execution)
            record_event(
                db,
                execution,
                "requested",
                user,
                **({"consent": CONSENT_VERSION} if consent else {}),
            )
    except IntegrityError:
        # A concurrent request reserved the destination first; the unique index is the arbiter.
        return identity.denied(db, 409, "filing.destination_taken", user=user)
    return identity.Result(201, {"schema_version": 1, "replayed": False, "filing": view(execution)})


def original_consent_matches(consent, source, root_id):
    """Every value the owner consented to equals the current record (owner and scope are the session's)."""
    try:
        return (
            consent.source_sha256 == source.sha256
            and consent.source_byte_size == source.byte_size
            and canonical_path(consent.relative_path) == canonical_path(original_path(source.id))
            and consent.folder_root_id == root_id
        )
    except ValueError:
        return False


def request_original(db, token, csrf, body):
    """File the unchanged original of a copy-restricted PDF: one explicit, owner-made, single-use request.

    Nothing is read from the document: no text, page, metadata or conversion. The request is bound to the
    owner and scope, the exact source revision, its size and SHA-256, the derived destination, the root and
    the activation epoch current now (spec 119).
    """
    current = authority(db, token, csrf, body.scope, exclusive_user=True, event_prefix="filing")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    source = db.scalar(
        select(Source)
        .where(Source.id == body.document_id, *documents.visible(user, body.scope))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "filing.session_denied", user=user)
    if source is None:
        return identity.denied(db, 404, "filing.not_found", user=user)
    if source.owner_id != user.id:
        return identity.denied(db, 403, "filing.owner_denied", user=user)
    review = db.scalar(
        select(Review)
        .where(Review.document_id == source.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if source.revision != body.expected_document_revision:
        return identity.denied(db, 409, "filing.source_changed", user=user)
    path = original_path(source.id)
    refusal = folder_refusal(source, {"relative_path": path}, True)
    if refusal:
        return identity.denied(db, 422, refusal, user=user)
    if not opaque_source_ok(source) or (review is not None and review.state == "reviewed"):
        return identity.denied(db, 409, "filing.original_not_eligible", user=user)
    if not original_consent_matches(body.consent, source, settings.filing_folder_root_id):
        return identity.denied(db, 409, "filing.consent_mismatch", user=user)
    key = destination_key(body.scope, path)
    earlier = list(
        db.scalars(
            select(FilingExecution)
            .where(FilingExecution.document_id == source.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    live = [
        row
        for row in earlier
        if row.source_revision == source.revision and row.state in {"pending", "unknown", "filed"}
    ]
    if any(row.destination_key != key or row.folder_consent is None for row in live):
        return identity.denied(db, 409, "filing.purpose_mismatch", user=user)
    if live:
        existing = live[0]
        if not hmac.compare_digest(existing.folder_consent, row_opaque_digest(existing, source)):
            return identity.denied(db, 409, "filing.consent_changed", user=user)
        identity.audit(
            db,
            "filing.replayed",
            "success",
            user=user,
            scope=body.scope,
            entity_type="filing_execution",
            entity=str(existing.id),
            metadata={"revision": existing.revision, "state": existing.state},
        )
        return identity.Result(
            200, {"schema_version": 1, "replayed": True, "filing": view(existing)}
        )
    from app import folder_authority  # imported here: it imports this module's adapter

    # The request is bound to the authority current now; no later activation extends to it.
    folder_authority.shared(db)
    epoch = folder_authority.current_epoch(db)
    if epoch is None:
        return identity.denied(db, 422, "filing.folder_not_activated", user=user)
    taken = db.scalar(
        select(FilingExecution.id).where(
            FilingExecution.scope_key == body.scope,
            FilingExecution.destination_key == key,
            FilingExecution.state.in_(("pending", "unknown", "filed")),
        )
    )
    if taken is not None:
        return identity.denied(db, 409, "filing.destination_taken", user=user)
    if sum(row.source_revision == source.revision for row in earlier) >= MAX_ORIGINAL_REQUESTS:
        return identity.denied(db, 409, "filing.request_limit", user=user)
    # A request that ended is never revived: a fresh one takes the next request revision and its own digest.
    request_revision = max((row.plan_revision for row in earlier), default=0) + 1
    consent = opaque_digest(
        owner_id=user.id,
        scope=body.scope,
        document_id=source.id,
        source_revision=source.revision,
        request_revision=request_revision,
        sha256=source.sha256,
        size=source.byte_size,
        key=key,
        root_id=settings.filing_folder_root_id,
    )
    now = identity.now_utc()
    execution = FilingExecution(
        document_id=source.id,
        owner_id=user.id,
        scope_key=body.scope,
        plan_revision=request_revision,
        source_revision=source.revision,
        destination_key=key,
        destination=LOCAL_FOLDER,
        folder_root_id=settings.filing_folder_root_id,
        folder_epoch=epoch,
        folder_consent=consent,
        revision=1,
        state="pending",
        attempts=0,
        next_attempt_at=now,
        created_at=now,
        updated_at=now,
    )
    try:
        with db.begin_nested():
            db.add(execution)
            record_event(
                db, execution, "requested", user, consent=OPAQUE_VERSION, purpose=OPAQUE_PURPOSE
            )
    except IntegrityError:
        # A concurrent request reserved the destination first; the unique index is the arbiter.
        return identity.denied(db, 409, "filing.destination_taken", user=user)
    return identity.Result(201, {"schema_version": 1, "replayed": False, "filing": view(execution)})


def cancel(db, token, csrf, body):
    current = authority(db, token, csrf, body.scope, exclusive_user=True, event_prefix="filing")
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    row = db.scalar(
        select(FilingExecution)
        .where(
            FilingExecution.id == body.execution_id,
            FilingExecution.owner_id == user.id,
            FilingExecution.scope_key == body.scope,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "filing.session_denied", user=user)
    if row is None:
        return identity.denied(db, 404, "filing.not_found", user=user)
    if row.revision != body.expected_revision:
        return identity.denied(db, 409, "filing.revision_changed", user=user)
    # Only work that has not started can be withdrawn; an in-flight or unknown attempt may
    # already have an effect and must be reconciled, not abandoned.
    if row.state != "pending" or row.attempt_started_at is not None:
        return identity.denied(db, 409, "filing.not_cancellable", user=user)
    now = identity.now_utc()
    change(db, row, "cancelled", now, user, **resolve("cancelled", now, "cancelled_by_owner"))
    return identity.Result(200, {"schema_version": 1, "filing": view(row)})


def scrub_for_document(db, document_id):
    """Forget every filing of a document: cancel unfinished work, drop identifiers, null history.

    Idempotent: a scrubbed execution is never touched again. Unfinished work is cancelled in the
    same transaction that forgets the source, so a worker can only observe it afterwards as
    terminal. An effect already applied to the synthetic destination before forgetting cannot be
    recalled from here; only the records about it are scrubbed.
    """
    now = identity.now_utc()
    rows = list(
        db.scalars(
            select(FilingExecution)
            .where(FilingExecution.document_id == document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    for row in rows:
        if row.scrubbed_at is not None:
            continue
        if row.state in {"pending", "unknown"}:
            change(
                db,
                row,
                "cancelled",
                now,
                destination_key=None,
                folder_target=None,
                **resolve("cancelled", now, "source_changed"),
            )
        change(
            db,
            row,
            "scrubbed",
            now,
            destination_key=None,
            folder_target=None,
            folder_consent=None,
            scrubbed_at=now,
        )
    if rows:
        db.execute(
            update(FilingExecutionEvent)
            .where(
                FilingExecutionEvent.execution_id.in_([row.id for row in rows]),
                FilingExecutionEvent.snapshot.is_not(None),
            )
            .values(snapshot=null())
        )


def listing(db, token, csrf, body):
    current = authority(db, token, csrf, body.scope, event_prefix="filing")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    query = select(FilingExecution).where(
        FilingExecution.owner_id == user.id, FilingExecution.scope_key == body.scope
    )
    if body.state != "all":
        query = query.where(FilingExecution.state == body.state)
    if body.document_id:
        query = query.where(FilingExecution.document_id == body.document_id)
    if body.after:
        query = query.where(FilingExecution.id > body.after)
    rows = list(db.scalars(query.order_by(FilingExecution.id).limit(26)))
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "filing.session_denied", user=user)
    session.last_seen_at = identity.now_utc()
    identity.audit(
        db,
        "filing.query",
        "success",
        user=user,
        scope=body.scope,
        entity_type="filing_execution",
        metadata={"returned": min(len(rows), 25)},
    )
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "checked_at": stamp(identity.now_utc()),
            "owner_id": str(user.id),
            "scope": body.scope,
            "state": body.state,
            "items": [view(row) for row in rows[:25]],
            "next_cursor": str(rows[24].id) if len(rows) > 25 else None,
            "notice": "Each record names its destination: a synthetic filing stores metadata only; a pilot-folder filing writes a real file.",
            # Present only when configured, so an unconfigured install answers exactly as before.
            **({"local_folder_available": True} if folder_advertised() else {}),
            # Spec 114: only in the configured family-alpha mode, the root the browser must name in the separate consent.
            **(
                {"local_folder_alpha": {"root_id": settings.filing_folder_root_id}}
                if folder_advertised() and folder_mode() == MODE_ALPHA
                else {}
            ),
        },
    )


def history(db, token, csrf, body):
    current = authority(db, token, csrf, body.scope, event_prefix="filing")
    if isinstance(current, identity.Result):
        return current
    user, session = current
    row = db.scalar(
        select(FilingExecution).where(
            FilingExecution.id == body.execution_id,
            FilingExecution.owner_id == user.id,
            FilingExecution.scope_key == body.scope,
        )
    )
    if identity.resolve(db, token, refresh_session=True) is None:
        return identity.denied(db, 401, "filing.session_denied", user=user)
    if row is None:
        return identity.denied(db, 404, "filing.not_found", user=user, scope=body.scope)
    session.last_seen_at = identity.now_utc()
    events = list(
        db.scalars(
            select(FilingExecutionEvent)
            .where(
                FilingExecutionEvent.execution_id == row.id,
                FilingExecutionEvent.revision > body.after,
            )
            .order_by(FilingExecutionEvent.revision)
            .limit(26)
        )
    )
    identity.audit(
        db,
        "filing.history",
        "success",
        user=user,
        scope=body.scope,
        entity_type="filing_execution",
        entity=str(row.id),
    )
    return identity.Result(
        200,
        {
            "schema_version": 1,
            "execution_id": str(row.id),
            "items": [
                {
                    "revision": e.revision,
                    "operation": e.operation,
                    "recorded_at": stamp(e.recorded_at),
                    "snapshot": e.snapshot,
                }
                for e in events[:25]
            ],
            "next_cursor": events[24].revision if len(events) > 25 else None,
        },
    )
