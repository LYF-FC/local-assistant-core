# ruff: noqa: F811 - pytest fixtures shared with the earlier filing modules are imported by name
"""Spec 119: file the unchanged original of a copy-restricted PDF in the family alpha (in-process, SQLite).

The database seal, the migration, the runtime role and the real trigger are PostgreSQL evidence
(integration/test_filing_original_postgres.py): SQLite has no such trigger.
"""

import importlib.util
import re
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from folder_support import (
    enable_folder,
    folder_pass,
    make_destination,
    pdf_source,
    release_writes,
    technical_admin,
)
from original_support import (
    original_body,
    original_consent,
    original_path_of,
    original_request,
    restricted_source,
    sha,
)
from sqlalchemy import select
from test_approvals import signin
from test_documents import call as document_call
from test_filing import rows
from test_filing_folder import clock, denials, evidence_names, published  # noqa: F401

from app import filing, folder_authority, identity, pdf_ingestion
from app.config import settings
from app.models import (
    AuditEvent,
    DocumentRecord,
    DocumentVersion,
    FilingExecution,
    InvoiceReview,
)

ALPHA = "family_alpha"


@pytest.fixture
def ready(auth_client, auth_store, monkeypatch, tmp_path, clock):
    """A restricted synthetic PDF, an activated marked root, family-alpha mode on, and no extraction allowed."""
    h = signin(auth_client)
    doc, raw = restricted_source(auth_client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path)  # no allow-list entry for this PDF
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    release_writes(auth_store, folder, root_id)
    parsed = []

    def forbidden(original):
        parsed.append(original)
        raise AssertionError("the original route must never parse the document")

    monkeypatch.setattr(pdf_ingestion, "exchange", forbidden)

    class Ready:
        pass

    r = Ready()
    r.client, r.h, r.doc, r.raw, r.parsed = auth_client, h, doc, raw, parsed
    r.folder, r.root_id, r.store = folder, root_id, auth_store
    r.path = original_path_of(doc)
    r.destination = make_destination(folder, root_id)
    r.consent = lambda **changes: original_consent(raw, doc, root_id, **changes)
    r.request = lambda consent_changes=None, **changes: original_request(
        auth_client, h, doc, raw, root_id, consent_changes, **changes
    )
    return r


def ordered(store):
    return sorted(rows(store), key=lambda row: row.plan_revision)


def only_row(ready):
    (row,) = rows(ready.store)
    return row


def nothing_written(ready):
    assert published(ready.folder, ready.path) is None and evidence_names(ready.folder) == []


def stored(ready):
    with ready.store() as db:
        doc = db.get(DocumentRecord, UUID(ready.doc["id"]))
        return doc.revision, doc.content_text, doc.extraction_json["status"]


# ----------------------------------------------------------------------------------- the journey
def test_a_restricted_original_is_filed_byte_for_byte_without_reading_it(ready):
    before = stored(ready)
    created = ready.request()
    assert created.status_code == 201, created.json()
    assert created.json()["filing"]["destination"] == "local_folder"
    row = only_row(ready)
    assert row.state == "pending" and re.fullmatch(r"[0-9a-f]{64}", row.folder_consent)
    assert row.plan_revision == 1 and row.source_revision == ready.doc["revision"]
    result = folder_pass(ready.store, ready.destination)
    assert result["filed"] == 1 and result["quarantined"] == 0
    assert (
        published(ready.folder, ready.path) == ready.raw
    )  # identical bytes, restrictions untouched
    row = only_row(ready)
    assert row.state == "filed" and row.attempts == 1 and row.folder_sha256 == sha(ready.raw)
    assert row.folder_size == len(ready.raw) and evidence_names(ready.folder) == [row.folder_proof]
    assert stored(ready) == before and ready.parsed == []  # no text, no new revision, no extraction
    # Replay: the first result, no second row, no second write.
    again = ready.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert again.json()["filing"]["state"] == "filed"
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    assert len(rows(ready.store)) == 1
    with ready.store() as db:
        (event,) = [e for e in db.scalars(select(AuditEvent)) if e.event_type == "filing.requested"]
        assert event.metadata_json["consent"] == filing.OPAQUE_VERSION
        assert event.metadata_json["purpose"] == filing.OPAQUE_PURPOSE
        text = str(event.metadata_json) + str(event.after_json)
        assert sha(ready.raw) not in text and ready.path not in text and ready.doc["id"] not in text


