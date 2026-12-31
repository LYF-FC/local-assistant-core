"""Spec 121 S1: the parent-only journal export, on SQLite through the real app and real login.

SQLite cannot prove the advisory lock; the revocation-first ordering with an export in the waiting
position is in ``integration/test_care_export_postgres.py`` (not run here). Synthetic data only.
"""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import hashlib
import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from test_care_journal import bottle, clock, confirm, count, medicine, timeline, world  # noqa: F401

from app import care_provisioning as ops
from app import identity
from app.manage import set_scope
from app.models import (
    AuditEvent,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    User,
)


def export(actor, world, journal=None, **kwargs):
    return actor.post("/export", {"journal_id": journal or world.ids["main"]}, **kwargs)


def export_world(world):
    """Two parents, a correction, a void and a draft that is never confirmed."""
    a, b = world.actor("parent-a"), world.actor("parent-b")
    draft = a.post(
        "/draft",
        {
            "journal_id": world.ids["main"],
            "text": "Bottle 90 ml synthetic-draft-only-marker",
            "language": "en",
        },
    )
    assert draft.status_code == 200
    first = confirm(a, world, [bottle(note="synthetic-export-note")], key="synthetic-key-1")
    entry = first.json()["entries"][0]
    world.clock.advance(minutes=5)
    journal = world.ids["main"]
    fixed = b.post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": journal, "expected_revision": 1, "note": "synthetic-fix"},
    )
    assert fixed.status_code == 200
    other = confirm(
        b, world, [{"type": "diaper", "values": {"kind": "wet"}}], key="synthetic-key-2"
    ).json()["entries"][0]
    world.clock.advance(minutes=5)
    gone = confirm(a, world, [medicine(note="synthetic-void-note")], key="synthetic-key-3")
    gone_id = gone.json()["entries"][0]["id"]
    voided = a.post(
        f"/entries/{gone_id}/void",
        {"journal_id": journal, "expected_revision": 1, "reason": "synthetic-void-reason"},
    )
    assert voided.status_code == 200
    return entry, other, gone_id


@pytest.mark.parametrize("slug", ["parent-c", "parent-x", "household", "admin"])
def test_export_refuses_everyone_who_is_not_an_active_parent_member(world, slug):
    export_world(world)
    denied = export(world.actor(slug), world)
    assert denied.status_code == 403 and denied.json() == {"detail": "Access denied"}
    assert "synthetic" not in denied.text and "content-disposition" not in denied.headers


