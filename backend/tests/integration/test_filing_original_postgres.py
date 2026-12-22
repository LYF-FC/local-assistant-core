"""Spec 119 on a disposable PostgreSQL: migration 0055, its seal, and a restricted original filed on the runtime role.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database ``ws``
fixture: a filing row, its consent value and its audit trail can never be deleted, so they must not reach the
shared migrated database, whose later downgrade tests would then refuse (0055 and 0054 refuse to go down while
such a row exists).
"""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD
from folder_support import enable_folder, pdf_source, release_writes, technical_admin
from original_support import (
    original_path_of,
    original_request,
    restricted_source,
    sha,
)
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_documents import call

from app import filing, filing_worker, folder_authority, folder_destination
from app.config import settings
from app.manage import provision
from app.models import AuditEvent, FilingExecution

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
HEAD = (
    "g121_care_journal_provisional"  # provisional gamma head (Spec 121); re-thread after beta 0056
)
PREVIOUS = "0054_filing_alpha_consent"
ALPHA = "family_alpha"
SEAL = "Filing requires a current approved plan"


def alembic(ws, *args):
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "BUTLER_POSTGRES_DB": ws.db.name},
        capture_output=True,
        text=True,
        check=False,
    )


def version(ws):
    with ws.db.owner_engine.connect() as connection:
        return connection.scalar(text("SELECT version_num FROM alembic_version"))


def pending(ws, identifier):
    with ws.db.owner() as db:
        return db.execute(
            select(
                FilingExecution.id,
                FilingExecution.owner_id,
                FilingExecution.scope_key,
                FilingExecution.document_id,
                FilingExecution.state,
                FilingExecution.attempt_started_at,
            ).where(FilingExecution.id == identifier)
        ).one()


def row_of(ws, identifier):
    with ws.db.owner() as db:
        row = db.get(FilingExecution, identifier)
        return {
            c: getattr(row, c)
            for c in (
                "state",
                "reason",
                "attempts",
                "plan_revision",
                "folder_consent",
                "folder_epoch",
                "folder_sha256",
                "scrubbed_at",
            )
        }


def count(ws, sql="SELECT count(*) FROM filing_executions"):
    with ws.db.owner() as db:
        return db.scalar(text(sql))


def denied(ws, event):
    with ws.db.owner() as db:
        return len(
            list(
                db.scalars(
                    select(AuditEvent).where(
                        AuditEvent.event_type == event, AuditEvent.result_status == "denied"
                    )
                )
            )
        )


@pytest.fixture
def original(ws, monkeypatch, tmp_path):
    doc, raw = restricted_source(ws.client, ws.headers, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path)  # the PDF is on no list
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    release_writes(ws.db.owner, folder, root_id)

    class Original:
        pass

    o = Original()
    o.doc, o.raw, o.folder, o.root_id = doc, raw, folder, root_id
    o.path = original_path_of(doc)
    o.published = Path(folder, o.path)
    o.destination = folder_destination.FolderDestination(folder, root_id)
    o.key = filing.destination_key(doc["scope"], o.path)
    o.request = lambda consent_changes=None, **changes: original_request(
        ws.client, ws.headers, doc, raw, root_id, consent_changes, **changes
    )

    def digest(request_revision=1, **changes):
        values = {
            "owner_id": ws.uid,
            "scope": doc["scope"],
            "document_id": doc["id"],
            "source_revision": doc["revision"],
            "request_revision": request_revision,
            "sha256": sha(raw),
            "size": len(raw),
            "key": o.key,
            "root_id": root_id,
        }
        return filing.opaque_digest(**(values | changes))

    o.digest = digest
    return o


INSERT = text(
    """
INSERT INTO filing_executions (id, document_id, owner_id, scope_key, plan_revision, source_revision,
  destination_key, destination, folder_root_id, folder_epoch, folder_consent, revision, state, attempts,
  next_attempt_at, created_at, updated_at)
VALUES (CAST(:id AS uuid), CAST(:doc AS uuid), CAST(:owner AS uuid), CAST(:scope AS varchar),
  CAST(:plan AS integer), CAST(:rev AS integer), CAST(:key AS varchar), CAST(:dest AS varchar), CAST(:root AS varchar),
  CASE WHEN CAST(:dest AS varchar) = 'local_folder' THEN public.butler_folder_epoch() END,
  CAST(:consent AS varchar), 1, 'pending', 0, CAST(:now AS timestamptz), CAST(:now AS timestamptz),
  CAST(:now AS timestamptz))
"""
)


