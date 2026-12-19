# ruff: noqa: F811 - pytest fixtures shared with the spec 081 modules are imported by name
"""Spec 114: family-alpha filing of an exact reviewed PDF without a prelisted hash (in-process, SQLite).

The generated synthetic PDF is above 128 KiB and on no list. The sealed column, the binding trigger,
the runtime role and the migration round trip are PostgreSQL evidence (integration/test_filing_alpha_postgres.py).
"""

import re
from pathlib import Path
from uuid import uuid4

import pytest
from alpha_support import ALPHA_SIZE, alpha_source, consent, sha, sized_pdf
from folder_support import (
    enable_folder,
    folder_body,
    folder_pass,
    folder_request,
    make_destination,
    release_writes,
    technical_admin,
)
from sqlalchemy import select
from test_approvals import signin
from test_documents import call as document_call
from test_filing import rows
from test_filing_folder import clock, denials, evidence_names, published  # noqa: F401
from test_invoice_filing import approved

from app import filing, filing_worker, folder_authority, folder_destination
from app.config import settings
from app.models import AuditEvent, DocumentVersion
from app.upload_limits import MAX_PDF_BYTES

ALPHA = "family_alpha"
LEGACY_LIMIT = 131072


@pytest.fixture
def ready(auth_client, auth_store, monkeypatch, tmp_path, clock):
    """An unlisted 200 KiB reviewed PDF, an approved plan, an activated marked root, family-alpha mode on."""
    h = signin(auth_client)
    doc, receipt, path, raw = alpha_source(auth_client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path)  # no allow-list entry for this PDF
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    release_writes(auth_store, folder, root_id)

    class Ready:
        pass

    r = Ready()
    r.client, r.h, r.doc, r.receipt, r.path, r.raw = auth_client, h, doc, receipt, path, raw
    r.folder, r.root_id, r.store = folder, root_id, auth_store
    r.destination = make_destination(folder, root_id)
    r.consent = lambda **changes: consent(raw, path, root_id, **changes)
    r.request = lambda **changes: folder_request(
        auth_client, h, doc, receipt, **({"alpha_consent": r.consent()} | changes)
    )
    return r


def nothing_written(ready):
    assert published(ready.folder, ready.path) is None and evidence_names(ready.folder) == []


def only_row(ready):
    (row,) = rows(ready.store)
    return row


def test_the_generated_pdf_is_above_the_old_limit_unlisted_and_exactly_sized(ready):
    assert LEGACY_LIMIT < len(ready.raw) == ALPHA_SIZE <= MAX_PDF_BYTES
    assert sha(ready.raw) not in filing.folder_allowed_hashes()
    assert filing.folder_allowed_hashes() == set()


def test_a_consented_unlisted_pdf_is_filed_byte_for_byte_and_replays_safely(ready):
    created = ready.request()
    assert created.status_code == 201, created.json()
    assert created.json()["filing"]["destination"] == "local_folder"
    row = only_row(ready)
    assert re.fullmatch(r"[0-9a-f]{64}", row.folder_consent) and row.state == "pending"
    result = folder_pass(ready.store, ready.destination)
    assert result["filed"] == 1 and result["quarantined"] == 0
    assert published(ready.folder, ready.path) == ready.raw  # identical bytes, above 128 KiB
    row = only_row(ready)
    assert row.state == "filed" and row.attempts == 1 and row.folder_sha256 == sha(ready.raw)
    assert row.folder_size == len(ready.raw) and evidence_names(ready.folder) == [row.folder_proof]
    # Safe replay: the same request returns the first result and writes nothing more.
    again = ready.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    assert len(rows(ready.store)) == 1
    # Attribution: the request audit event names the consent version, never a hash or a path.
    with ready.store() as db:
        (event,) = [e for e in db.scalars(select(AuditEvent)) if e.event_type == "filing.requested"]
        assert event.metadata_json["consent"] == filing.CONSENT_VERSION
        assert sha(ready.raw) not in str(event.metadata_json) and ready.path not in str(
            event.after_json
        )


def test_audit_precedes_the_effect_the_intent_is_committed_before_the_disk_is_touched(ready):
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


def test_the_pilot_request_without_a_consent_still_files_a_listed_hash_in_both_modes(
    ready, monkeypatch
):
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    created = ready.request(alpha_consent=None)
    assert created.status_code == 201, created.json()
    assert only_row(ready).folder_consent is None
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    assert published(ready.folder, ready.path) == ready.raw


