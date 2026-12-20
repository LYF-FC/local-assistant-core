"""Spec 117 on a disposable PostgreSQL: the family environment files an unlisted PDF on the restricted runtime role.

WRITTEN, NOT RUN where this was authored (no PostgreSQL there). Every test uses the fresh-database ``ws``
fixture: a filed row with its consent value and an audit row can never be deleted, so none may reach the
shared migrated database, whose later downgrade tests would then refuse.
"""

from pathlib import Path

import pytest
from alpha_support import alpha_source, consent, sha
from folder_support import enable_folder, folder_request, release_writes, technical_admin
from sqlalchemy import select, text

from app import family_profile, filing, filing_worker, folder_authority, folder_destination
from app.config import settings
from app.models import AuditEvent, FilingExecution

pytestmark = pytest.mark.integration

FAMILY = "family_alpha"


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


def row_state(ws, identifier):
    with ws.db.owner() as db:
        row = db.get(FilingExecution, identifier)
        return row.state, row.reason, row.attempts


def count(ws, table):
    with ws.db.owner() as db:
        return db.scalar(text(f"SELECT count(*) FROM {table}"))


@pytest.fixture
def family(ws, monkeypatch, tmp_path):
    doc, receipt, path, raw = alpha_source(ws.client, ws.headers, monkeypatch)
    folder, root_id = enable_folder(monkeypatch, tmp_path)  # the PDF is on no list
    monkeypatch.setattr(settings, "filing_folder_mode", FAMILY)
    release_writes(
        ws.db.owner, folder, root_id
    )  # activation under the dev/test environment of the fixture
    monkeypatch.setattr(
        settings, "env", FAMILY
    )  # from here on the process is the family installation
    monkeypatch.setattr(settings, "postgres_user", "butler_runtime")

    class Family:
        pass

    f = Family()
    f.doc, f.receipt, f.path, f.raw, f.folder, f.root_id = doc, receipt, path, raw, folder, root_id
    f.destination = folder_destination.FolderDestination(folder, root_id)
    f.request = lambda **changes: folder_request(
        ws.client,
        ws.headers,
        doc,
        receipt,
        **({"alpha_consent": consent(raw, path, root_id)} | changes),
    )
    return f


def test_the_family_environment_files_an_unlisted_pdf_once_on_the_runtime_role(ws, family):
    assert family_profile.folder_environment_ok() and filing.folder_advertised()
    published = Path(family.folder, family.path)
    # Negative evidence first: each refusal is a denial and no filing row, nothing on disk.
    assert family.request(alpha_consent=None).status_code == 422
    wrong_root = consent(
        family.raw, family.path, family.root_id, folder_root_id=str(family.root_id)[::-1]
    )
    assert family.request(alpha_consent=wrong_root).status_code == 409
    assert count(ws, "filing_executions") == 0 and not published.exists()
    created = family.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), family.destination)
    assert outcome == "filed"
    assert published.read_bytes() == family.raw  # byte equality, never overwritten
    again = family.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert count(ws, "filing_executions") == 1
    with ws.db.owner() as db:
        environments = {e.environment for e in db.scalars(select(AuditEvent))}
    assert FAMILY in environments
    assert row_state(ws, identifier)[0] == "filed" and sha(published.read_bytes()) == sha(
        family.raw
    )


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("filing_folder_mode", "pilot"),
        ("filing_folder_root_id", None),
        ("filing_folder_allowed_sha256", "ab" * 32),
        ("env", "production"),
        ("env", "staging"),
    ],
)
def test_a_closed_profile_files_nothing_and_withdraws_queued_work(
    ws, family, monkeypatch, setting, value
):
    created = family.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    monkeypatch.setattr(settings, setting, value)
    assert family.request().status_code in {
        200,
        422,
    }  # replay or a closed refusal; never a second row
    assert count(ws, "filing_executions") == 1
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), family.destination)
    assert outcome == "cancelled"
    assert not Path(family.folder, family.path).exists()


def test_revocation_and_an_older_epoch_cannot_publish_on_the_family_environment(ws, family):
    created = family.request()
    assert created.status_code == 201, created.json()
    identifier = created.json()["filing"]["id"]
    folder_authority.revoke(ws.db.owner, family.destination, technical_admin(ws.db.owner))
    release_writes(ws.db.owner, family.folder, family.root_id)
    outcome = filing_worker.process(ws.db.runtime, pending(ws, identifier), family.destination)
    assert outcome == "cancelled" and row_state(ws, identifier)[1] == "authority_expired"
    assert not Path(family.folder, family.path).exists()
    assert count(ws, "filing_executions") == 1


def test_the_synthetic_destination_is_closed_for_the_family_environment(ws, family):
    refused = ws.client.post(
        "/api/v1/filing/request",
        headers=ws.headers,
        json={
            "scope": family.doc["scope"],
            "document_id": family.doc["id"],
            "expected_document_revision": family.doc["revision"],
            "expected_review_revision": family.receipt["review_revision"],
            "destination": "synthetic",
            "acknowledge_synthetic_destination": True,
            "acknowledge_exact_plan": True,
        },
    )
    assert refused.status_code == 422
    assert count(ws, "filing_executions") == 0
