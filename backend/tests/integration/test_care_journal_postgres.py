"""Spec 121 on a disposable PostgreSQL 17: schema, grants, trigger functions, locking and the routes.

Written without a local PostgreSQL (the author could not run them). Hosted CI run 51324781337 at head
724b8df executed this module against a disposable PostgreSQL 17 with no skips. Re-run it for any later
head; a hosted pass at one head says nothing about another. The void test at the end (C4, migration 0057
edited in place) was written after that run and has not been run on PostgreSQL by its author.

Every test uses its own fresh database from the ``fresh_database`` fixture (a copy of one migrated
template, dropped afterwards). That is deliberate: confirmed entries, revisions and receipts can never
be deleted by the application role, and a record that nothing may delete would otherwise remain in the
shared migrated database and make the later downgrade tests refuse.
"""

# ruff: noqa: SIM117, UP031  (nested pytest.raises/with blocks and JSON literals are clearer unmerged)
import json
import os
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import RUNTIME_PASSWORD, SYNTHETIC_PASSWORD, client_for
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from app import care_provisioning as ops
from app import care_types as t
from app.config import settings
from app.main import app
from app.manage import provision
from app.models import User
from app.runtime_role import ROLE

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
PREVIOUS = "0056_background_ocr_jobs"
HEAD = "0065_care_capture"  # the migration head; the care changes are 0057, 0063, 0064 and 0065
TABLES = (
    "care_journals",
    "care_journal_members",
    "care_entries",
    "care_entry_revisions",
    "care_confirmation_receipts",
    "care_food_decisions",
    "care_medicine_plans",
    "care_reminder_marks",
    "care_capture_keys",
    "care_captures",
)
EXPECTED = {
    "care_journals": {"SELECT"},
    "care_journal_members": {"SELECT"},
    "care_entries": {"SELECT", "INSERT"},
    "care_entry_revisions": {"SELECT", "INSERT"},
    "care_confirmation_receipts": {"SELECT", "INSERT"},
    "care_food_decisions": {"SELECT", "INSERT"},
    "care_medicine_plans": {"SELECT", "INSERT"},
    "care_reminder_marks": {"SELECT", "INSERT"},
    "care_capture_keys": {"SELECT", "INSERT"},
    "care_captures": {"SELECT", "INSERT"},
}
ALL_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


def alembic(db_ns, *args):
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "BUTLER_POSTGRES_DB": db_ns.name},
        capture_output=True,
        text=True,
        check=False,
    )


def scalar(db_ns, sql, **params):
    with db_ns.owner() as db:
        return db.execute(text(sql), params).scalar()


class World:
    """Two parents and a third member in one journal, a parent of another journal, outsiders."""

    def __init__(self, db_ns):
        self.db = db_ns
        with db_ns.owner.begin() as db:
            people = {
                "a": {"parents_child"},
                "b": {"parents_child"},
                "r": {"parents_child"},
                "x": {"parents_child"},
                "household": {"household_shared", "member_a_private"},
                "admin": {"technical_admin", "household_shared"},
                "scoped": {"parents_child", "household_shared"},
            }
            self.users = {
                key: provision(
                    db,
                    f"synthetic-care-{key}-{uuid.uuid4().hex[:8]}",
                    "Synthetic " + key,
                    SYNTHETIC_PASSWORD,
                    scopes,
                )
                for key, scopes in people.items()
            }
            self.slugs = {key: user.slug for key, user in self.users.items()}
            self.ids = {key: user.id for key, user in self.users.items()}
            main = ops.create_journal(db, timezone="Europe/Paris")
            other = ops.create_journal(db, timezone="UTC")
            for key in ("a", "b", "r", "scoped"):
                ops.add_member(db, main.id, self.users[key])
            ops.add_member(db, other.id, self.users["x"])
            self.main, self.other = str(main.id), str(other.id)

    def client(self, key):
        client = TestClient(
            app,
            base_url="https://localhost:8443",
            headers={"Origin": "https://localhost:8443"},
            client=("synthetic-" + uuid.uuid4().hex, 50000),
        )
        response = client.post(
            "/api/v1/auth/login", json={"slug": self.slugs[key], "password": SYNTHETIC_PASSWORD}
        )
        assert response.status_code == 200, response.text
        client.csrf = {"X-CSRF-Token": response.json()["csrf_token"]}
        return client


def call(client, path, body):
    return client.post("/api/v1/care" + path, json=body, headers=client.csrf)


def confirm(client, journal, items, key=None):
    return call(
        client,
        "/confirm",
        {"journal_id": journal, "submission_key": key or uuid.uuid4().hex, "items": items},
    )


