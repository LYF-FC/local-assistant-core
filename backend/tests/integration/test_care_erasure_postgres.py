"""Spec 142 on a disposable PostgreSQL: who may erase, the lock, and the compaction. Synthetic data only.

An older dump that brings an erased journal back is covered by ``scripts/test-db-restore.sh`` and
``scripts/test-containers.sh``. Not run where this was written.
"""

import io
import threading
import time
import uuid

import pytest
from sqlalchemy.exc import ProgrammingError
from test_care_journal_postgres import call, confirm, scalar, world

from app import care_erasure as erasure
from app.config import settings

pytestmark = pytest.mark.integration


@pytest.fixture
def record(tmp_path):
    path = tmp_path / "erased-journals.jsonl"
    erasure.create_record(path)
    return path


def filled(w):
    a = w.client("a")
    assert confirm(a, w.main, [{"type": "diaper"}], key="synthetic-erase-1").status_code == 201
    return a, call(a, "/export", {"journal_id": w.main}).content


def command(monkeypatch, maker, record, action, *argv, export=b""):
    class Standard:
        buffer = io.BytesIO(export)

    monkeypatch.setattr("sys.stdin", Standard)
    monkeypatch.setattr(erasure, "SessionLocal", maker)
    monkeypatch.setattr(settings, "env", "test")
    return erasure.main(["--environment", "test", action, "--record", str(record), *argv])


def test_only_the_table_owner_erases_and_the_files_are_compacted(
    fresh_database, record, monkeypatch, capsys
):
    with world(fresh_database) as w:
        a, file = filled(w)
        ids = ("--journal-id", w.main, "--confirm", w.main)
        assert command(monkeypatch, w.db.runtime, record, "erase", *ids, export=file) == 4
        assert erasure.read_record(record) == {}
        with pytest.raises(ProgrammingError), w.db.runtime.begin() as db:
            erasure.remove(db, uuid.UUID(w.main))
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1

        capsys.readouterr()
        assert command(monkeypatch, w.db.owner, record, "erase", *ids, export=file) == 0
        assert "not compacted" not in capsys.readouterr().out
        for table in sorted(erasure.TABLES - {"care_journals", "care_journal_members"}):
            assert scalar(w.db, f"SELECT count(*) FROM {table}") == 0
            assert scalar(w.db, f"SELECT pg_relation_size('{table}')") == 0
        # The other journal and its parent are still there.
        assert scalar(w.db, "SELECT count(*) FROM care_journals") == 1
        assert scalar(w.db, "SELECT count(*) FROM care_journal_members") == 1
        assert command(monkeypatch, w.db.owner, record, "check") == 0
        assert call(a, "/timeline", {"journal_id": w.main}).status_code == 403


def test_a_save_that_waits_for_the_erase_is_refused_and_leaves_nothing(fresh_database, record):
    with world(fresh_database) as w:
        a, file = filled(w)
        results = {}
        owner = w.db.owner()
        try:
            erasure.erase(owner, uuid.UUID(w.main), file, record)
            worker = threading.Thread(
                target=lambda: results.update(
                    a=confirm(a, w.main, [{"type": "diaper"}], key="synthetic-erase-2")
                )
            )
            worker.start()
            time.sleep(0.7)
            assert worker.is_alive()  # waiting for the journal lock
            owner.commit()
        finally:
            owner.close()
        worker.join(timeout=10)
        assert results["a"].status_code == 403
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 0


def test_a_save_committed_first_makes_the_older_file_incomplete(fresh_database, record):
    with world(fresh_database) as w:
        a, file = filled(w)
        late = confirm(a, w.main, [{"type": "sleep"}], key="synthetic-erase-3")
        assert late.status_code == 201
        with pytest.raises(erasure.Refused, match="complete export"), w.db.owner.begin() as db:
            erasure.erase(db, uuid.UUID(w.main), file, record)
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 2
        assert erasure.read_record(record) == {}
