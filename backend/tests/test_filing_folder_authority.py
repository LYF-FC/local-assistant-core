# ruff: noqa: F811 - pytest fixtures shared with the spec 081 modules are imported by name
"""Spec 081 write authority (in-process, SQLite): nothing is written without a current activation, and an
activation never revives a request made before it. The binding to the physical database, the guards and a real
dump/restore are PostgreSQL evidence (integration tests and scripts/test-db-restore.sh)."""

import json
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from folder_support import folder_pass, make_destination, release_writes, technical_admin
from sqlalchemy import select
from test_filing import rows
from test_filing_folder import Crash, clock, denials, evidence_names, published, ready  # noqa: F401
from test_invoice_filing import approved

from app import filing, filing_worker, folder_authority, folder_destination
from app.models import AuditEvent, FilingFolderAuthority, User

AUTHORITY = folder_destination.AUTHORITY


def revoke(ready, store):
    return folder_authority.revoke(store, ready.destination, technical_admin(store))


def history(store):
    with store() as db:
        return [
            r.kind
            for r in db.scalars(
                select(FilingFolderAuthority).order_by(FilingFolderAuthority.sequence)
            )
        ]


def nothing_written(ready):
    assert published(ready.folder, ready.path) is None
    assert os.listdir(Path(ready.folder, ".evidence")) == []


def crash_at(ready, store, point):
    def hook(reached):
        if reached == point:
            raise Crash

    with pytest.raises(Crash):
        folder_pass(store, make_destination(ready.folder, ready.root_id, hook))


def reap(ready, store, clock):
    clock["now"] += filing.IN_FLIGHT_DEADLINE + timedelta(seconds=1)
    assert folder_pass(store, ready.destination)["unknown"] == 1
    clock["now"] += filing.RECONCILE_INTERVAL + timedelta(seconds=1)


def test_without_released_writes_no_request_is_accepted(ready, auth_store):
    revoke(ready, auth_store)
    assert ready.request().status_code == 422
    assert denials(auth_store)[-1] == "filing.folder_not_activated"
    assert rows(auth_store) == []


def test_a_request_is_bound_to_the_current_authority_which_the_api_never_exposes(ready, auth_store):
    created = ready.request().json()
    (row,) = rows(auth_store)
    with auth_store() as db:
        assert row.folder_epoch == folder_authority.current_epoch(db)
    assert row.folder_epoch == ready.destination.authority_epoch()
    assert row.folder_epoch not in json.dumps(created)


def test_the_synthetic_destination_needs_no_folder_authority(ready, auth_store):
    from test_filing import body

    revoke(ready, auth_store)
    made = ready.client.post(
        "/api/v1/filing/request", headers=ready.h, json=body(ready.doc, ready.receipt)
    )
    assert made.status_code == 201
    assert rows(auth_store)[0].folder_epoch is None


@pytest.mark.parametrize(
    "damage",
    [
        "missing",
        "garbage",
        "empty",
        "other_epoch",
        "other_root",
        "wrong_schema",
        "symlink",
        "directory",
        "unreadable",
    ],
)
def test_a_missing_or_mismatched_folder_side_writes_nothing_and_leaves_the_row(
    ready, auth_store, damage
):
    ready.request()
    held = Path(ready.folder, AUTHORITY)
    good = json.loads(held.read_text())
    held.unlink()
    if damage == "garbage":
        held.write_bytes(b"\x00not json")
    elif damage == "empty":
        held.write_bytes(b"")
    elif damage == "other_epoch":
        held.write_text(json.dumps({**good, "epoch": "0" * 64}))
    elif damage == "other_root":
        held.write_text(json.dumps({**good, "root_id": "1" * 36}))
    elif damage == "wrong_schema":
        held.write_text(json.dumps({**good, "schema": 2}))
    elif damage == "symlink":
        copy = Path(ready.folder, "copy.json")
        copy.write_text(json.dumps(good))
        held.symlink_to(copy)
    elif damage == "directory":
        held.mkdir()
    elif damage == "unreadable":
        assert os.geteuid() != 0, "permission cases need an unprivileged user"
        held.write_text(json.dumps(good))
        held.chmod(0)
    before = rows(auth_store)[0].revision
    for _ in range(2):
        result = folder_pass(auth_store, ready.destination)
        assert result["filed"] == 0 and result["skipped"] == 1
    (row,) = rows(auth_store)
    assert row.state == "pending" and row.attempts == 0 and row.revision == before
    nothing_written(ready)