@contextmanager
def world(fresh_database):
    db_ns = fresh_database()
    with client_for(db_ns.runtime):
        yield World(db_ns)


# --- schema, downgrade and grants -------------------------------------------------------------


def test_the_migration_creates_the_ten_tables_and_six_guards_and_refuses_a_populated_downgrade(
    fresh_database,
):
    db_ns = fresh_database()
    names = {
        r[0]
        for r in db_ns.owner().execute(
            text("SELECT relname FROM pg_class WHERE relname LIKE 'care\\_%' AND relkind='r'")
        )
    }
    assert names == set(TABLES)
    functions = {
        r[0]
        for r in db_ns.owner().execute(
            text("SELECT proname FROM pg_proc WHERE proname LIKE 'butler\\_care\\_%'")
        )
    }
    assert functions == {
        "butler_care_journal_guard",
        "butler_care_revision_guard",
        "butler_care_pointer_guard",
        "butler_care_receipt_guard",
        "butler_care_capture_key_guard",
        "butler_care_capture_guard",
    }
    assert scalar(db_ns, "SELECT version_num FROM alembic_version") == HEAD
    journal = uuid.uuid4()
    with db_ns.owner.begin() as db:
        db.execute(
            text(
                "INSERT INTO care_journals(id,subject_id,timezone,created_at) VALUES (:i,:s,'UTC',now())"
            ),
            {"i": journal, "s": uuid.uuid4()},
        )
    refused = alembic(db_ns, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "Refusing to downgrade" in refused.stdout + refused.stderr
    assert scalar(db_ns, "SELECT version_num FROM alembic_version") == HEAD
    assert scalar(db_ns, "SELECT count(*) FROM care_journals") == 1
    with db_ns.owner.begin() as db:
        db.execute(text("DELETE FROM care_journals"))
    assert alembic(db_ns, "downgrade", PREVIOUS).returncode == 0
    assert scalar(db_ns, "SELECT count(*) FROM pg_class WHERE relname LIKE 'care\\_%'") == 0
    assert scalar(db_ns, "SELECT count(*) FROM pg_proc WHERE proname LIKE 'butler\\_care\\_%'") == 0
    assert alembic(db_ns, "upgrade", "head").returncode == 0
    assert alembic(db_ns, "check").returncode == 0


def test_the_runtime_role_holds_exactly_the_reviewed_privileges(fresh_database):
    db_ns = fresh_database()
    with db_ns.owner() as db:
        for table, expected in EXPECTED.items():
            held = {
                p
                for p in ALL_PRIVILEGES
                if db.execute(
                    text("SELECT has_table_privilege(:r, :t, :p)"), {"r": ROLE, "t": table, "p": p}
                ).scalar()
            }
            assert held == expected, table
        columns = [
            r[0]
            for r in db.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name='care_entries'"
                )
            )
        ]
        updatable = {
            c
            for c in columns
            if db.execute(
                text("SELECT has_column_privilege(:r,'care_entries',:c,'UPDATE')"),
                {"r": ROLE, "c": c},
            ).scalar()
        }
        assert updatable == {"current_revision"}
        for table, allowed in (
            ("care_capture_keys", {"ended_at"}),
            ("care_captures", {"text", "state", "closed_by", "closed_at"}),
        ):
            held = db.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name=:t "
                    "AND has_column_privilege(:r,:t,column_name,'UPDATE')"
                ),
                {"r": ROLE, "t": table},
            ).scalars()
            assert set(held) == allowed, table
        for table in (
            "care_entry_revisions",
            "care_confirmation_receipts",
            "care_food_decisions",
            "care_medicine_plans",
            "care_reminder_marks",
            "care_journals",
            "care_journal_members",
        ):
            assert not db.execute(
                text(
                    "SELECT bool_or(has_column_privilege(:r,:t,column_name,'UPDATE')) FROM information_schema.columns WHERE table_name=:t"
                ),
                {"r": ROLE, "t": table},
            ).scalar()