def test_export_needs_a_session_the_csrf_token_and_the_exact_origin(world, auth_client):
    export_world(world)
    anonymous = auth_client.post("/api/v1/care/export", json={"journal_id": world.ids["main"]})
    assert anonymous.status_code == 401
    a = world.actor("parent-a")
    no_token = export(a, world, headers={})
    assert no_token.status_code == 403
    assert export(a, world, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    foreign = a.client.post(
        "/api/v1/care/export",
        json={"journal_id": world.ids["main"]},
        headers={**a.headers, "Origin": "https://attacker.invalid"},
    )
    assert foreign.status_code == 403
    for response in (anonymous, no_token, foreign):
        assert "synthetic" not in response.text and "content-disposition" not in response.headers


def test_export_of_another_journal_or_an_unknown_one_is_refused(world):
    export_world(world)
    a = world.actor("parent-a")
    assert export(a, world, world.ids["other"]).status_code == 403
    assert export(a, world, str(uuid.uuid4())).status_code == 403
    assert export(world.actor("parent-x"), world).status_code == 403
    own = export(world.actor("parent-x"), world, world.ids["other"])
    assert own.status_code == 200 and json.loads(own.content)["entries"] == []


def test_a_revoked_parent_is_refused_the_export_with_a_live_session(world):
    export_world(world)
    r = world.actor("parent-r")
    assert export(r, world).status_code == 200
    with world.store.begin() as db:
        ops.revoke_member(db, uuid.UUID(world.ids["main"]), db.get(User, world.ids["parent-r"]))
    refused = export(r, world)
    assert refused.status_code == 403 and refused.json() == {"detail": "Access denied"}
    assert "synthetic" not in refused.text and "content-disposition" not in refused.headers
    assert export(world.actor("parent-a"), world).status_code == 200


def test_removing_the_parent_scope_refuses_the_export(world):
    export_world(world)
    b = world.actor("parent-b")
    assert export(b, world).status_code == 200
    with world.store.begin() as db:
        set_scope(db, db.get(User, world.ids["parent-b"]), "parents_child", False)
    assert export(b, world).status_code == 403


def test_the_export_is_one_download_that_equals_what_a_parent_can_read(world):
    entry, other, gone_id = export_world(world)
    a, b = world.actor("parent-a"), world.actor("parent-b")
    response = export(b, world)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.headers["content-disposition"] == (
        'attachment; filename="butler-care-journal-' + world.ids["main"] + '.json"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content.endswith(b"}\n")
    document = json.loads(response.content)
    assert document["format"] == "butler-care-journal-export" and document["version"] == 1
    assert document["journal"] == {"id": world.ids["main"], "timezone": "Europe/Paris"}
    by_id = {e["id"]: e for e in document["entries"]}
    assert set(by_id) == {entry["id"], other["id"], gone_id}

    journal = {"journal_id": world.ids["main"]}
    shown = {e["id"]: e for e in timeline(a, world).json()["entries"]}
    for entry_id in (entry["id"], other["id"]):
        current = by_id[entry_id]["revisions"][-1]
        assert by_id[entry_id]["current_revision"] == current["revision"]
        assert current["values"] == shown[entry_id]["values"]
        assert current["note"] == shown[entry_id]["note"]
        assert current["occurrence"] == shown[entry_id]["occurrence"]
        assert by_id[entry_id]["actor"] == shown[entry_id]["actor"]
    for entry_id, item in by_id.items():
        read = a.post(f"/entries/{entry_id}/history", journal).json()["revisions"]
        assert item["revisions"] == read
    assert [r["revision"] for r in by_id[entry["id"]]["revisions"]] == [1, 2]
    assert by_id[entry["id"]]["revisions"][0]["note"] == "synthetic-export-note"
    assert by_id[gone_id]["voided"] is True and by_id[entry["id"]]["voided"] is False
    assert by_id[gone_id]["revisions"][-1]["void_reason"] == "synthetic-void-reason"

    assert document["food_decisions"] == []
    assert document["medicine_plans"] == [] and document["reminder_marks"] == []
    assert document["notes_to_check"] == []
    receipts = document["receipts"]
    assert [r["submission_key"] for r in receipts] == [
        "synthetic-key-1",
        "synthetic-key-2",
        "synthetic-key-3",
    ]
    assert receipts[0]["entry_ids"] == [entry["id"]]
    assert receipts[0]["parent"]["display_name"] == "Synthetic parent-a"
    assert set(receipts[0]) == {"submission_key", "parent", "confirmed_at", "entry_ids"}


def test_the_export_holds_no_draft_text_and_no_payload_digest(world):
    export_world(world)
    text = export(world.actor("parent-a"), world).text
    assert "synthetic-draft-only-marker" not in text and "source_text" not in text
    with world.store() as db:
        digests = list(db.scalars(select(CareConfirmationReceipt.payload_digest)))
        stored = " ".join(str(r.snapshot) for r in db.scalars(select(CareEntryRevision)))
    assert digests and not any(d in text for d in digests)
    assert "synthetic-draft-only-marker" not in stored


def test_the_same_data_gives_the_same_bytes_for_either_parent_and_at_any_time(world):
    export_world(world)
    first = export(world.actor("parent-a"), world)
    world.clock.advance(minutes=20)
    again = export(world.actor("parent-a"), world)
    other_parent = export(world.actor("parent-b"), world)
    assert first.content == again.content == other_parent.content
    assert first.headers["content-disposition"] == again.headers["content-disposition"]
    with world.store() as db:
        rows = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type == "care.journal_exported"))
        )
    assert len(rows) == 3
    assert {r.metadata_json["export_sha256"] for r in rows} == {
        hashlib.sha256(first.content).hexdigest()
    }
    # A new confirmed entry changes the file.
    assert confirm(world.actor("parent-b"), world, [{"type": "diaper"}]).status_code == 201
    assert export(world.actor("parent-a"), world).content != first.content


def test_the_export_audit_row_holds_counts_and_a_digest_never_content(world):
    export_world(world)
    response = export(world.actor("parent-a"), world)
    export(world.actor("household"), world)
    with world.store() as db:
        rows = list(db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))))
    exported = [r for r in rows if r.event_type == "care.journal_exported"]
    assert len(exported) == 1
    row = exported[0]
    assert row.scope_key == "parents_child" and row.entity_id == world.ids["main"]
    assert row.result_status == "success" and row.before_json is None and row.after_json is None
    assert row.metadata_json == {
        "entry_ids": [],
        "entry_count": 3,
        "revision_count": 5,
        "receipt_count": 3,
        "food_decision_count": 0,
        "plan_version_count": 0,
        "reminder_mark_count": 0,
        "note_to_check_count": 0,
        "export_sha256": hashlib.sha256(response.content).hexdigest(),
    }
    assert any(r.event_type == "care.access_denied" for r in rows)
    text = " ".join(str(r.metadata_json) + str(r.before_json) + str(r.after_json) for r in rows)
    for marker in (
        "synthetic-export-note",
        "synthetic-fix",
        "synthetic-void-note",
        "synthetic-void-reason",
        "synthetic-draft-only-marker",
    ):
        assert marker not in text


def test_an_audit_write_failure_releases_no_export(world, monkeypatch):
    export_world(world)
    real = identity.audit

    def failing(db, event, *args, **kwargs):
        if event == "care.journal_exported":
            raise OperationalError("insert", {}, Exception("synthetic audit failure"))
        return real(db, event, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    response = export(world.actor("parent-a"), world)
    assert response.status_code == 503
    assert "synthetic" not in response.text and "content-disposition" not in response.headers


def test_export_changes_nothing_and_takes_only_the_journal_id(world):
    export_world(world)
    stored = (
        count(world, CareEntry),
        count(world, CareEntryRevision),
        count(world, CareConfirmationReceipt),
    )
    a = world.actor("parent-a")
    assert export(a, world).status_code == 200
    assert (
        count(world, CareEntry),
        count(world, CareEntryRevision),
        count(world, CareConfirmationReceipt),
    ) == stored
    assert a.client.get("/api/v1/care/export").status_code == 405
    extra = a.post("/export", {"journal_id": world.ids["main"], "day": "2026-12-22"})
    assert extra.status_code == 422 and "synthetic" not in extra.text
