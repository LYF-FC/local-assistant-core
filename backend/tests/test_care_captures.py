"""Spec 148 step B through the real application on SQLite: a phone's key and the list to check (synthetic values)."""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_care_journal import Actor, clock, confirm, count, world  # noqa: F401

from app import care_captures
from app import care_provisioning as ops
from app.config import settings
from app.main import app
from app.models import AuditEvent, CareCapture, CareCaptureKey, CareEntry, User


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    monkeypatch.setattr(settings, "childcare_capture_enabled", True)


@pytest.fixture
def phone():
    """What a Shortcut is: no cookie, no Origin, only the key."""
    client = TestClient(app, base_url="https://localhost:8443")

    def send(key, text="wet diaper", **headers):
        given = {"Authorization": f"Bearer {key}"} if key else {}
        return client.post("/api/v1/care/note", json={"text": text}, headers={**given, **headers})

    return send


def make(actor, world, label="Phone A"):
    response = actor.post("/notes/keys", {"journal_id": world.ids["main"], "label": label})
    assert response.status_code == 201, response.text
    return response.json()


def listed(actor, world):
    response = actor.post("/notes", {"journal_id": world.ids["main"]})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_note_waits_in_the_list_of_both_parents_and_is_no_entry(world, phone):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    made = make(a, world)
    sent = phone(made["key"], "bottle 180 ml synthetic-note-marker")
    assert sent.status_code == 201 and sent.json() == {"said": "Noted, to check."}
    (note,) = listed(b, world)["notes"]
    assert note["text"] == "bottle 180 ml synthetic-note-marker" and note["phone"] == "Phone A"
    assert (
        note["parent"]["id"] == str(world.ids["parent-a"])
        and note["said_at"] == "2026-12-22T15:00:00Z"
    )
    assert count(world, CareEntry) == 0
    with world.store() as db:
        kept = " ".join(
            f"{r.metadata_json} {r.before_json} {r.after_json}"
            for r in db.scalars(select(AuditEvent))
        )
        stored = db.scalar(select(CareCaptureKey))
    assert "synthetic-note-marker" not in kept and made["key"] not in kept
    assert made["key"] not in (stored.secret_sha256, stored.stamp, stored.label)
    # The secret is told once.
    assert made["key"] not in str(listed(a, world))


def test_the_note_is_read_as_of_the_moment_it_was_said(world, phone):
    a = world.actor("parent-a")
    phone(make(a, world)["key"], "wet diaper")
    (note,) = listed(a, world)["notes"]
    world.clock.advance(hours=1)
    a = Actor("parent-a")  # the first session has ended meanwhile
    body = {
        "journal_id": world.ids["main"],
        "text": note["text"],
        "language": "en",
        "note_id": note["id"],
    }
    read = a.post("/draft", body).json()
    (proposal,) = read["proposals"]
    assert proposal["occurrence"] == {"precision": "exact", "at": "2026-12-22T15:00:00Z"}
    # A note is always checked: nothing of it can be saved at once.
    assert proposal["at_once"] is False and read["at_once_key"] is None
    item = {k: proposal[k] for k in ("type", "occurrence", "values")}
    assert (
        confirm(a, world, [item]).json()["entries"][0]["occurrence"]["at"] == "2026-12-22T15:00:00Z"
    )
    closed = a.post(
        "/notes/close", {"journal_id": world.ids["main"], "note_id": note["id"], "how": "saved"}
    )
    assert closed.status_code == 200 and closed.json()["notes"] == []
    with world.store() as db:
        row = db.scalar(select(CareCapture))
    assert row.text is None and row.state == "saved" and row.closed_by == world.ids["parent-a"]
    # The other parent, a moment later: no error, and nothing to read any more.
    b = world.actor("parent-b")
    again = b.post(
        "/notes/close", {"journal_id": world.ids["main"], "note_id": note["id"], "how": "discarded"}
    )
    assert again.status_code == 200
    assert b.post("/draft", body).status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/journals",
        "/timeline",
        "/notes",
        "/notes/keys",
        "/export",
        "/draft",
        "/confirm",
        "/ask",
        "/handover",
    ],
)
def test_the_key_opens_nothing_else(world, phone, path):
    key = make(world.actor("parent-a"), world)["key"]
    client = TestClient(app, base_url="https://localhost:8443")
    body = {"journal_id": world.ids["main"], "text": "x", "language": "en", "label": "x"}
    for headers in (
        {"Authorization": f"Bearer {key}"},
        {"Authorization": f"Bearer {key}", "Origin": "https://localhost:8443", "X-CSRF-Token": key},
        {
            "Cookie": f"__Host-butler_session={key}",
            "Origin": "https://localhost:8443",
            "X-CSRF-Token": key,
        },
    ):
        response = client.post("/api/v1/care" + path, json=body, headers=headers)
        assert response.status_code in (401, 403, 422), (path, response.status_code)
        assert "synthetic" not in response.text


@pytest.mark.parametrize(
    "key", [None, "", "bcap_short", "bcap_" + "A" * 43, "bcap_" + "A" * 44, "x" * 500]
)
def test_an_unknown_key_is_refused_and_leaves_no_row(world, phone, key):
    make(world.actor("parent-a"), world)
    before = count(world, AuditEvent)
    response = phone(key)
    assert response.status_code == 401 and response.json() == care_captures.REFUSED
    assert count(world, CareCapture) == 0 and count(world, AuditEvent) == before


def test_a_session_is_no_key(world):
    a = world.actor("parent-a")
    make(a, world)
    assert (
        a.client.post("/api/v1/care/note", json={"text": "x"}, headers=a.headers).status_code == 401
    )