def test_a_later_activation_withdraws_an_older_request_and_only_a_new_one_files(ready, auth_store):
    ready.request()
    revoke(ready, auth_store)
    assert folder_pass(auth_store, ready.destination)["skipped"] == 1
    nothing_written(ready)
    release_writes(auth_store, ready.folder, ready.root_id)
    assert folder_pass(auth_store, ready.destination)["cancelled"] == 1
    (row,) = rows(auth_store)
    assert row.state == "cancelled" and row.reason == "authority_expired" and row.attempts == 0
    nothing_written(ready)
    # Asking again for the same plan revision only replays the ended request.
    replay = ready.request().json()
    assert replay["replayed"] and replay["filing"]["state"] == "cancelled"
    # A new exact authorization: the plan is approved again and requested again.
    receipt = approved(ready.client, ready.h, ready.doc, ready.receipt)
    fresh = ready.request(expected_review_revision=receipt["review_revision"])
    assert fresh.status_code == 201, fresh.json()
    assert folder_pass(auth_store, ready.destination)["filed"] == 1
    assert published(ready.folder, ready.path) == ready.raw
    assert history(auth_store) == ["activated", "revoked", "activated"]


def test_a_scheduled_retry_does_not_outlive_its_authority(ready, auth_store, clock):
    ready.request()
    crash_at(ready, auth_store, "after_stage")
    reap(ready, auth_store, clock)
    assert folder_pass(auth_store, ready.destination)["retried"] == 1
    release_writes(auth_store, ready.folder, ready.root_id)
    assert folder_pass(auth_store, ready.destination)["cancelled"] == 1
    (row,) = rows(auth_store)
    assert row.reason == "authority_expired" and row.attempts == 1
    assert published(ready.folder, ready.path) is None


@pytest.mark.parametrize("released_again", [False, True])
def test_a_proven_publication_is_still_recorded_without_authority_and_not_rewritten(
    ready, auth_store, clock, released_again
):
    ready.request()
    crash_at(ready, auth_store, "after_link")
    inode = Path(ready.folder, ready.path).stat().st_ino
    revoke(ready, auth_store)
    if released_again:
        release_writes(auth_store, ready.folder, ready.root_id)
    reap(ready, auth_store, clock)
    assert folder_pass(auth_store, ready.destination)["filed"] == 1
    assert Path(ready.folder, ready.path).stat().st_ino == inode


@pytest.mark.parametrize("released_again", [False, True])
def test_proven_absence_without_authority_ends_the_request_instead_of_retrying(
    ready, auth_store, clock, released_again
):
    ready.request()
    crash_at(ready, auth_store, "after_stage")
    revoke(ready, auth_store)
    if released_again:
        release_writes(auth_store, ready.folder, ready.root_id)
    reap(ready, auth_store, clock)
    result = folder_pass(auth_store, ready.destination, reconcile_only=True)
    assert result["cancelled"] == 1 and result["retried"] == 0
    (row,) = rows(auth_store)
    assert row.state == "cancelled" and row.reason == "authority_expired"
    assert published(ready.folder, ready.path) is None


def test_authority_withdrawn_between_claim_and_effect_writes_nothing(
    ready, auth_store, monkeypatch
):
    ready.request()
    original = filing_worker.publish_locked

    def withdrawn(maker, candidate, fence, destination):
        revoke(ready, auth_store)
        return original(maker, candidate, fence, destination)

    monkeypatch.setattr(filing_worker, "publish_locked", withdrawn)
    assert folder_pass(auth_store, ready.destination)["cancelled"] == 1
    assert rows(auth_store)[0].reason == "authority_expired"
    nothing_written(ready)