def test_direct_probes_with_the_runtime_login_cannot_change_membership_or_history(fresh_database):
    with world(fresh_database) as w:
        journal, user = w.main, w.ids["a"]
        entry = confirm(w.client("a"), journal, [{"type": "diaper"}]).json()["entries"][0]["id"]
        denied = [
            "INSERT INTO care_journals(id,subject_id,timezone,created_at) VALUES (gen_random_uuid(),gen_random_uuid(),'UTC',now())",
            f"INSERT INTO care_journal_members(journal_id,user_id,active,granted_at) VALUES ('{w.other}','{user}',true,now())",
            f"UPDATE care_journal_members SET active=false, ended_at=now() WHERE user_id='{user}'",
            "UPDATE care_journals SET timezone='UTC'",
            "DELETE FROM care_journal_members",
            "SELECT * FROM care_journal_members FOR UPDATE",
            "SELECT * FROM care_journal_members FOR SHARE",
            f"UPDATE care_entries SET entry_type='mood' WHERE entry_id='{entry}'",
            f"UPDATE care_entries SET occurred_at=now() WHERE entry_id='{entry}'",
            "DELETE FROM care_entries",
            "UPDATE care_entry_revisions SET snapshot='{}'::jsonb",
            "DELETE FROM care_entry_revisions",
            "UPDATE care_confirmation_receipts SET payload_digest=repeat('0',64)",
            "DELETE FROM care_confirmation_receipts",
            "UPDATE care_food_decisions SET action='resumed'",
            "DELETE FROM care_food_decisions",
            "UPDATE care_medicine_plans SET state='stopped'",
            "DELETE FROM care_medicine_plans",
            "UPDATE care_reminder_marks SET action='restored'",
            "DELETE FROM care_reminder_marks",
            "TRUNCATE care_entries CASCADE",
        ]
        for statement in denied:
            with pytest.raises(ProgrammingError), w.db.runtime.begin() as db:
                db.execute(text(statement))
        with w.db.runtime.begin() as db:  # the one permitted update moves nothing here
            db.execute(text("UPDATE care_entries SET current_revision=current_revision"))
            assert db.execute(text("SELECT count(*) FROM care_journal_members")).scalar() == 5


def test_a_captured_text_is_closed_once_and_a_key_is_ended_once(fresh_database):
    """Spec 148 step B, with the runtime role: the column rights cannot rewrite a text or revive a key."""
    with world(fresh_database) as w:
        journal, user, key = w.main, w.ids["a"], uuid.uuid4()
        notes = [uuid.uuid4(), uuid.uuid4()]
        with w.db.runtime.begin() as db:
            db.execute(
                text(
                    "INSERT INTO care_capture_keys VALUES (:j,:k,:p,'Phone',repeat('a',64),repeat('b',64),now(),NULL)"
                ),
                {"j": journal, "k": key, "p": user},
            )
            for note in notes:
                db.execute(
                    text(
                        "INSERT INTO care_captures VALUES (:j,:n,:k,now(),'synthetic','open',NULL,NULL)"
                    ),
                    {"j": journal, "n": note, "k": key},
                )
        first, second = notes
        close = (
            "UPDATE care_captures SET text=NULL,state='saved',closed_at=now() WHERE capture_id='%s'"
        )
        with w.db.runtime.begin() as db:
            db.execute(text(close % first))
            db.execute(text("UPDATE care_capture_keys SET ended_at=now()"))
        for statement in (
            f"UPDATE care_captures SET text='other' WHERE capture_id='{second}'",
            f"UPDATE care_captures SET state='saved',closed_at=now() WHERE capture_id='{second}'",
            f"UPDATE care_captures SET text='back',state='open',closed_at=NULL WHERE capture_id='{first}'",
            f"UPDATE care_captures SET state='discarded' WHERE capture_id='{first}'",
            f"UPDATE care_captures SET said_at=now() WHERE capture_id='{second}'",
            "UPDATE care_capture_keys SET ended_at=NULL",
            "UPDATE care_capture_keys SET ended_at=now()",
            "UPDATE care_capture_keys SET secret_sha256=repeat('c',64)",
            "DELETE FROM care_captures",
            "DELETE FROM care_capture_keys",
        ):
            with pytest.raises((ProgrammingError, IntegrityError)), w.db.runtime.begin() as db:
                db.execute(text(statement))
        # The guard holds for the owner too.
        with pytest.raises(IntegrityError), w.db.owner.begin() as db:
            db.execute(text(f"UPDATE care_captures SET said_at=now() WHERE capture_id='{second}'"))