def test_either_parent_ends_the_key_of_a_lost_phone_at_once(world, phone):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    lost, other = make(a, world), make(b, world, "Phone B")
    (one, _) = other["keys"]
    ended = b.post("/notes/keys/end", {"journal_id": world.ids["main"], "key_id": one["id"]})
    assert [k["label"] for k in ended.json()["keys"]] == ["Phone B"]
    assert phone(lost["key"]).status_code == 401 and phone(other["key"]).status_code == 201


def test_a_parent_who_is_no_longer_a_member_has_no_working_key(world, phone):
    key = make(world.actor("parent-r"), world)["key"]
    assert phone(key).status_code == 201
    with world.store.begin() as db:
        ops.revoke_member(db, uuid.UUID(world.ids["main"]), db.get(User, world.ids["parent-r"]))
    refused = phone(key, "another")
    assert refused.status_code == 401 and refused.json() == care_captures.REFUSED


def test_a_key_of_another_database_does_not_come_back_with_a_backup(world, phone, monkeypatch):
    a = world.actor("parent-a")
    key = make(a, world)["key"]
    monkeypatch.setattr(care_captures, "database_stamp", lambda db: "9" * 64)
    assert phone(key).status_code == 401 and listed(a, world)["keys"] == []


def test_the_same_words_sent_again_are_one_note(world, phone):
    a = world.actor("parent-a")
    key = make(a, world)["key"]
    assert [phone(key).status_code for _ in range(3)] == [201, 200, 200]
    world.clock.advance(minutes=3)
    assert phone(key).status_code == 201
    assert len(listed(a, world)["notes"]) == 2


def test_a_phone_has_a_daily_limit_and_the_journal_a_limit_of_keys(world, phone, monkeypatch):
    monkeypatch.setattr(care_captures, "MOST_A_DAY", 2)
    monkeypatch.setattr(care_captures, "MOST_KEYS", 2)
    a = world.actor("parent-a")
    key, second = make(a, world)["key"], make(a, world, "Second")["key"]
    assert [phone(key, f"note {i}").status_code for i in range(3)] == [201, 201, 429]
    assert phone(second, "note").status_code == 201  # each phone has its own
    full = a.post("/notes/keys", {"journal_id": world.ids["main"], "label": "Third"})
    assert full.status_code == 409 and full.json()["code"] == "too_many_keys"


def test_a_note_nobody_checked_loses_its_words_after_a_week_and_is_counted(world, phone):
    a = world.actor("parent-a")
    key = make(a, world)["key"]
    phone(key, "synthetic-old-note")
    for _ in range(7):
        world.clock.advance(days=1)
    world.clock.advance(minutes=1)
    assert phone(key, "new").status_code == 201
    with world.store() as db:
        assert "synthetic-old-note" not in [c.text for c in db.scalars(select(CareCapture))]
    found = listed(Actor("parent-a"), world)
    assert [n["text"] for n in found["notes"]] == ["new"] and found["removed_unchecked"] == 1


@pytest.mark.parametrize("text", ["", "x" * 1001, "\x00\t ", None, 5])
def test_an_empty_or_too_long_note_is_refused(world, phone, text):
    key = make(world.actor("parent-a"), world)["key"]
    assert phone(key, text).status_code == 422 and count(world, CareCapture) == 0


def test_waiting_notes_are_in_the_export_and_keys_are_not(world, phone):
    a = world.actor("parent-a")
    made = make(a, world)
    phone(made["key"], "synthetic-waiting")
    response = a.post("/export", {"journal_id": world.ids["main"]})
    assert response.json()["notes_to_check"][0]["text"] == "synthetic-waiting"
    assert made["key"] not in response.text and "secret" not in response.text


def test_everyone_else_is_refused_alike(world, phone):
    a = world.actor("parent-a")
    made = make(a, world)
    phone(made["key"])
    (note,), journal = listed(a, world)["notes"], {"journal_id": world.ids["main"]}
    for slug in ("household", "admin", "parent-c", "parent-x"):
        stranger = world.actor(slug)
        for path, more in (
            ("/notes", {}),
            ("/notes/keys", {"label": "x"}),
            ("/notes/keys/end", {"key_id": made["keys"][0]["id"]}),
            ("/notes/close", {"note_id": note["id"], "how": "discarded"}),
        ):
            assert stranger.post(path, {**journal, **more}).status_code == 403
    # A member of another journal finds nothing of this one through its own.
    x = world.actor("parent-x")
    other = {"journal_id": world.ids["other"]}
    assert (
        x.post("/notes/close", {**other, "note_id": note["id"], "how": "saved"}).status_code == 404
    )
    assert x.post("/notes/keys/end", {**other, "key_id": made["keys"][0]["id"]}).status_code == 404
    assert len(listed(a, world)["notes"]) == 1


def test_without_its_switch_nothing_of_this_is_there(world, phone, monkeypatch):
    a = world.actor("parent-a")
    key = make(a, world)["key"]
    monkeypatch.setattr(settings, "childcare_capture_enabled", False)
    assert phone(key).status_code == 404
    for path in ("/notes", "/notes/keys", "/notes/keys/end", "/notes/close"):
        body = {
            "journal_id": world.ids["main"],
            "label": "x",
            "key_id": str(uuid.uuid4()),
            "note_id": str(uuid.uuid4()),
            "how": "saved",
        }
        keep = {
            "/notes": ("journal_id",),
            "/notes/keys": ("journal_id", "label"),
            "/notes/keys/end": ("journal_id", "key_id"),
            "/notes/close": ("journal_id", "note_id", "how"),
        }[path]
        assert a.post(path, {k: body[k] for k in keep}).status_code == 404
