"""Spec 121 note import on a disposable PostgreSQL 17 with the real restricted runtime role.

WRITTEN, NOT RUN by their author: no PostgreSQL was available when this slice was implemented. The
independent validation step (A5) must execute this module and report the result; until then the
database behaviour below is unproven.

Every test uses its own fresh database from the ``fresh_database`` fixture: imported entries, revisions
and receipts can never be deleted by the application role, and such a record left in the shared migrated
database would make the later downgrade tests refuse. Synthetic notes only. The import adds no migration
and no grant, so the first test also proves nothing beyond the five reviewed tables exists.
"""

import base64
import threading
import time
import uuid

import pytest
from care_note_fixtures import NOTE_V1, docx
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from test_care_journal_postgres import PREVIOUS, TABLES, alembic, call, scalar, world

from app import care_provisioning as ops
from app import care_types as t
from app.models import User

pytestmark = pytest.mark.integration


def encoded(paragraphs) -> str:
    return base64.b64encode(docx(paragraphs)).decode()


def preview(client, journal, paragraphs):
    return call(
        client, "/import/preview", {"journal_id": journal, "content_base64": encoded(paragraphs)}
    )


def do_import(client, journal, paragraphs, choices, key=None):
    return call(
        client,
        "/import/confirm",
        {
            "journal_id": journal,
            "submission_key": key or uuid.uuid4().hex,
            "content_base64": encoded(paragraphs),
            "choices": choices,
        },
    )


def new_refs(response):
    return [{"ref": i["ref"]} for i in response.json()["items"] if i["state"] == "new"]


def import_all(client, journal, paragraphs, key=None):
    seen = preview(client, journal, paragraphs)
    assert seen.status_code == 200, seen.text
    return do_import(client, journal, paragraphs, new_refs(seen), key)


def test_an_import_adds_no_table_and_no_grant_and_survives_the_triggers_and_the_downgrade_guard(
    fresh_database,
):
    with world(fresh_database) as w:
        a = w.client("a")
        before = scalar(
            w.db, "SELECT count(*) FROM pg_class WHERE relkind='r' AND relname LIKE 'care\\_%'"
        )
        assert before == len(TABLES)
        saved = import_all(a, w.main, NOTE_V1)
        assert saved.status_code == 201, saved.text
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5
        assert (
            scalar(
                w.db,
                "SELECT count(*) FROM care_entry_revisions "
                "WHERE snapshot -> 'provenance' ->> 'kind' = 'note_import'",
            )
            == 5
        )
        assert scalar(w.db, "SELECT count(*) FROM care_confirmation_receipts") == 1
        assert (
            scalar(
                w.db, "SELECT count(*) FROM pg_class WHERE relkind='r' AND relname LIKE 'care\\_%'"
            )
            == before
        )
        # Imported rows are real journal rows: the downgrade refuses while they exist.
        refused = alembic(w.db, "downgrade", PREVIOUS)
        assert (
            refused.returncode != 0 and "Refusing to downgrade" in refused.stdout + refused.stderr
        )
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5


def test_a_repeat_and_an_updated_snapshot_write_only_what_is_new_under_the_real_triggers(
    fresh_database,
):
    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        assert import_all(a, w.main, NOTE_V1).status_code == 201
        forced = do_import(
            b,
            w.main,
            NOTE_V1,
            [{"ref": i["ref"]} for i in preview(b, w.main, NOTE_V1).json()["items"]],
        )
        assert forced.status_code == 200 and forced.json()["imported"] == 0
        appended = [*NOTE_V1, "16:00 sleep 30 min"]
        assert import_all(b, w.main, appended).status_code == 201
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 6
        # An edited line, answered "same" with the note's values, appends revision 2 through the
        # revision, pointer and receipt triggers.
        edited = ["2026-03-14", "08:30 bottle 150 ml"]
        item = next(
            i
            for i in preview(a, w.main, edited).json()["items"]
            if i["state"] == "possible_duplicate"
        )
        old = item["possible_duplicate"]
        same = {
            "decision": "same",
            "candidate_id": old["id"],
            "candidate_revision": old["revision"],
            "resolutions": {"amount_ml": "use_incoming", "note": "use_incoming"},
        }
        done = do_import(a, w.main, edited, [{"ref": item["ref"], "duplicate_decision": same}])
        assert done.status_code == 201, done.text
        assert scalar(w.db, "SELECT max(revision) FROM care_entry_revisions") == 2
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 6