def values(ws, o, **changes):
    return {
        "id": str(uuid4()),
        "doc": o.doc["id"],
        "owner": str(ws.uid),
        "scope": o.doc["scope"],
        "plan": 1,
        "rev": o.doc["revision"],
        "key": o.key,
        "dest": "local_folder",
        "root": o.root_id,
        "consent": o.digest(),
        "now": datetime.now(UTC),
    } | changes


def runtime_insert(ws, **params):
    with ws.db.runtime.begin() as db:
        db.execute(INSERT, params)


# ----------------------------------------------------------------------------- the journey
def test_a_restricted_original_is_filed_on_the_runtime_role_and_every_refusal_leaves_no_row(
    ws, original
):
    assert version(ws) == HEAD
    # Negative evidence first: each refusal is a denial event and no filing row.
    assert original.request({"source_sha256": "0" * 64}).status_code == 409
    assert (
        original.request(expected_document_revision=original.doc["revision"] + 1).status_code == 409
    )
    assert original.request({"folder_root_id": str(uuid4())}).status_code == 409
    assert denied(ws, "filing.consent_mismatch") == 2
    assert denied(ws, "filing.source_changed") == 1
    assert count(ws) == 0 and not original.published.exists()
    created = original.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    row = row_of(ws, identifier)
    assert (
        row["plan_revision"] == 1
        and len(row["folder_consent"]) == 64
        and len(row["folder_epoch"]) == 64
    )
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), original.destination)
    assert outcome == "filed"
    assert (
        original.published.read_bytes() == original.raw
    )  # identical bytes, restrictions untouched
    assert row_of(ws, identifier)["state"] == "filed"
    # Replay: the first result, no second row, no second write.
    again = original.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert count(ws) == 1
    # No text or draft was ever produced for the document.
    with ws.db.owner() as db:
        assert (
            db.scalar(
                text("SELECT content_text FROM document_records WHERE id = CAST(:d AS uuid)"),
                {"d": original.doc["id"]},
            )
            == ""
        )


def test_a_copy_without_the_unchanged_digest_or_with_the_invoice_record_is_never_written(
    ws, original
):
    """Cross-purpose replay: a row the seal admits for this source but whose record is not the original one."""
    row = values(
        ws,
        original,
        consent=filing.consent_digest(
            owner_id=ws.uid,
            scope=original.doc["scope"],
            document_id=original.doc["id"],
            source_revision=original.doc["revision"],
            plan_revision=1,
            sha256=sha(original.raw),
            size=len(original.raw),
            key=original.key,
            root_id=original.root_id,
        ),
    )
    runtime_insert(ws, **row)  # the seal checks the source and path, not the digest
    outcome = filing_worker.process(ws.db.runtime, pending(ws, row["id"]), original.destination)
    assert outcome == "cancelled"
    assert (
        row_of(ws, row["id"])["reason"] == "plan_changed" and row_of(ws, row["id"])["attempts"] == 0
    )
    assert not original.published.exists()


# ------------------------------------------------------------------- the seal on the runtime role
def test_the_seal_admits_exactly_the_original_rule_and_refuses_everything_else(
    ws, original, monkeypatch
):
    other = original
    # A second, unrestricted and reviewed invoice PDF of the same owner: never admitted by the new rule.
    invoice_doc, _receipt, _path, _raw = pdf_source(ws.client, ws.headers, monkeypatch)
    refusals = {
        "an unrestricted document": {
            "doc": invoice_doc["id"],
            "rev": invoice_doc["revision"],
            "key": filing.destination_key(
                invoice_doc["scope"], f"invoices/originals/{invoice_doc['id']}.pdf"
            ),
        },
        "the wrong scope": {
            "scope": "member_a_private",
            "key": filing.destination_key("member_a_private", other.path),
        },
        "the wrong revision": {"rev": other.doc["revision"] + 1},
        "the wrong path": {
            "key": filing.destination_key(other.doc["scope"], "invoices/originals/elsewhere.pdf")
        },
        "another document's path": {
            "key": filing.destination_key(other.doc["scope"], f"invoices/originals/{uuid4()}.pdf")
        },
        "no consent value": {"consent": None},
        "the simulated destination": {"dest": "synthetic", "root": None, "consent": None},
    }
    for name, change in refusals.items():
        with pytest.raises(DBAPIError, match=SEAL):
            runtime_insert(ws, **values(ws, other, **change))
        assert count(ws) == 0, name
    # The wrong owner: another real user inserting a row for this document.
    with ws.db.owner.begin() as db:
        stranger = provision(
            db,
            "synthetic-stranger-" + uuid4().hex,
            "Synthetic",
            SYNTHETIC_PASSWORD,
            {"household_shared"},
        )
        stranger_id = stranger.id
    with pytest.raises(DBAPIError, match=SEAL):
        runtime_insert(ws, **values(ws, other, owner=str(stranger_id)))
    assert count(ws) == 0
    # Exactly the original rule is admitted, once, on the runtime role.
    runtime_insert(ws, **values(ws, other))
    assert count(ws) == 1