def test_trigger_and_constraint_invariants(fresh_database):
    with world(fresh_database) as w:
        journal, other = uuid.UUID(w.main), uuid.UUID(w.other)
        actor = w.ids["a"]
        snapshot = lambda kind: '{"type":"%s","values":{}}' % kind

        def head(db, entry_id, journal_id=journal, revision=1, kind="diaper"):
            db.execute(
                text("INSERT INTO care_entries VALUES (:j,:e,:k,'exact',now(),NULL,:a,now(),:r)"),
                {"j": journal_id, "e": entry_id, "k": kind, "a": actor, "r": revision},
            )

        def revision(db, entry_id, number, kind="diaper", journal_id=journal):
            db.execute(
                text(
                    "INSERT INTO care_entry_revisions VALUES (:j,:e,:n,:a,now(),'typed_entry','exact',now(),NULL,'entry_time',CAST(:s AS jsonb))"
                ),
                {"j": journal_id, "e": entry_id, "n": number, "a": actor, "s": snapshot(kind)},
            )

        with pytest.raises(DBAPIError):  # unknown timezone
            with w.db.owner.begin() as db:
                db.execute(
                    text(
                        "INSERT INTO care_journals VALUES (gen_random_uuid(),gen_random_uuid(),'Mars/Olympus',now())"
                    )
                )
        with w.db.owner.begin() as db:  # a valid name is accepted
            db.execute(
                text(
                    "INSERT INTO care_journals VALUES (gen_random_uuid(),gen_random_uuid(),'America/Argentina/Buenos_Aires',now())"
                )
            )
        good = uuid.uuid4()
        with w.db.owner.begin() as db:
            head(db, good)
            revision(db, good, 1)
        for bad_steps in (
            lambda db, e: head(db, e),  # head without a revision: deferred foreign key
            lambda db, e: (head(db, e), revision(db, e, 1), revision(db, e, 2)),  # pointer behind
            lambda db, e: (head(db, e, revision=2), revision(db, e, 1)),  # pointer ahead
        ):
            with pytest.raises((IntegrityError, DBAPIError)), w.db.owner.begin() as db:
                bad_steps(db, uuid.uuid4())
        with pytest.raises(DBAPIError):  # revisions must be consecutive
            with w.db.owner.begin() as db:
                revision(db, good, 3)
        with pytest.raises(DBAPIError):  # a revision keeps the entry type
            with w.db.owner.begin() as db:
                revision(db, good, 2, kind="mood")
        with pytest.raises(DBAPIError):  # a revision needs its entry
            with w.db.owner.begin() as db:
                revision(db, uuid.uuid4(), 1)
        with pytest.raises(IntegrityError):  # a revision with a non-positive number
            with w.db.owner.begin() as db:
                revision(db, good, 0)
        other_entry = uuid.uuid4()
        with w.db.owner.begin() as db:
            head(db, other_entry, journal_id=other)
            revision(db, other_entry, 1, journal_id=other)

        def receipt(db, ids, key="synthetic-receipt-1", payload=None):
            db.execute(
                text(
                    "INSERT INTO care_confirmation_receipts VALUES (:j,:p,:k,repeat('a',64),CAST(:ids AS jsonb),now())"
                ),
                {"j": journal, "p": actor, "k": key, "ids": payload or '["%s"]' % ids},
            )

        with pytest.raises(DBAPIError):  # an entry id of another journal
            with w.db.owner.begin() as db:
                receipt(db, other_entry)
        for payload in (
            "[]",
            '{"a":1}',
            "[1]",
            '["%s","%s"]' % (good, good),
            '["not-a-uuid"]',
            '["%s"]' % uuid.uuid4(),
        ):
            with pytest.raises(DBAPIError), w.db.owner.begin() as db:
                receipt(db, good, payload=payload)
        with pytest.raises(IntegrityError):  # the parent must be a member of that journal
            with w.db.owner.begin() as db:
                db.execute(
                    text(
                        "INSERT INTO care_confirmation_receipts VALUES (:j,:p,'synthetic-receipt-2',repeat('a',64),CAST(:ids AS jsonb),now())"
                    ),
                    {"j": other, "p": actor, "ids": '["%s"]' % other_entry},
                )
        with w.db.owner.begin() as db:
            receipt(db, good)
        with pytest.raises(IntegrityError):  # the key is unique per journal and parent
            with w.db.owner.begin() as db:
                receipt(db, good)


# --- routes against the restricted role -------------------------------------------------------