def test_activation_that_cannot_reach_the_folder_records_nothing(ready, auth_store, monkeypatch):
    before = history(auth_store)

    def broken(self, epoch):
        raise folder_destination.Unavailable("no")

    monkeypatch.setattr(folder_destination.FolderDestination, "write_authority", broken)
    with pytest.raises(folder_destination.Unavailable):
        release_writes(auth_store, ready.folder, ready.root_id)
    assert history(auth_store) == before


def test_only_an_active_technical_admin_can_be_named_and_every_change_is_audited(ready, auth_store):
    with auth_store.begin() as db:
        plain = User(slug="synthetic-not-admin", display_name="Synthetic")
        db.add(plain)
        db.flush()
        plain = plain.id
    held = ready.destination.authority_epoch()
    with pytest.raises(folder_destination.FolderError):
        folder_authority.activate(auth_store, ready.destination, plain)
    assert ready.destination.authority_epoch() == held
    revoke(ready, auth_store)
    assert history(auth_store) == ["activated", "revoked"]
    with auth_store() as db:
        events = [
            e
            for e in db.scalars(select(AuditEvent))
            if e.event_type.startswith("admin.filing_folder")
        ]
    assert sorted(e.event_type for e in events) == [
        "admin.filing_folder_writes_activated",
        "admin.filing_folder_writes_revoked",
    ]
    assert held not in str([(e.after_json, e.metadata_json, e.entity_id) for e in events])


def test_revocation_removes_the_folder_side_even_when_the_database_step_is_refused(
    ready, auth_store
):
    with pytest.raises(folder_destination.FolderError):
        folder_authority.revoke(auth_store, ready.destination, uuid4())
    assert ready.destination.authority_epoch() is None
    ready.request()
    assert folder_pass(auth_store, ready.destination)["skipped"] == 1
    nothing_written(ready)


@pytest.mark.parametrize(
    "argv",
    [
        ["activate"],
        ["activate", "--decision", "activate_folder_writes"],
        ["activate", "--database", "DB", "--operator", "OP"],
        [
            "activate",
            "--database",
            "other",
            "--operator",
            "OP",
            "--decision",
            "activate_folder_writes",
        ],
        ["activate", "--database", "DB", "--operator", "OP", "--decision", "revoke_folder_writes"],
        ["revoke", "--database", "DB", "--operator", "OP"],
    ],
)
def test_the_command_refuses_without_the_exact_database_operator_and_decision(
    ready, auth_store, monkeypatch, capsys, argv
):
    monkeypatch.setattr(folder_authority, "SessionLocal", auth_store)
    monkeypatch.setattr(filing.settings, "postgres_db", "butler_test_synthetic")
    operator = str(technical_admin(auth_store))
    argv = [{"DB": "butler_test_synthetic", "OP": operator}.get(a, a) for a in argv]
    held, before = ready.destination.authority_epoch(), history(auth_store)
    with pytest.raises(SystemExit) as refused:
        folder_authority.main(argv)
    assert refused.value.code == 2 and "Refused" in capsys.readouterr().err
    assert ready.destination.authority_epoch() == held and history(auth_store) == before


def test_the_command_reports_activates_and_revokes_without_printing_an_epoch(
    ready, auth_store, monkeypatch, capsys
):
    monkeypatch.setattr(folder_authority, "SessionLocal", auth_store)
    monkeypatch.setattr(filing.settings, "postgres_db", "butler_test_synthetic")
    named = ["--database", "butler_test_synthetic", "--operator", str(technical_admin(auth_store))]
    folder_authority.main(["revoke", *named, "--decision", "revoke_folder_writes"])
    folder_authority.main(["status"])
    folder_authority.main(["activate", *named, "--decision", "activate_folder_writes"])
    folder_authority.main(["status"])
    out = capsys.readouterr().out.splitlines()
    assert json.loads(out[1])["writes_released"] is False
    assert json.loads(out[3])["writes_released"] is True
    assert ready.destination.authority_epoch() not in "".join(out)
