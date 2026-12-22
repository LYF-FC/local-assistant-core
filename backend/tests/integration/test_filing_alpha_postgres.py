"""Spec 114 on a disposable PostgreSQL: migration 0054, its seal, and a consented unlisted PDF filed on the runtime role.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database
``ws`` fixture: a filed row and its consent value can never be deleted, so they must not reach the shared
migrated database, whose later downgrade tests would then refuse (0054 refuses to go down while a
consent value exists; 0053 refuses while a row above 128 KiB exists).
"""

import os
import subprocess
from pathlib import Path

import pytest
from alpha_support import alpha_source, consent, sha
from folder_support import enable_folder, folder_request, release_writes
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from test_documents import call

from app import filing_worker, folder_destination
from app.config import settings
from app.models import AuditEvent, FilingExecution

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
HEAD = (
    "g121_care_journal_provisional"  # provisional gamma head (Spec 121); re-thread after beta 0056
)
PREVIOUS = "0053_pdf_upload_limits"
ALPHA = "family_alpha"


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


def folder_row(ws, identifier):
    with ws.db.owner() as db:
        row = db.get(FilingExecution, identifier)
        return {
            c: getattr(row, c)
            for c in (
                "state",
                "reason",
                "attempts",
                "folder_consent",
                "folder_sha256",
                "scrubbed_at",
            )
        }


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
def alpha(ws, monkeypatch, tmp_path):
    doc, receipt, path, raw = alpha_source(ws.client, ws.headers, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path)  # the PDF is on no list
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    release_writes(ws.db.owner, folder, root_id)

    class Alpha:
        pass

    a = Alpha()
    a.doc, a.receipt, a.path, a.raw, a.folder, a.root_id = doc, receipt, path, raw, folder, root_id
    a.destination = folder_destination.FolderDestination(folder, root_id)
    a.request = lambda **changes: folder_request(
        ws.client,
        ws.headers,
        doc,
        receipt,
        **({"alpha_consent": consent(raw, path, root_id)} | changes),
    )
    return a


def test_a_consented_unlisted_pdf_is_filed_on_the_runtime_role_and_every_refusal_leaves_no_row(
    ws, alpha
):
    assert version(ws) == HEAD
    published = Path(alpha.folder, alpha.path)
    # Negative evidence first: each refusal is a denial event and no filing row.
    wrong = consent(alpha.raw, alpha.path, alpha.root_id, source_sha256="0" * 64)
    assert alpha.request(alpha_consent=None).status_code == 422
    assert alpha.request(alpha_consent=wrong).status_code == 409
    assert alpha.request(expected_document_revision=alpha.doc["revision"] + 1).status_code == 409
    assert denied(ws, "filing.alpha_consent_required") == 1
    assert denied(ws, "filing.consent_mismatch") == 1
    with ws.db.owner() as db:
        assert db.scalar(text("SELECT count(*) FROM filing_executions")) == 0
    assert not published.exists()
    # The consented request.
    created = alpha.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    assert len(folder_row(ws, identifier)["folder_consent"]) == 64
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, identifier), alpha.destination) == "filed"
    )
    assert published.read_bytes() == alpha.raw  # identical bytes, above 128 KiB, never overwritten
    filed = folder_row(ws, identifier)
    assert filed["state"] == "filed" and filed["folder_sha256"] == sha(alpha.raw)
    # Replay is safe: the first result, no second row, no second write.
    again = alpha.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    with ws.db.owner() as db:
        assert db.scalar(text("SELECT count(*) FROM filing_executions")) == 1


def test_the_runtime_role_cannot_change_or_clear_the_consent_binding(ws, alpha):
    created = alpha.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    before = folder_row(ws, identifier)["folder_consent"]
    for value in ("'" + "0" * 64 + "'", "NULL"):
        with (
            pytest.raises(DBAPIError, match="Filing consent binding is sealed"),
            ws.db.runtime.begin() as db,
        ):
            db.execute(
                text(
                    f"UPDATE filing_executions SET folder_consent={value}, revision=revision+1 "
                    "WHERE id=CAST(:id AS uuid)"
                ),
                {"id": identifier},
            )
    assert folder_row(ws, identifier)["folder_consent"] == before
    # The CHECK: a consent value needs the folder destination and exactly 64 characters.
    with (
        pytest.raises(IntegrityError, match="ck_filing_consent"),
        ws.db.owner_engine.begin() as connection,
    ):
        connection.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
        connection.execute(
            text("UPDATE filing_executions SET folder_consent='short' WHERE id=CAST(:id AS uuid)"),
            {"id": identifier},
        )