def test_two_parents_save_review_duplicates_and_idempotent_retries_on_the_runtime_role(
    fresh_database,
):
    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        first = confirm(
            a,
            w.main,
            [{"type": "feeding", "values": {"kind": "bottle", "amount_ml": 100}}],
            key="synthetic-pg-key-1",
        )
        assert first.status_code == 201
        again = confirm(
            a,
            w.main,
            [{"type": "feeding", "values": {"kind": "bottle", "amount_ml": 100}}],
            key="synthetic-pg-key-1",
        )
        assert again.status_code == 200 and again.json()["receipt"] == first.json()["receipt"]
        changed = confirm(
            a,
            w.main,
            [{"type": "feeding", "values": {"kind": "bottle", "amount_ml": 101}}],
            key="synthetic-pg-key-1",
        )
        assert (
            changed.status_code == 409
            and changed.json()["code"] == "submission_key_payload_changed"
        )
        original = first.json()["entries"][0]
        asked = confirm(b, w.main, [{"type": "feeding", "values": {"amount_ml": 100}}])
        assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
        decision = {
            "decision": "same",
            "candidate_id": original["id"],
            "candidate_revision": original["revision"],
        }
        merged = confirm(
            b,
            w.main,
            [{"type": "feeding", "values": {"amount_ml": 100}, "duplicate_decision": decision}],
        )
        assert merged.status_code == 201 and merged.json()["entries"][0]["revision"] == 2
        corrected = call(
            a,
            f"/entries/{original['id']}/correct",
            {"journal_id": w.main, "expected_revision": 1, "note": "stale"},
        )
        assert corrected.status_code == 409 and corrected.json()["code"] == "revision_conflict"
        day = call(b, "/timeline", {"journal_id": w.main}).json()
        assert [e["id"] for e in day["entries"]] == [original["id"]] and day["latest"][
            "revision"
        ] == 2
        # C10 and C11 on PostgreSQL: the per-type last event and the truncation flags.
        assert set(day["latest_by_type"]) == {"feeding"} and day["truncated"]["entries"] is False
        assert scalar(w.db, "SELECT count(*) FROM care_entry_revisions") == 2


def test_negative_identities_are_refused_by_the_real_database_path(fresh_database):
    with world(fresh_database) as w:
        entry = confirm(
            w.client("a"), w.main, [{"type": "diaper", "note": "synthetic-pg-marker"}]
        ).json()["entries"][0]["id"]
        for key in ("household", "admin", "x"):
            stranger = w.client(key)
            for response in (
                call(stranger, "/timeline", {"journal_id": w.main}),
                confirm(stranger, w.main, [{"type": "diaper"}]),
                call(stranger, f"/entries/{entry}/read", {"journal_id": w.main}),
            ):
                assert response.status_code == 403 and "synthetic-pg-marker" not in response.text
        guessed = call(w.client("x"), f"/entries/{entry}/read", {"journal_id": w.other})
        assert guessed.status_code == 404
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1


def test_a_revocation_committed_first_wins_over_a_waiting_confirmation(fresh_database):
    with world(fresh_database) as w:
        r = w.client("r")
        assert confirm(r, w.main, [{"type": "diaper"}]).status_code == 201
        results = {}
        owner = w.db.owner()
        try:
            ops.revoke_member(
                owner, uuid.UUID(w.main), owner.get(User, w.ids["r"])
            )  # holds the lock, uncommitted
            worker = threading.Thread(
                target=lambda: results.update(
                    r=confirm(r, w.main, [{"type": "mood", "values": {"mood": "calm"}}])
                )
            )
            worker.start()
            time.sleep(0.7)
            assert worker.is_alive()  # waiting for the journal lock, not yet decided
            owner.commit()
        finally:
            owner.close()
        worker.join(timeout=10)
        assert results["r"].status_code == 403
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1
        assert call(r, "/timeline", {"journal_id": w.main}).status_code == 403


def test_simultaneous_parent_saves_are_serialised_and_the_second_is_asked(fresh_database):
    with world(fresh_database) as w:
        clients = [w.client("a"), w.client("b")]
        results = [None, None]
        barrier = threading.Barrier(2)

        def save(index):
            barrier.wait()
            results[index] = confirm(
                clients[index], w.main, [{"type": "feeding", "values": {"kind": "bottle"}}]
            )

        threads = [threading.Thread(target=save, args=(i,)) for i in range(2)]
        [x.start() for x in threads]
        [x.join(timeout=15) for x in threads]
        assert sorted(r.status_code for r in results) == [201, 409]
        assert (
            next(r for r in results if r.status_code == 409).json()["code"] == "decision_required"
        )
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1


def test_simultaneous_identical_retries_create_one_receipt(fresh_database):
    with world(fresh_database) as w:
        a = w.client("a")
        results = [None, None]
        barrier = threading.Barrier(2)

        def save(index):
            barrier.wait()
            results[index] = confirm(a, w.main, [{"type": "diaper"}], key="synthetic-pg-key-2")

        threads = [threading.Thread(target=save, args=(i,)) for i in range(2)]
        [x.start() for x in threads]
        [x.join(timeout=15) for x in threads]
        assert sorted(r.status_code for r in results) == [200, 201]
        assert scalar(w.db, "SELECT count(*) FROM care_confirmation_receipts") == 1
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 1