def test_the_runtime_login_cannot_rewrite_or_delete_imported_provenance(fresh_database):
    with world(fresh_database) as w:
        assert import_all(w.client("a"), w.main, NOTE_V1).status_code == 201
        for statement in (
            "UPDATE care_entry_revisions SET snapshot = '{}'::jsonb",
            "DELETE FROM care_entry_revisions",
            "DELETE FROM care_entries",
            "DELETE FROM care_confirmation_receipts",
            "TRUNCATE care_entry_revisions CASCADE",
        ):
            with pytest.raises(ProgrammingError), w.db.runtime.begin() as db:
                db.execute(text(statement))
        assert scalar(w.db, "SELECT count(*) FROM care_entry_revisions") == 5


def test_negative_identities_get_the_same_403_from_the_real_database_path(fresh_database):
    with world(fresh_database) as w:
        assert import_all(w.client("a"), w.main, NOTE_V1).status_code == 201
        for key in ("household", "admin", "x"):
            client = w.client(key)
            for response in (
                preview(client, w.main, NOTE_V1),
                do_import(client, w.main, NOTE_V1, [{"ref": "a" * 64}]),
                preview(client, w.main, ["garbage"]),
            ):
                assert response.status_code == 403 and response.json() == {
                    "detail": "Access denied"
                }
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5


def test_a_revocation_committed_first_wins_over_a_waiting_import(fresh_database):
    with world(fresh_database) as w:
        r = w.client("r")
        seen = preview(r, w.main, NOTE_V1)
        assert seen.status_code == 200
        results = {}
        owner = w.db.owner()
        try:
            ops.revoke_member(owner, uuid.UUID(w.main), owner.get(User, w.ids["r"]))
            worker = threading.Thread(
                target=lambda: results.update(r=do_import(r, w.main, NOTE_V1, new_refs(seen)))
            )
            worker.start()
            time.sleep(0.7)
            assert worker.is_alive()  # waiting for the journal lock
            owner.commit()
        finally:
            owner.close()
        worker.join(timeout=10)
        assert results["r"].status_code == 403
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 0
        assert scalar(w.db, "SELECT count(*) FROM care_confirmation_receipts") == 0


def test_two_parents_importing_the_same_file_at_once_write_every_line_once(fresh_database):
    with world(fresh_database) as w:
        clients = [w.client("a"), w.client("b")]
        refs = new_refs(preview(clients[0], w.main, NOTE_V1))
        results = [None, None]
        barrier = threading.Barrier(2)

        def run(index):
            barrier.wait()
            results[index] = do_import(clients[index], w.main, NOTE_V1, refs)

        threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
        [x.start() for x in threads]
        [x.join(timeout=20) for x in threads]
        assert sorted(r.status_code for r in results) == [200, 201], [r.text for r in results]
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5
        assert scalar(w.db, "SELECT count(*) FROM care_confirmation_receipts") == 1


def test_simultaneous_identical_retries_create_one_receipt(fresh_database):
    with world(fresh_database) as w:
        a = w.client("a")
        refs = new_refs(preview(a, w.main, NOTE_V1))
        results = [None, None]
        barrier = threading.Barrier(2)

        def run(index):
            barrier.wait()
            results[index] = do_import(a, w.main, NOTE_V1, refs, key="synthetic-pg-import-key")

        threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
        [x.start() for x in threads]
        [x.join(timeout=20) for x in threads]
        assert sorted(r.status_code for r in results) == [200, 201]
        assert scalar(w.db, "SELECT count(*) FROM care_confirmation_receipts") == 1
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5