def test_the_intent_is_committed_before_the_disk_is_touched_and_after_the_request_audit(ready):
    ready.request()
    seen = {}

    def hook(point):
        if point == "before_stage":
            row = only_row(ready)
            seen.update(attempts=row.attempts, proof=row.folder_proof, state=row.state)

    destination = make_destination(ready.folder, ready.root_id, hook)
    assert folder_pass(ready.store, destination)["filed"] == 1
    assert seen["attempts"] == 1 and len(seen["proof"]) == 64 and seen["state"] == "pending"
    with ready.store() as db:
        types = [
            e.event_type for e in db.scalars(select(AuditEvent).order_by(AuditEvent.occurred_at))
        ]
    assert types.index("filing.requested") < types.index("filing.attempted")


def test_the_unrestricted_invoice_journey_is_not_touched_by_the_original_route(
    auth_client, auth_store, monkeypatch, tmp_path
):
    from folder_support import folder_request

    h = signin(auth_client)
    doc, receipt, path, raw = pdf_source(auth_client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path, raw)  # the pilot's own listed hash
    release_writes(auth_store, folder, root_id)
    assert folder_request(auth_client, h, doc, receipt).status_code == 201
    assert folder_pass(auth_store, make_destination(folder, root_id))["filed"] == 1
    assert published(folder, path) == raw
    # The original route refuses an unrestricted document: that one has its own, reviewed journey.
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    refused = original_request(auth_client, h, doc, raw, root_id)
    assert refused.status_code == 409 and denials(auth_store)[-1] == "filing.original_not_eligible"
    assert len(rows(auth_store)) == 1


# ------------------------------------------------------------------------------------ refusals
@pytest.mark.parametrize(
    "changes",
    [
        {"source_sha256": "0" * 64},
        {"source_byte_size": 1},
        {"relative_path": "invoices/originals/other.pdf"},
        {"relative_path": "invoices/elsewhere/other.pdf"},
        {"folder_root_id": str(uuid4())},
    ],
)
def test_every_value_the_owner_consented_to_must_equal_the_current_record(ready, changes):
    refused = ready.request(changes)
    assert refused.status_code == 409
    assert denials(ready.store)[-1] == "filing.consent_mismatch"
    assert rows(ready.store) == []
    nothing_written(ready)


@pytest.mark.parametrize(
    "changes",
    [
        {"acknowledge_exact_original": False},
        {"acknowledge_exact_original": None},
        {"acknowledge_exact_original": 1},
        {"acknowledge_exact_pdf": True},
        {"source_sha256": "A" * 64},
        {"source_byte_size": 0},
        {"source_byte_size": "200"},
        {"folder_root_id": "short"},
        {"relative_path": ""},
        {"unexpected": True},
    ],
)
def test_a_malformed_consent_is_refused_before_anything_is_read(ready, changes):
    assert ready.request(changes).status_code == 422
    assert rows(ready.store) == []


@pytest.mark.parametrize(
    "extra",
    [
        {"acknowledge_local_folder": False},
        {"acknowledge_unchanged_original": False},
        {"acknowledge_unchanged_original": None},
        {"expected_review_revision": 1},
        {"destination": "synthetic"},
        {"alpha_consent": {"acknowledge_exact_pdf": True}},
        {"relative_path": "invoices/typed.pdf"},
        {"title": "Typed metadata"},
    ],
)
def test_the_body_has_no_acknowledgement_shortcut_review_or_metadata_field(ready, extra):
    body = original_body(ready.doc, ready.raw, ready.root_id) | extra
    if extra.get("acknowledge_unchanged_original", True) is None:
        body.pop("acknowledge_unchanged_original")
    refused = ready.client.post("/api/v1/filing/request-original", headers=ready.h, json=body)
    assert refused.status_code == 422 and rows(ready.store) == []