def test_a_held_journal_lock_times_out_closed_and_a_weaker_isolation_is_refused(fresh_database):
    with world(fresh_database) as w:
        a = w.client("a")
        owner = w.db.owner()
        try:
            owner.execute(
                text("SELECT pg_advisory_xact_lock(:n,:k)"),
                {"n": t.LOCK_NAMESPACE, "k": t.lock_key(uuid.UUID(w.main))},
            )
            started = time.monotonic()
            blocked = confirm(a, w.main, [{"type": "diaper"}])
            assert blocked.status_code == 503 and time.monotonic() - started < 8
            assert (
                call(a, "/timeline", {"journal_id": w.main}).status_code == 200
            )  # reads do not take the lock
        finally:
            owner.rollback()
            owner.close()
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 0
        url = make_url(settings.database_url).set(
            database=w.db.name, username=ROLE, password=RUNTIME_PASSWORD
        )
        strict = create_engine(url, isolation_level="REPEATABLE READ")
        try:
            with client_for(sessionmaker(bind=strict, expire_on_commit=False)):
                b = w.client("b")
                assert call(b, "/timeline", {"journal_id": w.main}).status_code == 503
                assert confirm(b, w.main, [{"type": "diaper"}]).status_code == 503
        finally:
            strict.dispose()
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 0


def test_journal_content_is_absent_from_memory_and_answer_surfaces(fresh_database):
    secret = "synthetic-pg-journal-secret"  # saved only in the journal; must never be returned
    probe = (
        "synthetic-pg-search-probe"  # a caller-chosen term; the response may echo it as metadata
    )
    with world(fresh_database) as w:
        scoped = w.client("scoped")
        saved = confirm(scoped, w.main, [{"type": "observation", "values": {"text": secret}}])
        assert saved.status_code == 201
        # Negative control: the fixture really stored the secret in the journal, so absence below
        # means the surfaces do not reach it rather than that nothing was saved.
        stored = scalar(
            w.db,
            "SELECT count(*) FROM care_entry_revisions WHERE snapshot::text LIKE :needle",
            needle="%" + secret + "%",
        )
        assert stored == 1
        for scope in ("parents_child", None):
            body = {"search": probe, **({"scope": scope} if scope else {})}
            response = scoped.post("/api/v1/memory/query", json=body, headers=scoped.csrf)
            assert response.status_code == 200, response.text
            value = response.json()
            assert value["items"] == [] and value["next_cursor"] is None
            assert value["filters"]["search"] == probe  # request metadata, echoed by design
            assert secret not in response.text
            # Searching for the journal secret itself must not find it either.
            hunt = scoped.post(
                "/api/v1/memory/query",
                json={**body, "search": secret},
                headers=scoped.csrf,
            )
            assert hunt.status_code == 200, hunt.text
            result = hunt.json()
            assert result["items"] == [] and result["next_cursor"] is None
            assert secret not in json.dumps({k: v for k, v in result.items() if k != "filters"})
        refused = scoped.post(
            "/api/v1/document-answers",
            json={"scope": "parents_child", "question": secret},
            headers=scoped.csrf,
        )
        assert refused.status_code == 422, refused.text
        assert secret not in refused.text
        answer = scoped.post(
            "/api/v1/document-answers",
            json={"scope": "household_shared", "question": secret},
            headers=scoped.csrf,
        )
        assert answer.status_code == 200, answer.text
        value = answer.json()
        assert value["status"] == "no_sources"
        assert value["sources"] == [] and value["passages"] == []
        assert value["model_invoked"] is False and value["execution_allowed"] is False
        assert value["retrieval"]["candidates"] == 0
        assert secret not in answer.text


# --- C4: void revisions (migration 0057, edited in place) ---------------------------------------


