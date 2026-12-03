"""Helpers for the spec 081 local-folder tests: synthetic PDF sources, an initialised temp root, worker passes."""

import base64
import hashlib
from uuid import uuid4

from pdf_fixtures import pdf
from sqlalchemy import select
from test_documents import call, upload
from test_invoice_filing import approved
from test_invoice_review import TEXT, confirm

from app import filing, filing_worker, folder_authority, pdf_ingestion
from app.config import settings
from app.folder_destination import FolderDestination, initialize
from app.models import Scope, User, UserScope


def pdf_source(client, h, monkeypatch, tag=None):
    """A reviewed synthetic PDF source whose extraction yields the standard synthetic invoice text."""
    tag = tag or uuid4().hex
    text = TEXT + "\nSynthetic folder fixture " + tag
    raw = pdf((text,))

    def exchange(original):
        lines = text.count("\n") + 1
        return {
            "schema_version": 1,
            "source_sha256": hashlib.sha256(original).hexdigest(),
            "engine": "poppler-text-v1",
            "version": "25.03.0",
            "status": "ready",
            "pages": 1,
            "page_spans": [{"page": 1, "start_line": 1, "end_line": lines}],
            "empty_pages": [],
            "text": text,
        }

    monkeypatch.setattr(pdf_ingestion, "exchange", exchange)
    row = upload(
        client,
        h,
        filename="synthetic.pdf",
        original_base64=base64.b64encode(raw).decode(),
        ingest_key=str(uuid4()),
    ).json()
    assert row.get("id"), row
    doc = call(client, h, row, "correct").json()
    receipt = approved(client, h, doc, confirm(client, h, doc))
    return doc, receipt, receipt["review"]["data"]["filing_plan"]["relative_path"], raw


def enable_folder(monkeypatch, tmp_path, raw=None, allowed=()):
    """Initialise a dedicated synthetic root and point the settings at it."""
    folder = tmp_path / "pilot"
    folder.mkdir()
    root_id = initialize(folder)
    hashes = [hashlib.sha256(raw).hexdigest()] if raw is not None else []
    hashes += list(allowed)
    monkeypatch.setattr(settings, "filing_folder_root", folder)
    monkeypatch.setattr(settings, "filing_folder_root_id", root_id)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", ",".join(hashes))
    return folder, root_id


def technical_admin(maker):
    """A synthetic technical admin as the audit reference of an activation."""
    with maker.begin() as db:
        found = db.scalar(select(User.id).where(User.slug == "synthetic-folder-operator"))
        if found is not None:
            return found
        user = User(slug="synthetic-folder-operator", display_name="Synthetic operator")
        db.add(user)
        scope = db.scalar(select(Scope).where(Scope.key == "technical_admin"))
        if scope is None:
            scope = Scope(key="technical_admin", description="Synthetic")
            db.add(scope)
        db.flush()
        db.add(UserScope(user_id=user.id, scope_id=scope.id))
        return user.id


def release_writes(maker, folder, root_id):
    """The explicit operator step without which nothing is requested or written."""
    return folder_authority.activate(
        maker, FolderDestination(folder, root_id), technical_admin(maker)
    )


def folder_body(doc, receipt, **changes):
    return {
        "scope": doc["scope"],
        "document_id": doc["id"],
        "expected_document_revision": doc["revision"],
        "expected_review_revision": receipt["review_revision"],
        "destination": "local_folder",
        "acknowledge_local_folder": True,
        "acknowledge_exact_plan": True,
        **changes,
    }


def folder_request(client, h, doc, receipt, **changes):
    return client.post(
        "/api/v1/filing/request", headers=h, json=folder_body(doc, receipt, **changes)
    )


def folder_pass(store, destination, **options):
    return filing_worker.run_once(destination, store, **options)


def make_destination(folder, root_id, hook=None):
    return FolderDestination(folder, root_id, hook) if hook else FolderDestination(folder, root_id)


__all__ = [
    "enable_folder",
    "filing",
    "folder_body",
    "folder_pass",
    "folder_request",
    "make_destination",
    "pdf_source",
    "release_writes",
    "technical_admin",
]


class FolderWorker:
    """One real worker process handling one folder filing; same protocol as restart_support.Worker."""

    CHILD = None

    def __init__(self, db_url, folder, root_id, allowed, target, crash_at=None):
        from pathlib import Path

        self.CHILD = Path(__file__).resolve().with_name("folder_worker.py")
        self.args = {
            "db_url": db_url,
            "root": str(folder),
            "root_id": root_id,
            "allowed": allowed,
            "target": str(target),
            "crash_at": crash_at,
        }
        self.proc = None

    def start(self):
        import json
        import os
        import subprocess
        import sys
        from pathlib import Path

        env = dict(
            os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]), PYTHONUNBUFFERED="1"
        )
        self.proc = subprocess.Popen(
            [sys.executable, str(self.CHILD), json.dumps(self.args)],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        return self

    def wait_reached(self):
        for line in self.proc.stdout:
            if line.startswith("REACHED "):
                return line.split()[1]
        raise AssertionError("worker exited before its crash point: " + self.proc.stderr.read())

    def kill(self):
        import signal

        assert self.proc.poll() is None, "worker already exited"
        self.proc.send_signal(signal.SIGKILL)
        self.proc.wait()
        assert self.proc.returncode == -signal.SIGKILL

    def finish(self):
        out, err = self.proc.communicate(timeout=90)
        assert self.proc.returncode == 0, err
        (line,) = [x for x in out.splitlines() if x.startswith("RESULT ")]
        return line.split(maxsplit=1)[1].strip()

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.communicate()
