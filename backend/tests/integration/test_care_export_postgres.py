"""Spec 121 S1 (parent-only export) on a disposable PostgreSQL 17.

Written without a local PostgreSQL: **not run by its author**. It must run on hosted CI or a disposable
stack before anyone relies on it. Like the other care PostgreSQL tests, each test uses its own fresh
database from the ``fresh_database`` fixture: a confirmed entry or receipt can never be deleted by the
application role, so none may be created in the shared migrated database (it would block the downgrade
tests that follow). Synthetic data only.
"""

import hashlib
import json
import threading
import time
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from test_care_journal_postgres import call, confirm, scalar, world

from app import care_provisioning as ops
from app.models import User

pytestmark = pytest.mark.integration


def export(client, journal):
    return call(client, "/export", {"journal_id": journal})


def test_export_on_postgresql_is_deterministic_and_the_runtime_role_still_cannot_delete(
    fresh_database,
):
    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        entry = confirm(a, w.main, [{"type": "diaper"}], key="synthetic-pg-export-1")
        assert entry.status_code == 201
        first, second = export(a, w.main), export(b, w.main)
        assert first.status_code == 200 and first.content == second.content
        document = json.loads(first.content)
        assert [e["id"] for e in document["entries"]] == [entry.json()["entries"][0]["id"]]
        assert (
            scalar(
                w.db,
                "SELECT count(*) FROM audit_events WHERE event_type='care.journal_exported'",
            )
            == 2
        )
        digest = scalar(
            w.db,
            "SELECT metadata_json->>'export_sha256' FROM audit_events "
            "WHERE event_type='care.journal_exported' ORDER BY occurred_at LIMIT 1",
        )
        assert digest == hashlib.sha256(first.content).hexdigest()
        # Export is a read: no row was added and the runtime role gained no delete.
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1
        with pytest.raises(ProgrammingError), w.db.runtime.begin() as db:
            db.execute(text("DELETE FROM care_entries"))
        for slug in ("household", "admin", "x"):
            assert export(w.client(slug), w.main).status_code == 403


def test_a_revocation_committed_first_wins_over_a_waiting_export(fresh_database):
    with world(fresh_database) as w:
        r = w.client("r")
        assert confirm(r, w.main, [{"type": "diaper"}]).status_code == 201
        assert export(r, w.main).status_code == 200
        results = {}
        owner = w.db.owner()
        try:
            ops.revoke_member(
                owner, uuid.UUID(w.main), owner.get(User, w.ids["r"])
            )  # holds the lock, uncommitted
            worker = threading.Thread(target=lambda: results.update(r=export(r, w.main)))
            worker.start()
            time.sleep(0.7)
            assert worker.is_alive()  # waiting for the journal lock, not yet decided
            owner.commit()
        finally:
            owner.close()
        worker.join(timeout=10)
        assert results["r"].status_code == 403
        assert results["r"].json() == {"detail": "Access denied"}
        assert "content-disposition" not in results["r"].headers
        assert export(r, w.main).status_code == 403
        assert (
            scalar(
                w.db,
                "SELECT count(*) FROM audit_events WHERE event_type='care.journal_exported'",
            )
            == 1
        )