def test_the_database_guards_void_revisions_and_the_routes_void_on_the_runtime_role(
    fresh_database,
):
    with world(fresh_database) as w:
        journal, actor = uuid.UUID(w.main), w.ids["a"]
        entry = uuid.uuid4()

        def insert(db, number, source, snapshot, entry_id=entry):
            db.execute(
                text(
                    "INSERT INTO care_entry_revisions VALUES "
                    "(:j,:e,:n,:a,now(),:src,'exact',now(),NULL,'entry_time',CAST(:s AS jsonb))"
                ),
                {
                    "j": journal,
                    "e": entry_id,
                    "n": number,
                    "a": actor,
                    "src": source,
                    "s": json.dumps(snapshot),
                },
            )

        plain = {"type": "diaper", "values": {}}
        with w.db.owner.begin() as db:
            db.execute(
                text(
                    "INSERT INTO care_entries VALUES (:j,:e,'diaper','exact',now(),NULL,:a,now(),1)"
                ),
                {"j": journal, "e": entry, "a": actor},
            )
            insert(db, 1, "typed_entry", plain)
        refused = {
            "a void source must be marked voided": ("typed_void", plain, "marked voided"),
            "only a void is marked voided": (
                "typed_correction",
                {**plain, "voided": True, "void_reason": "r"},
                "marked voided",
            ),
            "a void needs a reason": (
                "typed_void",
                {**plain, "voided": True},
                "carries a reason",
            ),
            "a blank reason": (
                "typed_void",
                {**plain, "voided": True, "void_reason": "   "},
                "carries a reason",
            ),
            "a reason that is not text": (
                "typed_void",
                {**plain, "voided": True, "void_reason": 5},
                "carries a reason",
            ),
            "a reason over 200 characters": (
                "typed_void",
                {**plain, "voided": True, "void_reason": "x" * 201},
                "carries a reason",
            ),
        }
        for source, snapshot, message in refused.values():
            with pytest.raises(DBAPIError, match=message), w.db.owner.begin() as db:
                insert(db, 2, source, snapshot)
        with pytest.raises(IntegrityError):  # the source list is closed
            with w.db.owner.begin() as db:
                insert(db, 2, "typed_delete", plain)
        voided = {**plain, "voided": True, "void_reason": "synthetic reason"}
        with w.db.owner.begin() as db:
            insert(db, 2, "typed_void", voided)
            db.execute(
                text("UPDATE care_entries SET current_revision=2 WHERE entry_id=:e"), {"e": entry}
            )
        with pytest.raises(DBAPIError, match="no further revision"):
            with w.db.owner.begin() as db:
                insert(db, 3, "typed_correction", plain)
        with pytest.raises(DBAPIError, match="no further revision"):
            with w.db.owner.begin() as db:
                insert(db, 3, "typed_void", voided)
        assert scalar(w.db, "SELECT count(*) FROM care_entry_revisions") == 2

        # Through the real routes as the restricted runtime role.
        a, b = w.client("a"), w.client("b")
        saved = confirm(
            a,
            w.main,
            [{"type": "medicine", "values": {"kind": "medicine", "name": "synthetic-syrup"}}],
        )
        assert saved.status_code == 201
        mistaken = saved.json()["entries"][0]
        path = f"/entries/{mistaken['id']}"
        stale = call(
            b, path + "/void", {"journal_id": w.main, "expected_revision": 2, "reason": "synthetic"}
        )
        assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
        gone = call(
            b,
            path + "/void",
            {"journal_id": w.main, "expected_revision": 1, "reason": "synthetic-void-reason"},
        )
        assert gone.status_code == 200 and gone.json()["revision"] == 2
        again = call(
            a,
            path + "/void",
            {"journal_id": w.main, "expected_revision": 2, "reason": "synthetic-again"},
        )
        assert again.status_code == 409 and again.json()["code"] == "entry_voided"
        for parent in (a, b):
            day = call(parent, "/timeline", {"journal_id": w.main}).json()
            assert day["entries"] == [] and day["latest"] is None
            # The diaper voided directly in the database above is in this journal too; voided
            # entries are listed in the order they were voided.
            assert [e["id"] for e in day["voided"]] == [str(entry), mistaken["id"]]
            revisions = call(parent, path + "/history", {"journal_id": w.main}).json()["revisions"]
            assert [r["source"] for r in revisions] == ["typed_entry", "typed_void"]
            assert revisions[1]["void_reason"] == "synthetic-void-reason"
        # The voided entry is not offered as a duplicate; the other parent saves a fresh one.
        fresh = confirm(
            b,
            w.main,
            [{"type": "medicine", "values": {"kind": "medicine", "name": "synthetic-syrup"}}],
        )
        assert fresh.status_code == 201 and fresh.json()["entries"][0]["id"] != mistaken["id"]
        # C9: the same parent repeating a medicine within four hours is asked, on PostgreSQL too.
        repeat = confirm(
            b,
            w.main,
            [{"type": "medicine", "values": {"kind": "medicine", "name": "synthetic-syrup"}}],
        )
        assert repeat.status_code == 409 and repeat.json()["code"] == "decision_required"
        audit = scalar(
            w.db,
            "SELECT count(*) FROM audit_events WHERE event_type='care.entry_voided' "
            "AND CAST(metadata_json AS text) LIKE '%synthetic-void-reason%'",
        )
        assert audit == 0
        assert (
            scalar(w.db, "SELECT count(*) FROM audit_events WHERE event_type='care.entry_voided'")
            == 1
        )
        # A void never deletes: every revision is still there, and the grants are unchanged.
        assert scalar(w.db, "SELECT count(*) FROM care_entry_revisions") == 5