# ---------------------------------------------------------------------------------------- refusals
def test_mode_defaults_and_ambiguous_values(monkeypatch):
    assert settings.filing_folder_mode == "pilot"
    for value, expected in (
        ("", "pilot"),
        ("pilot", "pilot"),
        (" pilot ", "pilot"),
        (ALPHA, ALPHA),
        ("Family_Alpha", None),
        ("alpha", None),
        ("true", None),
        ("1", None),
        ("family-alpha", None),
        ("pilot,family_alpha", None),
    ):
        monkeypatch.setattr(settings, "filing_folder_mode", value)
        assert filing.folder_mode() == expected, value


def test_without_a_consent_an_unlisted_pdf_is_refused_and_nothing_is_recorded(ready):
    refused = ready.request(alpha_consent=None)
    assert refused.status_code == 422
    assert denials(ready.store)[-1] == "filing.alpha_consent_required"
    assert rows(ready.store) == []
    nothing_written(ready)


def test_a_consent_does_nothing_in_pilot_mode(ready, monkeypatch):
    for value in ("pilot", ""):
        monkeypatch.setattr(settings, "filing_folder_mode", value)
        assert ready.request().status_code == 422
        assert denials(ready.store)[-1] == "filing.alpha_not_enabled"
    # and without a consent the old refusal is unchanged
    assert ready.request(alpha_consent=None).status_code == 422
    assert denials(ready.store)[-1] == "filing.folder_source_refused"
    assert rows(ready.store) == []


@pytest.mark.parametrize("value", ["Family_Alpha", "alpha", "true", "garbage"])
def test_an_ambiguous_mode_closes_the_folder_for_every_request(ready, monkeypatch, value):
    monkeypatch.setattr(settings, "filing_folder_mode", value)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    for changes in ({}, {"alpha_consent": None}):
        assert ready.request(**changes).status_code == 422
        assert denials(ready.store)[-1] == "filing.folder_mode_invalid"
    assert rows(ready.store) == [] and not filing.folder_advertised()
    page = ready.client.post(
        "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
    ).json()
    assert "local_folder_available" not in page


def test_the_listing_advertises_the_alpha_folder_without_a_list(ready, monkeypatch):
    def available():
        page = ready.client.post(
            "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
        ).json()
        return page.get("local_folder_available", False)

    assert available() is True
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    assert available() is False  # the pilot needs a listed hash


def test_only_the_alpha_mode_names_the_root_for_the_browser_consent(ready, monkeypatch):
    def page():
        return ready.client.post(
            "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
        ).json()

    assert page()["local_folder_alpha"] == {"root_id": settings.filing_folder_root_id}
    # A listed hash in pilot mode is advertised as before, with no alpha offer.
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    listed = page()
    assert listed["local_folder_available"] is True and "local_folder_alpha" not in listed
    monkeypatch.setattr(settings, "filing_folder_mode", "garbage")
    assert "local_folder_alpha" not in page()


@pytest.mark.parametrize(
    "changes",
    [
        {"source_sha256": "0" * 64},
        {"source_byte_size": ALPHA_SIZE + 1},
        {"source_byte_size": ALPHA_SIZE - 1},
        {"relative_path": "invoices/elsewhere/other.pdf"},
        {"folder_root_id": str(uuid4())},
    ],
)
def test_every_value_the_owner_consented_to_must_equal_the_current_record(ready, changes):
    refused = ready.request(alpha_consent=ready.consent(**changes))
    assert refused.status_code == 409
    assert denials(ready.store)[-1] == "filing.consent_mismatch"
    assert rows(ready.store) == []
    nothing_written(ready)


@pytest.mark.parametrize(
    "changes",
    [
        {"acknowledge_exact_pdf": False},
        {"acknowledge_exact_pdf": None},
        {"acknowledge_exact_pdf": 1},
        {"source_sha256": "A" * 64},
        {"source_sha256": "short"},
        {"source_byte_size": 0},
        {"source_byte_size": MAX_PDF_BYTES + 1},
        {"source_byte_size": "200"},
        {"folder_root_id": "short"},
        {"relative_path": ""},
        {"unexpected": True},
    ],
)
def test_a_malformed_consent_is_refused_before_anything_is_read(ready, changes):
    assert ready.request(alpha_consent=ready.consent(**changes)).status_code == 422
    assert rows(ready.store) == []