def test_without_the_acknowledgements_nothing_is_requested(ready):
    for name in ("acknowledge_local_folder", "acknowledge_unchanged_original", "consent"):
        body = original_body(ready.doc, ready.raw, ready.root_id)
        body.pop(name)
        sent = ready.client.post("/api/v1/filing/request-original", headers=ready.h, json=body)
        assert sent.status_code == 422
    assert rows(ready.store) == []


def test_a_stale_document_revision_is_refused(ready):
    refused = ready.request(expected_document_revision=ready.doc["revision"] + 1)
    assert refused.status_code == 409 and denials(ready.store)[-1] == "filing.source_changed"
    assert rows(ready.store) == []


def test_the_invoice_route_never_takes_a_restricted_original(ready):
    body = {
        "scope": ready.doc["scope"],
        "document_id": ready.doc["id"],
        "expected_document_revision": ready.doc["revision"],
        "expected_review_revision": 1,
        "destination": "local_folder",
        "acknowledge_local_folder": True,
        "acknowledge_exact_plan": True,
    }
    refused = ready.client.post("/api/v1/filing/request", headers=ready.h, json=body)
    assert refused.status_code == 409 and denials(ready.store)[-1] == "filing.review_changed"
    assert rows(ready.store) == []


@pytest.mark.parametrize("status", ["no_text", "invalid", "resource_limit", "unavailable"])
def test_only_the_encrypted_status_is_eligible(ready, status):
    with ready.store.begin() as db:
        db.get(DocumentRecord, UUID(ready.doc["id"])).extraction_json = {
            **db.get(DocumentRecord, UUID(ready.doc["id"])).extraction_json,
            "status": status,
        }
    refused = ready.request()
    assert refused.status_code == 409 and denials(ready.store)[-1] == "filing.original_not_eligible"
    assert rows(ready.store) == []


def test_a_document_with_a_reviewed_invoice_review_or_a_forgotten_one_is_not_eligible(ready):
    now = identity.now_utc()
    with ready.store.begin() as db:
        source = db.get(DocumentRecord, UUID(ready.doc["id"]))
        db.add(
            InvoiceReview(
                document_id=source.id,
                owner_id=source.owner_id,
                scope_key=source.scope_key,
                state="reviewed",
                revision=1,
                source_revision=source.revision,
                data={},
                issuer_key="synthetic",
                number_key="synthetic",
                created_at=now,
                updated_at=now,
            )
        )
    assert ready.request().status_code == 409
    assert denials(ready.store)[-1] == "filing.original_not_eligible"
    with ready.store.begin() as db:
        db.delete(db.get(InvoiceReview, UUID(ready.doc["id"])))
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    assert ready.request().status_code in {404, 409}
    assert rows(ready.store) == []


def test_another_owner_or_scope_cannot_use_the_consent(ready):
    other = signin(ready.client, "bob")
    refused = original_request(ready.client, other, ready.doc, ready.raw, ready.root_id)
    assert refused.status_code in {403, 404}
    wrong_scope = ready.request(scope="member_a_private")
    assert wrong_scope.status_code in {403, 404, 422}
    assert rows(ready.store) == []
    nothing_written(ready)


def test_the_folder_environment_gates_the_route_with_fixed_names(ready, monkeypatch):
    for value, name in (
        ("pilot", "filing.alpha_not_enabled"),
        ("Family_Alpha", "filing.folder_mode_invalid"),
    ):
        monkeypatch.setattr(settings, "filing_folder_mode", value)
        assert ready.request().status_code == 422
        assert denials(ready.store)[-1] == name
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    monkeypatch.setattr(settings, "filing_folder_root_id", "")
    assert ready.request().status_code == 422
    assert denials(ready.store)[-1] == "filing.folder_not_configured"
    assert rows(ready.store) == []


def test_an_unactivated_root_takes_no_request(ready):
    folder_authority.revoke(ready.store, ready.destination, technical_admin(ready.store))
    assert ready.request().status_code == 422
    assert denials(ready.store)[-1] == "filing.folder_not_activated"
    assert rows(ready.store) == []