def test_food_decisions_append_once_under_the_lock_and_block_a_downgrade(fresh_database):
    """Spec 134 slice B: both parents answer at the same moment on the runtime role; one row is written."""
    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        day = {"precision": "date_only", "on": "2026-01-10"}
        egg = {"type": "feeding", "occurrence": day, "values": {"foods": ["egg"], "meal": "lunch"}}
        rash = {"type": "symptom", "occurrence": day, "values": {"name": "synthetic rash"}}
        saved = confirm(a, w.main, [egg, rash])
        assert saved.status_code == 201, saved.text
        (asked,) = call(b, "/foods", {"journal_id": w.main}).json()["asked"]
        body = {
            "journal_id": w.main,
            "food": "egg",
            "expected_decision": 0,
            "symptom_id": asked["symptom"]["entry_id"],
        }
        answers = {}

        def answer(key, client, action):
            answers[key] = call(client, "/foods/decide", {**body, "action": action})

        threads = [
            threading.Thread(target=answer, args=("a", a, "paused")),
            threading.Thread(target=answer, args=("b", b, "excluded")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        assert sorted(r.status_code for r in answers.values()) == [201, 409]
        assert scalar(w.db, "SELECT count(*) FROM care_food_decisions") == 1
        bad = "INSERT INTO care_food_decisions VALUES (:j,:n,:f,:a,:p,now(),NULL)"
        good = {"j": w.main, "n": 9, "f": "pear", "a": "paused", "p": w.ids["a"]}
        for change in ({"n": 1}, {"n": 0}, {"f": ""}, {"a": "allergic"}, {"p": w.ids["x"]}):
            with pytest.raises(IntegrityError), w.db.runtime.begin() as db:
                db.execute(text(bad), {**good, **change})
        refused = alembic(w.db, "downgrade", "0058_oidc_pairing")
        assert refused.returncode != 0
        assert "Refusing to downgrade" in refused.stdout + refused.stderr
        assert scalar(w.db, "SELECT version_num FROM alembic_version") == HEAD


def test_plans_and_marks_append_once_under_the_lock_and_block_a_downgrade(fresh_database):
    """Spec 140 on the runtime role: simultaneous versions and marks give one row each."""
    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        content = {"kind": "vitamin", "name": "Vitamin D", "when": "daily"}
        content["starts_on"] = "2026-01-01"
        plan = {"journal_id": w.main, "plan_id": str(uuid.uuid4()), "active": True}
        first = call(a, "/plans", {**plan, "expected_revision": 0, "content": content})
        assert first.status_code == 201, first.text

        def both(path, bodies):
            answers = {}

            def send(key, client, body):
                answers[key] = call(client, path, body)

            threads = [
                threading.Thread(target=send, args=(key, client, body))
                for key, client, body in zip("ab", (a, b), bodies, strict=True)
            ]
            [x.start() for x in threads]
            [x.join(20) for x in threads]
            return sorted(r.status_code for r in answers.values())

        changed = [
            {**plan, "expected_revision": 1, "content": {**content, "ends_on": f"209{n}-01-01"}}
            for n in (0, 1)
        ]
        assert both("/plans", changed) == [201, 409]
        assert scalar(w.db, "SELECT count(*) FROM care_medicine_plans") == 2
        shown = call(b, "/reminders", {"journal_id": w.main}).json()
        due = shown["reminders"][-1]
        mark = {
            "journal_id": w.main,
            "subject": "plan",
            "subject_id": plan["plan_id"],
            "day": due["day"],
            "slot": due["slot"],
            "action": "cleared",
            "expected_revision": 2,
        }
        assert both("/reminders/mark", [mark, mark]) == [200, 201]
        assert scalar(w.db, "SELECT count(*) FROM care_reminder_marks") == 1
        bad = "INSERT INTO care_medicine_plans VALUES (:j,:i,:n,:s,CAST('{}' AS jsonb),:p,now())"
        good = {"j": w.main, "i": plan["plan_id"], "n": 9, "s": "active", "p": w.ids["a"]}
        for change in ({"n": 1}, {"n": 0}, {"s": "gone"}, {"p": w.ids["x"]}):
            with pytest.raises(IntegrityError), w.db.runtime.begin() as db:
                db.execute(text(bad), {**good, **change})
        refused = alembic(w.db, "downgrade", "0063_care_food_decisions")
        assert refused.returncode != 0
        assert "Refusing to downgrade" in refused.stdout + refused.stderr
        assert scalar(w.db, "SELECT version_num FROM alembic_version") == HEAD