def test_the_consent_object_cannot_ride_on_the_simulated_destination(ready):
    body = folder_body(ready.doc, ready.receipt, alpha_consent=ready.consent())
    body.update(destination="synthetic", acknowledge_synthetic_destination=True)
    body.pop("acknowledge_local_folder")
    assert (
        ready.client.post("/api/v1/filing/request", headers=ready.h, json=body).status_code == 422
    )
    assert rows(ready.store) == []


def test_a_stale_document_or_review_revision_is_refused(ready):
    document = ready.request(expected_document_revision=ready.doc["revision"] + 1)
    assert document.status_code == 409 and denials(ready.store)[-1] == "filing.source_changed"
    review = ready.request(expected_review_revision=ready.receipt["review_revision"] + 1)
    assert review.status_code == 409 and denials(ready.store)[-1] == "filing.review_changed"
    assert rows(ready.store) == []


def test_another_owner_or_scope_cannot_use_the_consent(ready):
    other = signin(ready.client, "bob")
    refused = folder_request(
        ready.client, other, ready.doc, ready.receipt, alpha_consent=ready.consent()
    )
    assert refused.status_code in {403, 404}
    wrong_scope = ready.request(scope="member_a_private")
    assert wrong_scope.status_code in {403, 404, 422}
    assert rows(ready.store) == []
    nothing_written(ready)


def test_an_unactivated_root_takes_no_request(ready):
    folder_authority.revoke(ready.store, ready.destination, technical_admin(ready.store))
    assert ready.request().status_code == 422
    assert denials(ready.store)[-1] == "filing.folder_not_activated"
    assert rows(ready.store) == []


def test_replaying_with_a_different_consent_is_a_conflict_not_a_second_request(ready):
    assert ready.request().status_code == 201
    assert ready.request(alpha_consent=None).status_code == 409
    assert denials(ready.store)[-1] == "filing.consent_changed"
    wrong = ready.request(alpha_consent=ready.consent(source_sha256="0" * 64))
    assert wrong.status_code == 409 and denials(ready.store)[-1] == "filing.consent_mismatch"
    assert len(rows(ready.store)) == 1


def test_a_pilot_request_cannot_be_replayed_into_an_alpha_one(ready, monkeypatch):
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    assert ready.request(alpha_consent=None).status_code == 201
    assert ready.request().status_code == 409
    assert denials(ready.store)[-1] == "filing.consent_changed"
    assert only_row(ready).folder_consent is None


# ------------------------------------------------------------------------- claim and publication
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


def test_a_foreign_file_at_the_name_is_a_collision_and_is_never_replaced(ready):
    ready.request()
    target = Path(ready.folder, ready.path)
    target.parent.mkdir(parents=True)
    target.write_bytes(ready.raw)  # byte-identical, but not ours
    assert folder_pass(ready.store, ready.destination)["failed"] == 1
    assert only_row(ready).reason == "collision"
    assert target.read_bytes() == ready.raw and evidence_names(ready.folder) == []


def test_a_file_that_was_filed_is_not_overwritten_by_a_second_alpha_request(ready):
    ready.request()
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    inode = Path(ready.folder, ready.path).stat().st_ino
    again = approved(ready.client, ready.h, ready.doc, ready.receipt)
    fresh = ready.request(expected_review_revision=again["review_revision"])
    assert fresh.status_code == 409 and denials(ready.store)[-1] == "filing.destination_taken"
    assert Path(ready.folder, ready.path).stat().st_ino == inode


def test_a_root_the_consent_did_not_name_is_never_written(ready, monkeypatch, tmp_path):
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


def test_an_unmarked_root_is_not_written(ready, tmp_path):
    ready.request()
    bare = tmp_path / "unmarked"
    bare.mkdir()
    destination = folder_destination.FolderDestination(bare, ready.root_id)
    result = folder_pass(ready.store, destination)
    assert result["filed"] == 0 and result["skipped"] == 1
    assert list(bare.iterdir()) == [] and only_row(ready).attempts == 0