def test_a_changed_payload_under_a_used_key_is_a_409_and_a_lock_timeout_fails_closed(
    fresh_database,
):
    with world(fresh_database) as w:
        a = w.client("a")
        assert import_all(a, w.main, NOTE_V1, key="synthetic-pg-import-1").status_code == 201
        other = [*NOTE_V1, "16:00 sleep 30 min"]
        clash = do_import(
            a, w.main, other, new_refs(preview(a, w.main, other)), key="synthetic-pg-import-1"
        )
        assert clash.status_code == 409 and clash.json()["code"] == "submission_key_payload_changed"
        owner = w.db.owner()
        try:
            owner.execute(
                text("SELECT pg_advisory_xact_lock(:n,:k)"),
                {"n": t.LOCK_NAMESPACE, "k": t.lock_key(uuid.UUID(w.main))},
            )
            started = time.monotonic()
            blocked = do_import(a, w.main, other, new_refs(preview(a, w.main, other)))
            assert blocked.status_code == 503 and time.monotonic() - started < 8
        finally:
            owner.rollback()
            owner.close()
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 5


def test_imported_content_is_absent_from_memory_and_answer_surfaces(fresh_database):
    secret = "synthetic-pg-import-secret"
    with world(fresh_database) as w:
        scoped = w.client("scoped")
        note = ["2026-03-14", f"08:30 {secret}"]
        seen = preview(scoped, w.main, note)
        item = seen.json()["items"][0]
        assert item["state"] == "review" and item["requires"] == ["as_observation"]
        assert (
            do_import(
                scoped, w.main, note, [{"ref": item["ref"], "as_observation": True}]
            ).status_code
            == 201
        )
        stored = scalar(
            w.db,
            "SELECT count(*) FROM care_entry_revisions WHERE snapshot::text LIKE :needle",
            needle="%" + secret + "%",
        )
        assert stored == 1  # negative control: the secret really is in the journal
        for scope in ("parents_child", None):
            body = {"search": secret, **({"scope": scope} if scope else {})}
            response = scoped.post("/api/v1/memory/query", json=body, headers=scoped.csrf)
            assert response.status_code == 200, response.text
            assert response.json()["items"] == []
        answer = scoped.post(
            "/api/v1/document-answers",
            json={"scope": "household_shared", "question": secret},
            headers=scoped.csrf,
        )
        assert answer.status_code == 200, answer.text
        assert answer.json()["sources"] == [] and answer.json()["retrieval"]["candidates"] == 0
        # Counts and previews of the import are not visible to a household-only identity either.
        household = w.client("household")
        assert preview(household, w.main, note).status_code == 403


def test_a_reviewed_file_is_saved_in_batches_and_never_twice_on_postgresql(fresh_database):
    """Spec 136, slice B: provenance is searched in JSONB, and one full batch fits the statement limits."""
    items = [
        {
            "ref": f"L{n:04d}-1",
            "line": n + 1,
            "type": "feeding",
            "occurrence": {
                "precision": "exact",
                "at": f"2026-03-{n // 40 + 1:02d}T{n % 20:02d}:00:00Z",
            },
            "values": {"kind": "bottle", "amount_ml": 100 + n % 20},
        }
        for n in range(200)
    ]

    def send(client, step, journal, part, **extra):
        body = {"journal_id": journal, "source_sha256": "a" * 64, "items": part, **extra}
        return call(client, f"/import/reviewed/{step}", body)

    with world(fresh_database) as w:
        a, b = w.client("a"), w.client("b")
        first = send(a, "confirm", w.main, items[:50], submission_key="reviewed-batch-1")
        assert first.status_code == 201, first.text
        seen = send(b, "preview", w.main, items)
        assert seen.status_code == 200, seen.text
        assert seen.json()["counts"]["already_imported"] == 50
        assert seen.json()["counts"]["new"] == 150 and seen.json()["questions"] == []
        rest = send(b, "confirm", w.main, items, submission_key="reviewed-batch-2")
        assert rest.status_code == 201 and rest.json()["imported"] == 150, rest.text
        assert scalar(w.db, "SELECT count(*) FROM care_entries") == 200
        again = send(a, "confirm", w.main, items, submission_key="reviewed-batch-3")
        assert again.status_code == 200 and again.json()["imported"] == 0