# --------------------------------------------------------------------- purposes never authorize each other
def test_a_request_of_the_other_purpose_on_the_document_blocks_a_new_one(ready):
    now = identity.now_utc()
    with ready.store.begin() as db:
        db.add(
            FilingExecution(
                document_id=UUID(ready.doc["id"]),
                owner_id=db.get(DocumentRecord, UUID(ready.doc["id"])).owner_id,
                scope_key=ready.doc["scope"],
                plan_revision=1,
                source_revision=ready.doc["revision"],
                destination_key=filing.destination_key(ready.doc["scope"], "invoices/2026/a.pdf"),
                destination="local_folder",
                folder_root_id=ready.root_id,
                folder_epoch=None,
                folder_consent=None,
                revision=1,
                state="pending",
                attempts=0,
                next_attempt_at=now,
                created_at=now,
                updated_at=now,
            )
        )
    refused = ready.request()
    assert refused.status_code == 409 and denials(ready.store)[-1] == "filing.purpose_mismatch"
    assert len(rows(ready.store)) == 1


def test_neither_digest_authorizes_the_other_purpose(ready):
    ready.request()
    row = only_row(ready)
    with ready.store() as db:
        source = db.get(filing.Source, row.document_id)
        assert filing.is_opaque(row, source) and filing.consent_authorizes(row, source)
        invoice_style = filing.row_consent_digest(row, source)
        assert invoice_style != filing.row_opaque_digest(row, source)
        row.folder_consent = invoice_style  # an invoice-purpose record presented for the original
        assert filing.consent_authorizes(row, source) is False
        row.folder_consent = "0" * 64
        assert filing.consent_authorizes(row, source) is False
        row.folder_consent = None  # a pilot row never inherits it either
        assert filing.consent_authorizes(row, source) is False
        db.rollback()


def test_an_original_request_is_withdrawn_if_the_source_stops_being_restricted(ready):
    ready.request()
    with ready.store.begin() as db:
        source = db.get(DocumentRecord, UUID(ready.doc["id"]))
        source.extraction_json = {**source.extraction_json, "status": "ready"}
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    row = only_row(ready)
    assert row.state == "cancelled" and row.reason == "plan_changed" and row.attempts == 0
    nothing_written(ready)


def test_a_tampered_or_cleared_binding_is_refused(ready):
    ready.request()
    row = only_row(ready)
    with ready.store() as db:
        source = db.get(filing.Source, row.document_id)
        row.destination_key = None  # a scrubbed row has no destination identity
        assert filing.consent_authorizes(row, source) is False
        db.rollback()


# ------------------------------------------------------------- replay, retry, collision, bounds
def test_a_retry_after_a_timeout_never_starts_a_second_request_and_reconciles_first(ready, clock):
    ready.request()
    destination = ready.destination

    def lost(*_args, **_kwargs):
        raise TimeoutError("synthetic timeout")

    real = destination.publish
    destination.publish = lost
    assert folder_pass(ready.store, destination)["unknown"] == 1
    destination.publish = real
    row = only_row(ready)
    assert row.state == "unknown" and row.attempts == 1
    # While the outcome is unknown the same request only replays it.
    again = ready.request()
    assert again.status_code == 200 and again.json()["filing"]["state"] == "unknown"
    assert len(rows(ready.store)) == 1
    nothing_written(ready)
    # The worker reconciles by lookup before anything is retried, then files exactly once.
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)
    folder_pass(ready.store, destination)
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)
    folder_pass(ready.store, destination)
    row = only_row(ready)
    assert row.state == "filed" and published(ready.folder, ready.path) == ready.raw
    assert len(rows(ready.store)) == 1


def test_a_foreign_file_at_the_name_is_a_collision_and_is_never_replaced(ready):
    ready.request()
    target = Path(ready.folder, ready.path)
    target.parent.mkdir(parents=True)
    target.write_bytes(ready.raw)  # byte-identical, but not ours
    assert folder_pass(ready.store, ready.destination)["failed"] == 1
    assert only_row(ready).reason == "collision"
    assert target.read_bytes() == ready.raw and evidence_names(ready.folder) == []
    # A failed request is not revived; a fresh one meets the same foreign file and fails the same way.
    fresh = ready.request()
    assert fresh.status_code == 201 and ordered(ready.store)[-1].plan_revision == 2
    assert folder_pass(ready.store, ready.destination)["failed"] == 1
    assert target.read_bytes() == ready.raw and evidence_names(ready.folder) == []