def test_revoking_and_activating_again_never_revives_an_older_alpha_request(ready):
    ready.request()
    folder_authority.revoke(ready.store, ready.destination, technical_admin(ready.store))
    assert folder_pass(ready.store, ready.destination)["skipped"] == 1
    nothing_written(ready)
    release_writes(ready.store, ready.folder, ready.root_id)
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    row = only_row(ready)
    assert row.state == "cancelled" and row.reason == "authority_expired" and row.attempts == 0
    nothing_written(ready)
    # Asking again for the same plan revision only replays the ended request ...
    replay = ready.request().json()
    assert replay["replayed"] and replay["filing"]["state"] == "cancelled"
    # ... a new exact authorization (a re-approved plan and a new consent) files.
    receipt = approved(ready.client, ready.h, ready.doc, ready.receipt)
    fresh = ready.request(expected_review_revision=receipt["review_revision"])
    assert fresh.status_code == 201, fresh.json()
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    assert published(ready.folder, ready.path) == ready.raw


# ------------------------------------------------------------------------------- mode changes
def test_an_alpha_request_is_withdrawn_when_the_mode_goes_back_even_if_the_hash_is_listed(
    ready, monkeypatch
):
    ready.request()
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    assert only_row(ready).reason == "plan_changed"
    nothing_written(ready)


def test_an_alpha_request_is_withdrawn_when_the_mode_becomes_ambiguous(ready, monkeypatch):
    ready.request()
    monkeypatch.setattr(settings, "filing_folder_mode", "Family_Alpha")
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    nothing_written(ready)


def test_a_queued_pilot_request_cannot_inherit_the_alpha_authority(ready, monkeypatch):
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    assert ready.request(alpha_consent=None).status_code == 201  # queued under the pilot guard
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", "")  # the list is retired
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    row = only_row(ready)
    assert row.reason == "plan_changed" and row.folder_consent is None and row.attempts == 0
    nothing_written(ready)


def test_a_queued_pilot_request_keeps_only_its_own_listed_authority(ready, monkeypatch):
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(ready.raw))
    assert ready.request(alpha_consent=None).status_code == 201
    monkeypatch.setattr(
        settings, "filing_folder_mode", ALPHA
    )  # list kept: still the pilot's authority
    assert folder_pass(ready.store, ready.destination)["filed"] == 1
    assert published(ready.folder, ready.path) == ready.raw


def test_a_pilot_row_with_no_provenance_value_fails_closed_without_a_list(ready, monkeypatch):
    # The shape of every row that exists before the migration: no consent value, hash not listed.
    ready.request()
    with ready.store.begin() as db:
        db.get(filing.FilingExecution, only_row(ready).id).folder_consent = None
    assert folder_pass(ready.store, ready.destination)["cancelled"] == 1
    nothing_written(ready)


def test_a_tampered_or_cleared_binding_is_refused(ready):
    ready.request()
    row = only_row(ready)
    with ready.store() as db:
        source = db.get(filing.Source, row.document_id)
        assert filing.consent_authorizes(row, source) is True
        row.folder_consent = "0" * 64
        assert filing.consent_authorizes(row, source) is False
        row.folder_consent = filing.row_consent_digest(row, source)
        row.destination_key = None  # a scrubbed row has no destination identity
        assert filing.consent_authorizes(row, source) is False
        db.rollback()


# ------------------------------------------------------------------------------------ lifecycle
def test_cancelling_before_the_pass_writes_nothing(ready):
    created = ready.request().json()["filing"]
    cancelled = ready.client.post(
        "/api/v1/filing/cancel",
        headers=ready.h,
        json={
            "scope": ready.doc["scope"],
            "execution_id": created["id"],
            "expected_revision": created["revision"],
        },
    )
    assert cancelled.status_code == 200
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    nothing_written(ready)


def test_forgetting_the_source_scrubs_the_consent_but_not_the_filed_copy(ready):
    ready.request()
    folder_pass(ready.store, ready.destination)
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    row = only_row(ready)
    assert row.state == "filed" and row.scrubbed_at is not None
    assert row.folder_consent is None and row.destination_key is None and row.folder_target is None
    assert published(ready.folder, ready.path) == ready.raw


def test_forgetting_before_the_pass_cancels_and_writes_nothing(ready):
    ready.request()
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    assert folder_pass(ready.store, ready.destination)["checked"] == 0
    row = only_row(ready)
    assert row.state == "cancelled" and row.folder_consent is None
    nothing_written(ready)


