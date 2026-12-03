"""Synthetic data and checks for the spec 081 folder write-authority restore drill.

Used only by scripts/test-folder-restore-authority.sh on disposable databases. Requests are made through the
real API; the folder worker and the authority command run as their own processes from the shell script.
"""

import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]

import pytest  # noqa: E402
from conftest import RUNTIME_PASSWORD, SYNTHETIC_PASSWORD, client_for  # noqa: E402
from folder_support import folder_request, pdf_source  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from test_documents import call as document_call  # noqa: E402
from test_invoice_filing import approved  # noqa: E402

from app import filing, filing_worker, folder_destination, identity  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.manage import provision  # noqa: E402
from app.models import FilingExecution, User  # noqa: E402
from app.runtime_role import ROLE  # noqa: E402

assert settings.env == "test" and settings.postgres_db.startswith("butler_test_folder")
assert settings.postgres_user == "postgres"
phase, STATE = sys.argv[1], Path(sys.argv[2])
ROOT = Path(os.environ["BUTLER_FILING_FOLDER_ROOT"])


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {"cases": {}}


def save(state):
    STATE.write_text(json.dumps(state))


def runtime():
    url = make_url(settings.database_url).set(username=ROLE, password=RUNTIME_PASSWORD)
    return sessionmaker(bind=create_engine(url), expire_on_commit=False)


def new_owner():
    slug = "synthetic-folder-" + uuid4().hex
    with SessionLocal.begin() as db:
        provision(db, slug, "Synthetic folder owner", SYNTHETIC_PASSWORD, {"household_shared"})
    return slug


class Owner:
    def __init__(self, slug):
        self.slug = slug

    def __enter__(self):
        self.manager = client_for(runtime())
        self.client = self.manager.__enter__()
        response = self.client.post(
            "/api/v1/auth/login", json={"slug": self.slug, "password": SYNTHETIC_PASSWORD}
        )
        assert response.status_code == 200, response.text
        self.headers = {"X-CSRF-Token": response.json()["csrf_token"]}
        return self

    def __exit__(self, *error):
        return self.manager.__exit__(*error)


def make_case(slug):
    """One reviewed synthetic PDF with an approved plan and a pending folder request."""
    patch = pytest.MonkeyPatch()
    try:
        with Owner(slug) as owner:
            doc, receipt, path, raw = pdf_source(owner.client, owner.headers, patch)
            digest = __import__("hashlib").sha256(raw).hexdigest()
            settings.filing_folder_allowed_sha256 = ",".join(
                filter(None, [settings.filing_folder_allowed_sha256, digest])
            )
            made = folder_request(owner.client, owner.headers, doc, receipt)
            assert made.status_code == 201, made.text
    finally:
        patch.undo()
    return {
        "owner": slug,
        "doc": doc,
        "receipt": receipt,
        "path": path,
        "sha256": digest,
        "id": made.json()["filing"]["id"],
    }


def row_of(identifier):
    with SessionLocal() as db:
        return db.get(FilingExecution, identifier)


def exported():
    """Every regular file below invoices/ in the pilot folder."""
    return sorted(str(p.relative_to(ROOT)) for p in ROOT.glob("invoices/**/*") if p.is_file())


def proofs():
    return sorted(p.name for p in (ROOT / ".evidence").iterdir())


def expect(names, state, reason=None):
    cases = load()["cases"]
    for name in names:
        row = row_of(cases[name]["id"])
        assert (row.state, row.attempts, row.folder_proof) == (state, 0, None), (name, row.state)
        assert reason is None or row.reason == reason, (name, row.reason)


HELD = ("cancelled", "forgotten", "disabled")