def test_a_filed_original_is_never_overwritten_by_another_request(ready):
    ready.request()
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    inode = Path(ready.folder, ready.path).stat().st_ino
    again = ready.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert len(rows(ready.store)) == 1
    assert Path(ready.folder, ready.path).stat().st_ino == inode


def test_bytes_changed_after_the_request_are_never_written(ready):
    ready.request()
    row = only_row(ready)
    with ready.store.begin() as db:
        version = db.scalar(
            select(DocumentVersion).where(
                DocumentVersion.document_id == row.document_id,
                DocumentVersion.revision == row.source_revision,
            )
        )
        changed = bytearray(version.original_bytes)
        changed[-8] ^= 0xFF  # same size, different bytes: the recorded digest no longer matches
        version.original_bytes = bytes(changed)
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    assert only_row(ready).reason == "plan_changed" and only_row(ready).attempts == 0
    nothing_written(ready)


def test_the_request_limit_is_three_per_document_revision(ready):
    for number in (1, 2, 3):
        created = ready.request()
        assert created.status_code == 201, created.json()
        filing_id = created.json()["filing"]
        cancelled = ready.client.post(
            "/api/v1/filing/cancel",
            headers=ready.h,
            json={
                "scope": ready.doc["scope"],
                "execution_id": filing_id["id"],
                "expected_revision": filing_id["revision"],
            },
        )
        assert cancelled.status_code == 200
        assert [row.plan_revision for row in ordered(ready.store)] == list(range(1, number + 1))
    refused = ready.request()
    assert refused.status_code == 409 and denials(ready.store)[-1] == "filing.request_limit"
    assert len(rows(ready.store)) == 3
    nothing_written(ready)


# ------------------------------------------- stale, revoked and restored authority (spec 081 rule)
def test_revoking_and_activating_again_never_revives_an_older_request(ready):
    ready.request()
    old = only_row(ready)
    folder_authority.revoke(ready.store, ready.destination, technical_admin(ready.store))
    assert folder_pass(ready.store, ready.destination)["skipped"] == 1
    nothing_written(ready)
    # While revoked, asking again only replays the one pending request: no second row is made.
    replay = ready.request()
    assert replay.status_code == 200 and replay.json()["filing"]["id"] == str(old.id)
    release_writes(ready.store, ready.folder, ready.root_id)
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    row = only_row(ready)
    assert row.state == "cancelled" and row.reason == "authority_expired" and row.attempts == 0
    nothing_written(ready)
    # A fresh request is possible now: next request revision, its own digest, the current epoch.
    fresh = ready.request()
    assert fresh.status_code == 201, fresh.json()
    first, second = ordered(ready.store)
    assert first.id == old.id and first.state == "cancelled"
    assert second.plan_revision == 2 and second.folder_consent != first.folder_consent
    assert second.folder_epoch != first.folder_epoch
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    assert published(ready.folder, ready.path) == ready.raw
    first, second = ordered(ready.store)
    assert first.state == "cancelled" and second.state == "filed"


def test_a_request_made_before_a_revocation_stays_refused_when_authority_returns_unchanged(ready):
    ready.request()
    folder_authority.revoke(ready.store, ready.destination, technical_admin(ready.store))
    release_writes(ready.store, ready.folder, ready.root_id)
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    assert only_row(ready).reason == "authority_expired"
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    nothing_written(ready)


def test_a_root_the_consent_did_not_name_is_never_written(ready, monkeypatch, tmp_path):
    from app import folder_destination

    ready.request()
    other = tmp_path / "other-root"
    other.mkdir()
    other_id = folder_destination.initialize(other)
    monkeypatch.setattr(settings, "filing_folder_root", other)
    monkeypatch.setattr(settings, "filing_folder_root_id", other_id)
    release_writes(ready.store, other, other_id)
    assert folder_pass(ready.store, make_destination(other, other_id))["cancelled"] == 1
    assert evidence_names(other) == [] and published(other, ready.path) is None
    assert only_row(ready).reason == "plan_changed"