def test_a_pilot_request_queued_before_a_mode_change_is_withdrawn_not_widened(
    ws, alpha, monkeypatch
):
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(alpha.raw))
    created = alpha.request(alpha_consent=None)
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    assert folder_row(ws, identifier)["folder_consent"] is None
    monkeypatch.setattr(settings, "filing_folder_mode", ALPHA)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", "")
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), alpha.destination)
    assert outcome == "cancelled"
    assert folder_row(ws, identifier)["reason"] == "plan_changed"
    assert not Path(alpha.folder, alpha.path).exists()


def test_an_alpha_request_is_withdrawn_when_the_mode_goes_back(ws, alpha, monkeypatch):
    created = alpha.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(alpha.raw))
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), alpha.destination)
    assert outcome == "cancelled"
    assert not Path(alpha.folder, alpha.path).exists()


def test_a_revoked_then_reactivated_root_never_revives_an_older_alpha_request(ws, alpha):
    from folder_support import technical_admin

    from app import folder_authority

    created = alpha.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    folder_authority.revoke(ws.db.owner, alpha.destination, technical_admin(ws.db.owner))
    release_writes(ws.db.owner, alpha.folder, alpha.root_id)
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), alpha.destination)
    assert outcome == "cancelled" and folder_row(ws, identifier)["reason"] == "authority_expired"
    assert not Path(alpha.folder, alpha.path).exists()


def test_the_migration_round_trip_refuses_while_a_consent_exists_and_keeps_old_rows(ws, alpha):
    created = alpha.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    assert (
        filing_worker.process(ws.db.runtime, pending(ws, identifier), alpha.destination) == "filed"
    )
    with ws.db.owner() as db:
        audit_before = db.scalar(text("SELECT count(*) FROM audit_events"))
    refused = alembic(ws, "downgrade", PREVIOUS)
    assert refused.returncode != 0
    assert "Refusing to downgrade: family-alpha" in refused.stdout + refused.stderr
    assert version(ws) == HEAD
    assert folder_row(ws, identifier)["folder_consent"] is not None
    with ws.db.owner() as db:
        assert db.scalar(text("SELECT count(*) FROM audit_events")) == audit_before
    # Forgetting the source scrubs the value (the one permitted clear) and keeps the filed copy.
    forgotten = call(
        ws.client, ws.headers, call(ws.client, ws.headers, alpha.doc, "read").json(), "forget"
    )
    assert forgotten.status_code == 200
    scrubbed = folder_row(ws, identifier)
    assert scrubbed["folder_consent"] is None and scrubbed["scrubbed_at"] is not None
    assert Path(alpha.folder, alpha.path).read_bytes() == alpha.raw
    # With no consent value left, the downgrade of this migration alone goes through.
    down = alembic(ws, "downgrade", PREVIOUS)
    assert down.returncode == 0, down.stdout + down.stderr
    assert version(ws) == PREVIOUS
    with ws.db.owner_engine.connect() as connection:
        assert not connection.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns WHERE table_name='filing_executions' "
                "AND column_name='folder_consent'"
            )
        )
        assert "folder_consent" not in connection.scalar(
            text("SELECT prosrc FROM pg_proc WHERE proname='butler_filing_folder_binding'")
        )
    up = alembic(ws, "upgrade", "head")
    assert up.returncode == 0, up.stdout + up.stderr
    checked = alembic(ws, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert version(ws) == HEAD
    with ws.db.owner_engine.connect() as connection:
        assert "folder_consent" in connection.scalar(
            text("SELECT prosrc FROM pg_proc WHERE proname='butler_filing_folder_binding'")
        )
        for table in ("filing_executions",):
            for privilege in ("DELETE", "TRUNCATE"):
                assert not connection.scalar(
                    text("SELECT has_table_privilege('butler_runtime', :t, :p)"),
                    {"t": table, "p": privilege},
                )