def main():
    state = load()
    if phase == "seed":
        owner, other = new_owner(), new_owner()
        for name, slug in (("cancelled", owner), ("forgotten", owner), ("disabled", other)):
            state["cases"][name] = make_case(slug)
        save(state)
        expect(HELD, "pending")
        assert exported() == [] and proofs() == []
    elif phase == "allowlist":
        print(",".join(case["sha256"] for case in state["cases"].values()))
    elif phase == "operator":
        slug = "synthetic-folder-operator-" + uuid4().hex
        with SessionLocal.begin() as db:
            user = provision(
                db, slug, "Synthetic operator", SYNTHETIC_PASSWORD, {"technical_admin"}
            )
            db.flush()
            print(user.id)
    elif phase == "withdraw":
        # Authority withdrawn on the live database only, after the backup was taken.
        cases = state["cases"]
        with Owner(cases["cancelled"]["owner"]) as owner:
            row = row_of(cases["cancelled"]["id"])
            done = owner.client.post(
                "/api/v1/filing/cancel",
                headers=owner.headers,
                json={
                    "scope": row.scope_key,
                    "execution_id": str(row.id),
                    "expected_revision": row.revision,
                },
            )
            assert done.status_code == 200, done.text
            gone = document_call(owner.client, owner.headers, cases["forgotten"]["doc"], "forget")
            assert gone.status_code == 200, gone.text
        with SessionLocal.begin() as db:
            db.scalar(select(User).where(User.slug == cases["disabled"]["owner"])).is_active = False
        expect(("cancelled", "forgotten"), "cancelled")
        expect(("disabled",), "pending")  # the live worker ends it when it next sees it
    elif phase == "withdrawn":
        expect(HELD, "cancelled")
        assert exported() == [] and proofs() == []
    elif phase == "restored":
        # The older backup is back: every request is pending again and nothing was or may be written.
        expect(HELD, "pending")
        assert exported() == [] and proofs() == [], (exported(), proofs())
    elif phase == "observe":
        print(json.dumps({"exports": len(exported()), "proofs": len(proofs())}))
    elif phase == "released":
        expect(HELD, "cancelled", "authority_expired")
        assert exported() == [] and proofs() == []
    elif phase == "fresh":
        # A new exact authorization: the surviving plan is approved again and requested again.
        case = state["cases"]["cancelled"]
        patch = pytest.MonkeyPatch()
        try:
            with Owner(case["owner"]) as owner:
                receipt = approved(owner.client, owner.headers, case["doc"], case["receipt"])
                made = folder_request(
                    owner.client,
                    owner.headers,
                    case["doc"],
                    case["receipt"],
                    expected_review_revision=receipt["review_revision"],
                )
                assert made.status_code == 201, made.text
        finally:
            patch.undo()
        state["fresh"] = made.json()["filing"]["id"]
        save(state)
    elif phase == "filed":
        row = row_of(state["fresh"])
        case = state["cases"]["cancelled"]
        assert row.state == "filed" and exported() == [case["path"]]
        data = (ROOT / case["path"]).read_bytes()
        assert __import__("hashlib").sha256(data).hexdigest() == case["sha256"]
    elif phase == "publish-unrecorded":
        # One more request whose worker dies after the link, before the database learns of it.
        case = make_case(new_owner())
        state["cases"]["unrecorded"] = case
        save(state)

        class Died(BaseException):
            pass

        def hook(point):
            if point == "after_link":
                raise Died

        destination = folder_destination.FolderDestination(hook=hook)
        maker = runtime()
        with maker() as db:
            (candidate,) = [
                c
                for c in filing_worker.candidates(db, 100, filing.LOCAL_FOLDER)
                if str(c.id) == case["id"]
            ]
        try:
            filing_worker.process(maker, candidate, destination)
        except Died:
            pass
        else:
            raise AssertionError("the synthetic death point was not reached")
        row = row_of(case["id"])
        assert row.state == "pending" and row.attempts == 1 and (ROOT / case["path"]).is_file()
        state["inode"] = (ROOT / case["path"]).stat().st_ino
        state["inventory"] = [exported(), proofs()]
        save(state)
    elif phase in {"age", "due"}:
        # Test clock only: backdate the row instead of waiting for the deadline.
        column = "attempt_started_at" if phase == "age" else "next_attempt_at"
        past = identity.now_utc() - filing.IN_FLIGHT_DEADLINE - timedelta(seconds=1)
        with SessionLocal.begin() as db:
            db.execute(text("ALTER TABLE filing_executions DISABLE TRIGGER USER"))
            db.execute(
                text(f"UPDATE filing_executions SET {column}=:past WHERE id=:id"),
                {"past": past, "id": state["cases"]["unrecorded"]["id"]},
            )
            db.execute(text("ALTER TABLE filing_executions ENABLE TRIGGER USER"))
    elif phase == "proven":
        row = row_of(state["cases"]["unrecorded"]["id"])
        path = ROOT / state["cases"]["unrecorded"]["path"]
        assert row.state == "filed" and row.attempts == 1, (row.state, row.reason)
        assert path.stat().st_ino == state["inode"]
        assert [exported(), proofs()] == state["inventory"]
    else:
        raise SystemExit("unknown phase")


main()
