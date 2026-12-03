"""Spec 081: requests and the worker for the synthetic local-folder destination (in-process, SQLite).

The database authority (sealed intent, migration, real locks) is covered in the PostgreSQL integration tests."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from folder_support import (
    enable_folder,
    folder_pass,
    folder_request,
    make_destination,
    pdf_source,
    release_writes,
)
from sqlalchemy import select
from test_approvals import signin
from test_documents import call as document_call
from test_filing import body, rows

from app import filing, filing_worker, folder_destination, identity
from app.models import AuditEvent


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime(2026, 11, 8, 12, tzinfo=UTC)}
    monkeypatch.setattr(identity, "now_utc", lambda: state["now"])
    return state


class Crash(BaseException):
    pass


def evidence_names(folder):
    """Proof files only (their publication markers and scratch copies are separate entries)."""
    return sorted(n for n in os.listdir(Path(folder, ".evidence")) if len(n) == 64)


def denials(store):
    with store() as db:
        return [
            e.event_type for e in db.scalars(select(AuditEvent)) if e.result_status != "success"
        ]


def published(folder, path):
    target = Path(folder, path)
    return target.read_bytes() if target.exists() else None


@pytest.fixture
def ready(auth_client, auth_store, monkeypatch, tmp_path, clock):
    h = signin(auth_client)
    doc, receipt, path, raw = pdf_source(auth_client, h, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path, raw)
    release_writes(auth_store, folder, root_id)

    class Ready:
        pass

    r = Ready()
    r.client, r.h, r.doc, r.receipt, r.path, r.raw = auth_client, h, doc, receipt, path, raw
    r.folder, r.root_id = folder, root_id
    r.destination = make_destination(folder, root_id)
    r.request = lambda **changes: folder_request(auth_client, h, doc, receipt, **changes)
    return r


def test_a_folder_request_needs_its_own_acknowledgement_and_a_configured_fixture(
    ready, auth_store, monkeypatch
):
    for changes in (
        {"acknowledge_local_folder": None},
        {"acknowledge_local_folder": False},
        {"acknowledge_synthetic_destination": True},
        {"acknowledge_exact_plan": False},
        {"destination": "synthetic"},
        {"destination": "elsewhere"},
    ):
        assert ready.request(**changes).status_code == 422, changes
    monkeypatch.setattr(filing.settings, "filing_folder_allowed_sha256", "0" * 64)
    assert ready.request().status_code == 422
    assert denials(auth_store)[-1] == "filing.folder_source_refused"
    monkeypatch.setattr(filing.settings, "filing_folder_allowed_sha256", "")
    assert ready.request().status_code == 422
    assert denials(auth_store)[-1] == "filing.folder_source_refused"
    monkeypatch.setattr(filing.settings, "filing_folder_root_id", None)
    assert ready.request().status_code == 422
    assert denials(auth_store)[-1] == "filing.folder_not_configured"
    assert rows(auth_store) == []


def test_the_listing_advertises_the_folder_only_when_configured_and_keeps_old_receipts(
    ready, monkeypatch
):
    def page():
        return ready.client.post(
            "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
        ).json()

    assert page()["local_folder_available"] is True
    assert ready.request().status_code == 201
    for root_id, allowed in (
        (None, ""),  # the default install
        ("", ""),  # the overlay's empty API defaults
        (None, filing.settings.filing_folder_allowed_sha256),
        ("too-short", filing.settings.filing_folder_allowed_sha256),
        ("x" * 36, filing.settings.filing_folder_allowed_sha256),
        ("00000000-0000-0000-0000-000000000000", filing.settings.filing_folder_allowed_sha256),
        (ready.root_id, " , "),
    ):
        with monkeypatch.context() as patch:
            patch.setattr(filing.settings, "filing_folder_root_id", root_id)
            patch.setattr(filing.settings, "filing_folder_allowed_sha256", allowed)
            seen = page()
        assert "local_folder_available" not in seen, (root_id, allowed)
        assert [item["destination"] for item in seen["items"]] == ["local_folder"]


def test_the_existing_synthetic_request_shape_still_works_and_cannot_write_a_file(
    ready, auth_store
):
    created = ready.client.post(
        "/api/v1/filing/request", headers=ready.h, json=body(ready.doc, ready.receipt)
    )
    assert created.status_code == 201 and created.json()["filing"]["destination"] == "synthetic"
    assert folder_pass(auth_store, ready.destination)["checked"] == 0
    assert published(ready.folder, ready.path) is None and evidence_names(ready.folder) == []
    # The same plan cannot be re-requested for another destination kind.
    other = ready.request()
    assert other.status_code == 409 and denials(auth_store)[-1] == "filing.destination_changed"
    # and the simulated destination files it in memory only
    memory = filing.SyntheticDestination()
    assert filing_worker.run_once(memory, auth_store)["filed"] == 1 and memory.writes == 1
    assert published(ready.folder, ready.path) is None


def test_a_folder_filing_publishes_the_exact_approved_original_once(ready, auth_store):
    created = ready.request()
    assert created.status_code == 201, created.json()
    assert created.json()["filing"]["destination"] == "local_folder"
    memory = filing.SyntheticDestination()
    assert (
        filing_worker.run_once(memory, auth_store)["checked"] == 0
    )  # not the simulated worker's row
    result = folder_pass(auth_store, ready.destination)
    assert result["filed"] == 1 and result["quarantined"] == 0
    assert published(ready.folder, ready.path) == ready.raw
    (row,) = rows(auth_store)
    assert row.state == "filed" and row.attempts == 1 and len(row.folder_proof) == 64
    assert row.folder_root_id == ready.root_id and row.folder_target == ready.path
    assert evidence_names(ready.folder) == [row.folder_proof]
    assert folder_pass(auth_store, ready.destination)["checked"] == 0  # terminal: never replayed


def test_forgetting_before_the_pass_writes_nothing_and_after_it_keeps_the_copy(ready, auth_store):
    assert ready.request().status_code == 201
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    assert folder_pass(auth_store, ready.destination)["checked"] == 0
    assert published(ready.folder, ready.path) is None and evidence_names(ready.folder) == []
    (row,) = rows(auth_store)
    assert row.state == "cancelled" and row.folder_target is None and row.folder_proof is None


def test_a_filed_copy_survives_forgetting_and_the_record_is_scrubbed(ready, auth_store):
    ready.request()
    folder_pass(auth_store, ready.destination)
    assert document_call(ready.client, ready.h, ready.doc, "forget").status_code == 200
    (row,) = rows(auth_store)
    assert row.state == "filed" and row.scrubbed_at is not None and row.folder_target is None
    assert published(ready.folder, ready.path) == ready.raw  # forgetting cannot recall the copy


def test_a_collision_with_a_foreign_identical_file_fails_and_is_never_adopted(ready, auth_store):
    ready.request()
    target = Path(ready.folder, ready.path)
    target.parent.mkdir(parents=True)
    target.write_bytes(ready.raw)
    assert folder_pass(auth_store, ready.destination)["failed"] == 1
    (row,) = rows(auth_store)
    assert row.state == "failed" and row.reason == "collision"
    assert evidence_names(ready.folder) == [] and target.read_bytes() == ready.raw


def test_a_crash_after_the_link_is_reconciled_by_proof_without_a_second_write(
    ready, auth_store, clock
):
    ready.request()

    def hook(point):
        if point == "after_link":
            raise Crash

    with pytest.raises(Crash):
        folder_pass(auth_store, make_destination(ready.folder, ready.root_id, hook))
    (row,) = rows(auth_store)
    assert (
        row.state == "pending" and row.attempt_started_at is not None
    )  # the outcome never committed
    inode = os.stat(Path(ready.folder, ready.path)).st_ino
    clock["now"] += filing.IN_FLIGHT_DEADLINE + timedelta(seconds=1)
    assert folder_pass(auth_store, ready.destination)["unknown"] == 1
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)
    assert folder_pass(auth_store, ready.destination)["filed"] == 1
    (row,) = rows(auth_store)
    assert row.state == "filed" and os.stat(Path(ready.folder, ready.path)).st_ino == inode
    assert len(evidence_names(ready.folder)) == 1


def test_a_crash_before_the_link_is_retried_once_with_the_same_proof(ready, auth_store, clock):
    ready.request()

    def hook(point):
        if point == "after_stage":
            raise Crash

    with pytest.raises(Crash):
        folder_pass(auth_store, make_destination(ready.folder, ready.root_id, hook))
    (row,) = rows(auth_store)
    proof = row.folder_proof
    assert published(ready.folder, ready.path) is None
    clock["now"] += filing.IN_FLIGHT_DEADLINE + timedelta(seconds=1)
    folder_pass(auth_store, ready.destination)  # in flight too long: unknown
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)
    assert (
        folder_pass(auth_store, ready.destination)["retried"] == 1
    )  # lookup absent: back to pending
    assert folder_pass(auth_store, ready.destination)["filed"] == 1
    (row,) = rows(auth_store)
    assert row.state == "filed" and row.folder_proof == proof and row.attempts == 2
    assert (
        evidence_names(ready.folder) == [proof] and published(ready.folder, ready.path) == ready.raw
    )


def test_evidence_the_database_does_not_know_quarantines_writes_but_not_lookups(ready, auth_store):
    ready.request()
    stray = Path(ready.folder, ".evidence", "c" * 64)
    stray.write_bytes(b"%PDF-1.4\nfrom a lost execution")
    result = folder_pass(auth_store, ready.destination)
    assert result["quarantined"] == 1 and result["skipped"] == 1 and result["filed"] == 0
    assert published(ready.folder, ready.path) is None
    (row,) = rows(auth_store)
    assert row.state == "pending" and row.attempts == 0
    stray.unlink()
    assert folder_pass(auth_store, ready.destination)["filed"] == 1


def test_reconcile_only_never_writes(ready, auth_store):
    ready.request()
    result = folder_pass(auth_store, ready.destination, reconcile_only=True)
    assert result["filed"] == 0 and result["skipped"] == 1
    assert published(ready.folder, ready.path) is None
    assert folder_pass(auth_store, ready.destination)["filed"] == 1


def test_a_root_the_row_was_not_bound_to_is_never_written(ready, auth_store, monkeypatch):
    ready.request()
    other = ready.folder.parent / "other-root"
    other.mkdir()
    other_id = folder_destination.initialize(other)
    monkeypatch.setattr(filing.settings, "filing_folder_root_id", other_id)
    # A root without released writes takes nothing; once released, the row bound elsewhere is withdrawn.
    assert folder_pass(auth_store, make_destination(other, other_id))["skipped"] == 1
    release_writes(auth_store, other, other_id)
    assert folder_pass(auth_store, make_destination(other, other_id))["cancelled"] == 1
    assert evidence_names(other) == [] and published(other, ready.path) is None
    (row,) = rows(auth_store)
    assert row.state == "cancelled" and row.reason == "plan_changed"


def test_bytes_that_are_no_longer_an_allowed_fixture_cancel_before_any_effect(
    ready, auth_store, monkeypatch
):
    ready.request()
    monkeypatch.setattr(filing.settings, "filing_folder_allowed_sha256", "")
    assert folder_pass(auth_store, ready.destination)["cancelled"] == 1
    assert published(ready.folder, ready.path) is None and evidence_names(ready.folder) == []


def test_unproven_ownership_stays_unknown_and_is_never_overwritten(ready, auth_store, clock):
    ready.request()

    def hook(point):
        if point == "after_link":
            raise Crash

    with pytest.raises(Crash):
        folder_pass(auth_store, make_destination(ready.folder, ready.root_id, hook))
    evidence = Path(ready.folder, ".evidence", rows(auth_store)[0].folder_proof)
    evidence.write_bytes(ready.raw + b"altered")  # the shared inode changes under both names
    clock["now"] += filing.IN_FLIGHT_DEADLINE + timedelta(seconds=1)
    folder_pass(auth_store, ready.destination)
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)
    assert folder_pass(auth_store, ready.destination)["unknown"] == 1
    (row,) = rows(auth_store)
    assert row.state == "unknown" and row.reason == "ownership_unproven"
    assert published(ready.folder, ready.path) == ready.raw + b"altered"


@pytest.mark.parametrize("disturbance", ["deleted", "moved", "replaced", "intent_only"])
def test_a_possible_publication_that_cannot_be_proven_is_held_and_never_written_again(
    ready, auth_store, clock, disturbance
):
    ready.request()
    point = "after_intent" if disturbance == "intent_only" else "after_link"

    def hook(reached):
        if reached == point:
            raise Crash

    with pytest.raises(Crash):
        folder_pass(auth_store, make_destination(ready.folder, ready.root_id, hook))
    target = Path(ready.folder, ready.path)
    if disturbance == "moved":
        target.rename(Path(ready.folder, "moved.pdf"))
    elif disturbance != "intent_only":
        target.unlink()
    if disturbance == "replaced":
        target.write_bytes(b"%PDF-1.4\nforeign")
    expected = published(ready.folder, ready.path)
    clock["now"] += filing.IN_FLIGHT_DEADLINE + timedelta(seconds=1)
    assert folder_pass(auth_store, ready.destination)["unknown"] == 1
    for _ in range(3):
        clock["now"] += filing.BACKOFF[-1] + timedelta(seconds=1)
        result = folder_pass(auth_store, ready.destination)
        assert result["unknown"] == 1 and result["retried"] == 0 and result["filed"] == 0
    (row,) = rows(auth_store)
    assert row.state == "unknown" and row.reason == "ownership_unproven" and row.attempts == 1
    assert published(ready.folder, ready.path) == expected


def test_the_listing_never_exposes_the_proof_or_the_name(ready, auth_store):
    created = ready.request().json()["filing"]
    folder_pass(auth_store, ready.destination)
    page = ready.client.post(
        "/api/v1/filing/query", headers=ready.h, json={"scope": ready.doc["scope"]}
    ).json()
    text = str(created) + str(page)
    (row,) = rows(auth_store)
    assert row.folder_proof not in text and ready.path not in text and ready.root_id not in text