def test_the_database_cannot_hold_a_reviewed_invoice_review_for_a_restricted_original(ws, original):
    """The invoice seal refuses a review of an unreviewed source, so the original rule's "no reviewed review"
    clause is defence in depth: the combination cannot be written even by the owner role."""
    now = datetime.now(UTC)
    with (
        pytest.raises(DBAPIError, match="Invalid current invoice payload|Invoice must start draft"),
        ws.db.owner.begin() as db,
    ):
        db.execute(
            text(
                "INSERT INTO invoice_reviews (document_id, owner_id, scope_key, state, revision, source_revision, "
                "data, issuer_key, number_key, created_at, updated_at) VALUES (CAST(:d AS uuid), CAST(:o AS uuid), "
                ":s, 'reviewed', 1, :r, '{}', 'synthetic', 'synthetic', :n, :n)"
            ),
            {
                "d": original.doc["id"],
                "o": str(ws.uid),
                "s": original.doc["scope"],
                "r": original.doc["revision"],
                "n": now,
            },
        )
    assert count(ws, "SELECT count(*) FROM invoice_reviews") == 0
    runtime_insert(ws, **values(ws, original))  # and the original rule still admits the request
    assert count(ws) == 1


def test_the_runtime_role_cannot_change_the_destination_the_purpose_or_delete_the_row(ws, original):
    created = original.request()
    identifier = created.json()["filing"]["id"]
    for column, value, message in (
        ("destination_key", "'" + "0" * 64 + "'", "Filing destination is sealed"),
        ("folder_consent", "'" + "0" * 64 + "'", "Filing consent binding is sealed"),
        ("plan_revision", "2", "Filing identity or revision is sealed"),
    ):
        with pytest.raises(DBAPIError, match=message), ws.db.runtime.begin() as db:
            db.execute(
                text(
                    f"UPDATE filing_executions SET {column}={value}, revision=revision+1 WHERE id=CAST(:id AS uuid)"
                ),
                {"id": identifier},
            )
    for statement in ("DELETE FROM filing_executions", "TRUNCATE filing_executions"):
        with pytest.raises(DBAPIError), ws.db.runtime.begin() as db:
            db.execute(text(statement))
    assert count(ws) == 1 and row_of(ws, identifier)["state"] == "pending"


# ------------------------------------------------------------- stale, revoked and restored authority
def test_a_revoked_then_reactivated_root_never_revives_a_request_and_a_fresh_one_files(
    ws, original
):
    created = original.request()
    first = created.json()["filing"]["id"]
    folder_authority.revoke(ws.db.owner, original.destination, technical_admin(ws.db.owner))
    release_writes(ws.db.owner, original.folder, original.root_id)
    outcome = filing_worker.process(ws.db.runtime, pending(ws, first), original.destination)
    assert outcome == "cancelled" and row_of(ws, first)["reason"] == "authority_expired"
    assert not original.published.exists()
    fresh = original.request()
    assert fresh.status_code == 201, fresh.json()
    second = fresh.json()["filing"]["id"]
    assert second != first and row_of(ws, second)["plan_revision"] == 2
    assert row_of(ws, second)["folder_epoch"] != row_of(ws, first)["folder_epoch"]
    assert row_of(ws, second)["folder_consent"] != row_of(ws, first)["folder_consent"]
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, second), original.destination) == "filed"
    )
    assert (
        row_of(ws, first)["state"] == "cancelled"
        and original.published.read_bytes() == original.raw
    )


def test_a_request_carried_over_by_a_restore_never_writes(ws, original):
    created = original.request()
    identifier = created.json()["filing"]["id"]
    # What a restore leaves behind: the request row exists, bound to an authority that is not the current one.
    with ws.db.owner_engine.begin() as connection:
        connection.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
        connection.execute(
            text("UPDATE filing_executions SET folder_epoch=:e WHERE id=CAST(:id AS uuid)"),
            {"e": "f" * 64, "id": identifier},
        )
        connection.execute(text("ALTER TABLE filing_executions ENABLE TRIGGER USER"))
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), original.destination)
    assert outcome == "cancelled" and row_of(ws, identifier)["reason"] == "authority_expired"
    assert not original.published.exists()