def test_an_original_request_is_withdrawn_when_the_mode_goes_back(ready, monkeypatch):
    ready.request()
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    nothing_written(ready)


# ----------------------------------------------------------------------------------- lifecycle
def test_forgetting_the_source_scrubs_the_consent_but_not_the_filed_copy(ready):
    ready.request()
    folder_pass(ready.store, ready.destination)
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    row = only_row(ready)
    assert row.state == "filed" and row.scrubbed_at is not None
    assert row.folder_consent is None and row.destination_key is None
    assert published(ready.folder, ready.path) == ready.raw


def test_forgetting_before_the_pass_cancels_and_writes_nothing(ready):
    ready.request()
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    assert only_row(ready).state == "cancelled"
    nothing_written(ready)


def test_a_worker_pass_over_original_work_never_touches_the_simulated_destination(ready):
    ready.request()
    memory = filing.SyntheticDestination()
    from app import filing_worker

    assert filing_worker.run_once(memory, ready.store)["checked"] == 0 and memory.writes == 0


def test_the_destination_is_derived_from_the_document_id_only(ready):
    assert filing.original_path(ready.doc["id"]) == ready.path
    row = ready.request().json()["filing"]
    assert "path" not in row and ready.path not in str(row)
    with pytest.raises(ValueError):
        filing.original_path("not-a-uuid")


def test_the_listing_still_advertises_the_alpha_folder_that_the_panel_needs(ready):
    page = ready.client.post(
        "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
    ).json()
    assert page["local_folder_alpha"] == {"root_id": ready.root_id}


# --------------------------------------------------------------------------------- migration text
def load(name):
    path = Path(__file__).parents[1] / "alembic" / "versions" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def test_the_migration_changes_only_the_insert_rule_and_adds_no_grant():
    old, new = load("0039_filing_local_folder"), load("0055_filing_opaque_original")
    assert new.down_revision == "0054_filing_alpha_consent"
    assert new.PREVIOUS_GUARD == old.GUARD  # the downgrade restores the 0039 function exactly
    # Removing the one new rule and its parentheses gives the old function back, nothing else.
    upgraded = squash(new.GUARD)
    assert squash(new.OPAQUE_RULE) in upgraded
    restored = upgraded.replace(squash(new.OPAQUE_RULE), "").replace(
        "IF NOT (EXISTS(", "IF NOT EXISTS("
    )
    restored = restored.replace("NEW.plan_revision) ) THEN", "NEW.plan_revision) THEN")
    assert squash(restored) == squash(old.GUARD)
    for text in (new.GUARD, new.REFUSE):
        assert "GRANT" not in text.upper() and "REVOKE" not in text.upper()
    # Every condition of the new rule the design names is present.
    for needle in (
        "NEW.destination='local_folder'",
        "NEW.folder_consent IS NOT NULL",
        "d.owner_id=NEW.owner_id",
        "d.scope_key=NEW.scope_key",
        "d.state='active'",
        "d.revision=NEW.source_revision",
        "d.reviewed IS NOT TRUE",
        "d.extraction_json->>'status'='encrypted'",
        "r.state='reviewed'",
        "invoices/originals/",
        "=NEW.destination_key",
    ):
        assert needle in new.OPAQUE_RULE, needle
    assert "RAISE EXCEPTION" in new.REFUSE and "folder_consent IS NOT NULL" in new.REFUSE
    # The SQL path derivation and the application's agree on the shape.
    assert filing.ORIGINAL_ROOT == "invoices/originals"


def test_the_migration_adds_nothing_to_the_models():
    from sqlalchemy import CheckConstraint

    names = {
        c.name for c in FilingExecution.__table__.constraints if isinstance(c, CheckConstraint)
    }
    assert "ck_filing_consent" in names  # unchanged: no column and no constraint was added
    assert not any("opaque" in column.name for column in FilingExecution.__table__.columns)
