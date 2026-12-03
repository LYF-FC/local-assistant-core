"""Child entry point for the spec 081 local-folder crash tests (test infrastructure only).

Runs the real ``filing_worker.process`` for one row against the real folder destination in a separate OS
process. At the requested point it announces itself and blocks; the parent then kills it with SIGKILL.
"""

import json
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import filing_worker
from app.config import settings
from app.folder_destination import FolderDestination
from app.models import FilingExecution


def rendezvous(point):
    def hook(reached):
        if reached == point:
            print(f"REACHED {reached}", flush=True)
            sys.stdin.readline()  # blocks until released; a SIGKILL ends the process here

    return hook


def main():
    args = json.loads(sys.argv[1])
    assert settings.env == "test" and settings.postgres_db.startswith("butler_test")
    settings.filing_folder_root = Path(args["root"])
    settings.filing_folder_root_id = args["root_id"]
    settings.filing_folder_allowed_sha256 = args["allowed"]
    maker = sessionmaker(bind=create_engine(args["db_url"]), expire_on_commit=False)
    destination = FolderDestination(args["root"], args["root_id"], rendezvous(args["crash_at"]))
    model = FilingExecution
    with maker() as db:
        candidate = db.execute(
            select(
                model.id,
                model.owner_id,
                model.scope_key,
                model.document_id,
                model.state,
                model.attempt_started_at,
            ).where(model.id == UUID(args["target"]))
        ).one()
    print(f"RESULT {filing_worker.process(maker, candidate, destination)}", flush=True)


if __name__ == "__main__":
    main()