# ------------------------------------------------------------------------------------- bounds
def test_the_file_bound_is_unchanged_at_eight_mebibytes_for_a_consented_request(monkeypatch):
    exact = sized_pdf("Synthetic bound fixture", MAX_PDF_BYTES)
    over = exact + b"0"
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    assert folder_destination.acceptable_original(exact, sha(exact), len(exact), consented=True)
    assert not folder_destination.acceptable_original(over, sha(over), len(over), consented=True)
    assert not folder_destination.acceptable_original(b"", sha(b""), 0, consented=True)
    monkeypatch.setattr(settings, "filing_folder_root_id", "11111111-1111-4111-8111-111111111111")
    plan = {"relative_path": "invoices/2026/a.pdf"}
    big = type("S", (), {"sha256": sha(exact), "byte_size": MAX_PDF_BYTES})
    huge = type("S", (), {"sha256": sha(over), "byte_size": MAX_PDF_BYTES + 1})
    assert filing.folder_refusal(big, plan, True) is None
    assert filing.folder_refusal(huge, plan, True) == "filing.folder_source_refused"


def test_the_destination_never_accepts_an_unlisted_hash_without_the_consent_or_the_mode(
    monkeypatch,
):
    data = sized_pdf("Synthetic gate fixture", ALPHA_SIZE)
    args = (data, sha(data), len(data))
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    assert folder_destination.acceptable_original(*args, consented=True)
    assert not folder_destination.acceptable_original(*args)
    for mode in ("pilot", "", "garbage"):
        monkeypatch.setattr(settings, "filing_folder_mode", mode)
        assert not folder_destination.acceptable_original(*args, consented=True)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(data))
    assert folder_destination.acceptable_original(*args)  # the pilot's own rule is unchanged


def test_a_worker_pass_over_alpha_work_never_touches_the_simulated_destination(ready):
    ready.request()
    memory = filing.SyntheticDestination()
    assert filing_worker.run_once(memory, ready.store)["checked"] == 0 and memory.writes == 0


# --------------------------------------------------------------------------------- migration text
def test_the_draft_migration_keeps_the_0040_rules_and_adds_only_the_consent_rule():
    import importlib.util

    def load(name):
        spec = importlib.util.spec_from_file_location(
            name, Path(__file__).parents[1] / "alembic" / "versions" / f"{name}.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    old, new = load("0040_filing_folder_authority"), load("0054_filing_alpha_consent")

    def squash(text):
        return re.sub(r"\s+", " ", text).strip()

    original = re.search(
        r"CREATE FUNCTION public\.butler_filing_folder_binding\(\).*?END; \$\$;",
        old.FUNCTIONS,
        re.DOTALL,
    ).group(0)
    # Downgrade restores the 0040 function exactly (apart from OR REPLACE).
    restored = new.BINDING_HEAD + new.BINDING_TAIL
    assert squash(restored).replace("CREATE OR REPLACE FUNCTION", "CREATE FUNCTION") == squash(
        original
    )
    # Upgrade is that function plus the one consent rule, and nothing else.
    upgraded = squash(new.BINDING_HEAD + new.CONSENT_RULE + new.BINDING_TAIL)
    assert squash(new.CONSENT_RULE) in upgraded
    assert squash(upgraded.replace(squash(new.CONSENT_RULE), "")) == squash(restored)
    assert "folder_consent" not in original and "folder_consent" in upgraded
    assert "REVOKE" not in new.UPGRADE and "GRANT" not in new.UPGRADE
    assert "folder_consent IS NOT NULL" in new.REFUSE and "RAISE EXCEPTION" in new.REFUSE


def test_the_model_and_the_migration_agree_on_the_check():
    from sqlalchemy import CheckConstraint

    from app.models import FilingExecution

    names = {
        c.name: str(c.sqltext)
        for c in FilingExecution.__table__.constraints
        if isinstance(c, CheckConstraint)
    }
    assert (
        names["ck_filing_consent"]
        == "folder_consent IS NULL OR (destination='local_folder' AND length(folder_consent)=64)"
    )
    migration = Path(__file__).parents[1] / "alembic" / "versions" / "0054_filing_alpha_consent.py"
    assert "length(folder_consent) = 64" in migration.read_text()