def test_wrong_root_and_collision_and_retry_after_an_unknown_outcome(
    ws, original, monkeypatch, tmp_path
):
    created = original.request()
    identifier = created.json()["filing"]["id"]
    # A root the consent did not name is never written.
    other = tmp_path / "other-root"
    other.mkdir()
    other_id = folder_destination.initialize(other)
    other_destination = folder_destination.FolderDestination(other, other_id)
    monkeypatch.setattr(settings, "filing_folder_root", other)
    monkeypatch.setattr(settings, "filing_folder_root_id", other_id)
    release_writes(ws.db.owner, other, other_id)
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, identifier), other_destination)
        == "cancelled"
    )
    assert not Path(other, original.path).exists()
    # A fresh request on the right root meets a foreign file at the name: a collision, never replaced.
    monkeypatch.setattr(settings, "filing_folder_root", original.folder)
    monkeypatch.setattr(settings, "filing_folder_root_id", original.root_id)
    release_writes(ws.db.owner, original.folder, original.root_id)
    fresh = original.request()
    assert fresh.status_code == 201, fresh.json()
    foreign = Path(original.folder, original.path)
    foreign.parent.mkdir(parents=True, exist_ok=True)
    foreign.write_bytes(original.raw)
    second = fresh.json()["filing"]["id"]
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, second), original.destination) == "failed"
    )
    assert row_of(ws, second)["reason"] == "collision" and foreign.read_bytes() == original.raw
    # Retry: a third fresh request after the failure is its own row; the old ones stay ended.
    foreign.unlink()
    third = original.request()
    assert (
        third.status_code == 201 and row_of(ws, third.json()["filing"]["id"])["plan_revision"] == 3
    )
    assert (
        original.request().json()["replayed"] is True
    )  # the pending one is replayed, not duplicated
    assert count(ws) == 3
    assert (
        filing_worker.process(
            ws.db.runtime, pending(ws, third.json()["filing"]["id"]), original.destination
        )
        == "filed"
    )
    assert (
        row_of(ws, identifier)["state"] == "cancelled" and row_of(ws, second)["state"] == "failed"
    )


# ------------------------------------------------------------------------------------ migration
def test_the_migration_round_trip_refuses_while_an_original_request_exists(ws, original):
    created = original.request()
    identifier = created.json()["filing"]["id"]
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, identifier), original.destination)
        == "filed"
    )
    audit_before = count(ws, "SELECT count(*) FROM audit_events")
    refused = alembic(ws, "downgrade", PREVIOUS)
    assert refused.returncode != 0
    assert "Refusing to downgrade: original-filing" in refused.stdout + refused.stderr
    assert version(ws) == HEAD and row_of(ws, identifier)["state"] == "filed"
    assert count(ws, "SELECT count(*) FROM audit_events") == audit_before
    # Forgetting the source scrubs the request (key and consent cleared) and keeps the filed copy.
    read = call(ws.client, ws.headers, original.doc, "read").json()
    assert call(ws.client, ws.headers, read, "forget").status_code == 200
    scrubbed = row_of(ws, identifier)
    assert scrubbed["folder_consent"] is None and scrubbed["scrubbed_at"] is not None
    assert original.published.read_bytes() == original.raw
    down = alembic(ws, "downgrade", PREVIOUS)
    assert down.returncode == 0, down.stdout + down.stderr
    assert version(ws) == PREVIOUS
    with ws.db.owner_engine.connect() as connection:
        assert "invoices/originals" not in connection.scalar(
            text("SELECT prosrc FROM pg_proc WHERE proname='butler_seal_filing'")
        )
    up = alembic(ws, "upgrade", "head")
    assert up.returncode == 0, up.stdout + up.stderr
    checked = alembic(ws, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert version(ws) == HEAD
    with ws.db.owner_engine.connect() as connection:
        assert "invoices/originals" in connection.scalar(
            text("SELECT prosrc FROM pg_proc WHERE proname='butler_seal_filing'")
        )


def test_the_migration_adds_no_grant_and_no_object(ws):
    with ws.db.owner_engine.connect() as connection:
        for privilege in ("SELECT", "INSERT", "UPDATE"):
            assert connection.scalar(
                text("SELECT has_table_privilege('butler_runtime', 'filing_executions', :p)"),
                {"p": privilege},
            )
        for privilege in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
            assert not connection.scalar(
                text("SELECT has_table_privilege('butler_runtime', 'filing_executions', :p)"),
                {"p": privilege},
            )
        # The seal function is still the trigger's, still not a SECURITY DEFINER, and still runs with a fixed search path.
        definer, config = connection.execute(
            text("SELECT prosecdef, proconfig FROM pg_proc WHERE proname='butler_seal_filing'")
        ).one()
        assert definer is False and config == ["search_path=pg_catalog"]
        assert not connection.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns WHERE table_name='filing_executions' AND column_name ILIKE '%opaque%'"
            )
        )
