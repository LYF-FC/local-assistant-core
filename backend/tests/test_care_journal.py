"""Spec 121 routes on SQLite through the real app and real login.

SQLite cannot prove advisory locking, grants, trigger functions or the isolation level; those are in
``integration/test_care_journal_postgres.py``. Everything here uses synthetic principals and values.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import SYNTHETIC_PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app import care_provisioning as ops
from app import identity
from app.main import app
from app.manage import provision, set_scope
from app.models import (
    AuditEvent,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    User,
)

START = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)  # 16:00 in Europe/Paris
PEOPLE = {
    "parent-a": {"parents_child"},
    "parent-b": {"parents_child"},
    "parent-c": {"parents_child"},  # holds the scope, never a member
    "parent-x": {"parents_child"},  # member of another journal only
    "parent-r": {"parents_child"},  # revoked later
    "household": {"household_shared"},
    "admin": {"technical_admin", "household_shared"},
}


class Clock:
    def __init__(self, monkeypatch):
        self.now = START
        monkeypatch.setattr(identity, "now_utc", lambda: self.now)

    def advance(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


class Actor:
    def __init__(self, slug):
        self.slug = slug
        self.client = TestClient(
            app,
            base_url="https://localhost:8443",
            headers={"Origin": "https://localhost:8443"},
        )
        response = self.client.post(
            "/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD}
        )
        assert response.status_code == 200, response.text
        self.headers = {"X-CSRF-Token": response.json()["csrf_token"]}

    def post(self, path, body=None, headers=None):
        return self.client.post(
            "/api/v1/care" + path,
            json=body if body is not None else {},
            headers=self.headers if headers is None else headers,
        )


@pytest.fixture
def world(auth_client, auth_store, clock):
    ids = {}
    with auth_store.begin() as db:
        users = {
            slug: provision(db, slug, "Synthetic " + slug, SYNTHETIC_PASSWORD, scopes)
            for slug, scopes in PEOPLE.items()
        }
        main = ops.create_journal(db, timezone="Europe/Paris")
        other = ops.create_journal(db, timezone="UTC")
        for slug in ("parent-a", "parent-b", "parent-r"):
            ops.add_member(db, main.id, users[slug])
        ops.add_member(db, other.id, users["parent-x"])
        ids = {"main": str(main.id), "other": str(other.id), **{s: u.id for s, u in users.items()}}
    actors = {}

    def actor(slug):
        if slug not in actors:
            actors[slug] = Actor(slug)
        return actors[slug]

    yield type(
        "World", (), {"ids": ids, "actor": staticmethod(actor), "store": auth_store, "clock": clock}
    )
    for current in actors.values():
        current.client.close()


def confirm(actor, world, items, key=None, journal=None):
    return actor.post(
        "/confirm",
        {
            "journal_id": journal or world.ids["main"],
            "submission_key": key or uuid.uuid4().hex,
            "items": items,
        },
    )


def timeline(actor, world, **extra):
    return actor.post("/timeline", {"journal_id": world.ids["main"], **extra})


def count(world, table):
    with world.store() as db:
        return db.scalar(select(func.count()).select_from(table))


def bottle(**changes):
    return {"type": "feeding", "values": {"kind": "bottle", "amount_ml": 120}, **changes}


# --- exact identity and membership ------------------------------------------------------------


@pytest.mark.parametrize("slug", ["parent-c", "parent-x", "household", "admin"])
def test_only_active_members_with_the_parent_scope_can_use_a_journal(world, slug):
    stranger, parent = world.actor(slug), world.actor("parent-a")
    saved = confirm(parent, world, [bottle(note="synthetic-secret-marker")])
    assert saved.status_code == 201
    entry_id = saved.json()["entries"][0]["id"]
    journal = world.ids["main"]
    attempts = [
        stranger.post("/timeline", {"journal_id": journal}),
        stranger.post("/draft", {"journal_id": journal, "text": "wet diaper", "language": "en"}),
        stranger.post(
            "/confirm",
            {"journal_id": journal, "submission_key": "abcdefgh1", "items": [{"type": "diaper"}]},
        ),
        stranger.post(f"/entries/{entry_id}/read", {"journal_id": journal}),
        stranger.post(f"/entries/{entry_id}/history", {"journal_id": journal}),
        stranger.post(
            f"/entries/{entry_id}/correct",
            {"journal_id": journal, "expected_revision": 1, "note": "x"},
        ),
    ]
    for response in attempts:
        assert response.status_code == 403 and response.json() == {"detail": "Access denied"}
    assert "synthetic-secret-marker" not in "".join(r.text for r in attempts)
    listed = stranger.post("/journals")
    if slug == "parent-x":  # a member of a different journal sees only that one
        assert [j["id"] for j in listed.json()["journals"]] == [world.ids["other"]]
    else:
        assert listed.status_code == 403
    assert count(world, CareEntry) == 1


def test_journals_lists_only_the_callers_active_journals(world):
    assert world.actor("parent-a").post("/journals").json() == {
        "journals": [{"id": world.ids["main"], "timezone": "Europe/Paris"}]
    }
    assert world.actor("parent-x").post("/journals").json() == {
        "journals": [{"id": world.ids["other"], "timezone": "UTC"}]
    }


def test_membership_of_one_journal_gives_nothing_in_another(world):
    saved = confirm(world.actor("parent-a"), world, [bottle()])
    entry_id = saved.json()["entries"][0]["id"]
    x = world.actor("parent-x")
    assert x.post("/timeline", {"journal_id": world.ids["main"]}).status_code == 403
    # Guessing an entry id from inside one's own journal finds nothing and says nothing more.
    guess = x.post(f"/entries/{entry_id}/read", {"journal_id": world.ids["other"]})
    assert guess.status_code == 404 and guess.json() == {"detail": "Not found"}
    assert (
        x.post(f"/entries/{uuid.uuid4()}/read", {"journal_id": world.ids["other"]}).json()
        == guess.json()
    )
    unknown = world.actor("parent-a").post("/timeline", {"journal_id": str(uuid.uuid4())})
    assert unknown.status_code == 403


def test_missing_session_and_missing_csrf_are_refused(world, auth_client):
    anonymous = auth_client.post("/api/v1/care/timeline", json={"journal_id": world.ids["main"]})
    assert anonymous.status_code == 401
    a = world.actor("parent-a")
    assert a.post("/timeline", {"journal_id": world.ids["main"]}, headers={}).status_code == 403
    assert (
        a.post(
            "/timeline", {"journal_id": world.ids["main"]}, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    with_other_origin = a.client.post(
        "/api/v1/care/timeline",
        json={"journal_id": world.ids["main"]},
        headers={**a.headers, "Origin": "https://attacker.invalid"},
    )
    assert with_other_origin.status_code == 403


def test_revocation_denies_an_existing_session_for_reads_and_writes(world):
    r = world.actor("parent-r")
    assert confirm(r, world, [bottle()]).status_code == 201
    with world.store.begin() as db:
        member = db.get(User, world.ids["parent-r"])
        ops.revoke_member(db, uuid.UUID(world.ids["main"]), member)
    assert timeline(r, world).status_code == 403
    assert confirm(r, world, [{"type": "diaper"}]).status_code == 403
    assert r.post("/journals").status_code == 403
    assert count(world, CareEntry) == 1
    assert timeline(world.actor("parent-a"), world).status_code == 200


def test_removing_the_parent_scope_denies_a_member(world):
    b = world.actor("parent-b")
    assert timeline(b, world).status_code == 200
    with world.store.begin() as db:
        set_scope(db, db.get(User, world.ids["parent-b"]), "parents_child", False)
    assert timeline(b, world).status_code == 403


# --- typed draft and the one-screen flow ------------------------------------------------------


def test_the_draft_is_stateless_and_leaves_no_text_anywhere(world):
    a = world.actor("parent-a")
    response = a.post(
        "/draft",
        {
            "journal_id": world.ids["main"],
            "text": "Bottle 120 ml at 14:30 synthetic-draft-marker",
            "language": "en",
        },
    )
    assert response.status_code == 200
    (proposal,) = response.json()["proposals"]
    assert proposal["type"] == "feeding" and proposal["status"] == "clear"
    assert count(world, CareEntry) == 0 and count(world, CareConfirmationReceipt) == 0
    with world.store() as db:
        audit = " ".join(
            str(r.metadata_json) + str(r.before_json) + str(r.after_json)
            for r in db.scalars(select(AuditEvent))
        )
    assert "synthetic-draft-marker" not in audit


def test_both_parents_see_both_contributions_on_one_timeline(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    first = confirm(
        a,
        world,
        [
            bottle(occurrence={"at": "2026-12-22T13:30:00Z"}),
            {"type": "diaper", "values": {"kind": "wet"}},
        ],
    )
    assert first.status_code == 201 and first.json()["replayed"] is False
    world.clock.advance(minutes=5)
    assert confirm(b, world, [{"type": "sleep", "values": {"duration_min": 90}}]).status_code == 201
    for who in (a, b):
        day = timeline(who, world).json()
        assert [e["type"] for e in day["entries"]] == ["feeding", "diaper", "sleep"] or sorted(
            e["type"] for e in day["entries"]
        ) == ["diaper", "feeding", "sleep"]
        assert (
            day["entries"][0]["type"] == "feeding"
        )  # occurrence 13:30Z precedes the entry-time items
        assert (
            day["latest"]["type"] == "sleep"
            and day["latest"]["actor"]["display_name"] == "Synthetic parent-b"
        )
        assert day["journal"]["timezone"] == "Europe/Paris" and day["today"] == "2026-12-22"


def test_omitted_values_stay_unknown_and_unprovided_keys_are_never_added(world):
    saved = confirm(world.actor("parent-a"), world, [{"type": "diaper"}, bottle(values={})]).json()
    assert [e["values"] for e in saved["entries"]] == [{}, {}]
    assert all(e["note"] is None for e in saved["entries"])


@pytest.mark.parametrize(
    "item",
    [
        {"type": "feeding", "values": {"amount_ml": None}},
        {"type": "feeding", "values": {"colour": "red"}},
        {"type": "feeding", "values": {"amount_ml": "lots"}},
        {"type": "nap"},
        {"type": "observation"},
        {"type": "diaper", "occurrence": {"precision": "exact", "on": "2026-12-22"}},
        {"type": "diaper", "extra": True},
    ],
)
def test_invalid_items_are_a_sanitised_422_and_store_nothing(world, item):
    response = confirm(world.actor("parent-a"), world, [item])
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}
    assert count(world, CareEntry) == 0


def test_future_times_are_refused_except_appointments(world):
    a = world.actor("parent-a")
    later = {"at": "2026-12-22T18:00:00Z"}
    refused = confirm(a, world, [{"type": "feeding", "occurrence": later}])
    assert refused.status_code == 422 and refused.json()["code"] == "occurrence_in_future"
    assert count(world, CareEntry) == 0
    assert (
        confirm(
            a,
            world,
            [{"type": "appointment", "occurrence": later, "values": {"title": "Synthetic visit"}}],
        ).status_code
        == 201
    )


# --- idempotency --------------------------------------------------------------------------------


def test_a_matching_retry_returns_the_same_receipt_and_stores_nothing_more(world):
    a = world.actor("parent-a")
    first = confirm(a, world, [bottle(), {"type": "diaper"}], key="synthetic-key-1")
    world.clock.advance(minutes=2)
    again = confirm(a, world, [bottle(), {"type": "diaper"}], key="synthetic-key-1")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["replayed"] is True
    assert again.json()["receipt"] == first.json()["receipt"]
    assert [e["id"] for e in again.json()["entries"]] == [e["id"] for e in first.json()["entries"]]
    assert count(world, CareEntry) == 2 and count(world, CareConfirmationReceipt) == 1
    # The same values in another representation are the same request.
    equivalent = confirm(
        a,
        world,
        [bottle(values={"amount_ml": "120.0", "kind": "bottle"}), {"type": "diaper"}],
        key="synthetic-key-1",
    )
    assert equivalent.status_code == 200 and equivalent.json()["replayed"] is True


def test_a_changed_payload_under_the_same_key_is_rejected_unchanged(world):
    a = world.actor("parent-a")
    confirm(a, world, [bottle()], key="synthetic-key-2")
    changed = confirm(
        a, world, [bottle(values={"kind": "bottle", "amount_ml": 130})], key="synthetic-key-2"
    )
    assert changed.status_code == 409 and changed.json()["code"] == "submission_key_payload_changed"
    assert count(world, CareEntry) == 1
    only_note = confirm(a, world, [bottle(note="added later")], key="synthetic-key-2")
    assert only_note.json()["code"] == "submission_key_payload_changed"


def test_keys_are_per_parent(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    assert confirm(a, world, [{"type": "diaper"}], key="synthetic-shared").status_code == 201
    other = confirm(
        b, world, [{"type": "mood", "values": {"mood": "calm"}}], key="synthetic-shared"
    )
    assert other.status_code == 201 and other.json()["replayed"] is False


# --- duplicates -------------------------------------------------------------------------------


def first_feeding(world, **changes):
    saved = confirm(world.actor("parent-a"), world, [bottle(**changes)])
    assert saved.status_code == 201
    return saved.json()["entries"][0]


def decision(candidate, kind, **extra):
    return {
        "decision": kind,
        "candidate_id": candidate["id"],
        "candidate_revision": candidate["revision"],
        **extra,
    }


def test_the_second_parents_likely_duplicate_asks_and_stores_nothing_until_decided(world):
    original = first_feeding(world)
    b = world.actor("parent-b")
    world.clock.advance(minutes=10)
    asked = confirm(b, world, [bottle()], key="synthetic-b-1")
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
    (problem,) = asked.json()["items"]
    assert problem["index"] == 0 and problem["candidate"]["id"] == original["id"]
    assert problem["candidate"]["revision"] == 1
    assert count(world, CareEntry) == 1 and count(world, CareConfirmationReceipt) == 1
    # The key was not consumed by the refusal.
    saved = confirm(
        b, world, [bottle(duplicate_decision=decision(original, "different"))], key="synthetic-b-1"
    )
    assert saved.status_code == 201 and saved.json()["entries"][0]["id"] != original["id"]
    assert count(world, CareEntry) == 2


def test_same_merges_only_supplied_fields_and_keeps_both_contributions(world):
    original = first_feeding(world, values={"kind": "bottle"})
    b = world.actor("parent-b")
    world.clock.advance(minutes=3)
    item = {
        "type": "feeding",
        "values": {"amount_ml": 110},
        "note": "finished it",
        "duplicate_decision": decision(original, "same"),
    }
    merged = confirm(b, world, [item])
    assert merged.status_code == 201
    (entry,) = merged.json()["entries"]
    assert entry["id"] == original["id"] and entry["revision"] == 2
    assert (
        entry["values"] == {"kind": "bottle", "amount_ml": "110"} and entry["note"] == "finished it"
    )
    assert [c["display_name"] for c in entry["contributors"]] == [
        "Synthetic parent-a",
        "Synthetic parent-b",
    ]
    assert entry["actor"]["display_name"] == "Synthetic parent-a"
    assert count(world, CareEntry) == 1
    history = b.post(f"/entries/{entry['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert [
        (r["revision"], r["source"], r["actor"]["display_name"]) for r in history["revisions"]
    ] == [
        (1, "typed_entry", "Synthetic parent-a"),
        (2, "typed_merge", "Synthetic parent-b"),
    ]
    assert history["revisions"][0]["values"] == {"kind": "bottle"}  # prior values retained


def test_conflicting_values_are_shown_and_need_an_explicit_choice(world):
    original = first_feeding(world, values={"kind": "bottle", "amount_ml": 100})
    b = world.actor("parent-b")
    item = {"type": "feeding", "values": {"amount_ml": 120, "kind": "bottle"}}
    review = confirm(b, world, [{**item, "duplicate_decision": decision(original, "same")}])
    assert review.status_code == 409 and review.json()["code"] == "conflicts_require_review"
    assert review.json()["items"][0]["conflicts"] == [
        {"field": "amount_ml", "existing": "100", "incoming": "120"}
    ]
    assert count(world, CareEntry) == 1
    choose = {"amount_ml": "use_incoming"}
    taken = confirm(
        b, world, [{**item, "duplicate_decision": decision(original, "same", resolutions=choose)}]
    )
    assert taken.status_code == 201 and taken.json()["entries"][0]["values"]["amount_ml"] == "120"


def test_keep_existing_resolution_keeps_the_first_parents_value(world):
    original = first_feeding(world, values={"amount_ml": 100})
    item = {
        "type": "feeding",
        "values": {"amount_ml": 120},
        "duplicate_decision": decision(
            original, "same", resolutions={"amount_ml": "keep_existing"}
        ),
    }
    saved = confirm(world.actor("parent-b"), world, [item])
    assert (
        saved.json()["entries"][0]["values"] == {"amount_ml": "100"}
        and saved.json()["entries"][0]["revision"] == 2
    )


def test_an_explicit_time_overrides_a_default_entry_time_but_two_explicit_times_conflict(world):
    original = first_feeding(world)
    assert original["occurrence"]["source"] == "entry_time"
    b = world.actor("parent-b")
    explicit = {"at": "2026-12-22T14:50:00Z"}
    override = confirm(
        b, world, [bottle(occurrence=explicit, duplicate_decision=decision(original, "same"))]
    )
    entry = override.json()["entries"][0]
    assert override.status_code == 201 and entry["occurrence"] == {
        "precision": "exact",
        "at": "2026-12-22T14:50:00Z",
        "on": None,
        "source": "explicit",
    }
    clash = confirm(
        b,
        world,
        [
            bottle(
                occurrence={"at": "2026-12-22T14:40:00Z"},
                duplicate_decision=decision(entry, "same"),
            )
        ],
    )
    assert (
        clash.status_code == 409
        and clash.json()["items"][0]["conflicts"][0]["field"] == "occurrence"
    )


def test_a_stale_decision_returns_the_current_candidate(world):
    original = first_feeding(world)
    a, b = world.actor("parent-a"), world.actor("parent-b")
    seen = confirm(b, world, [bottle()]).json()["items"][0]["candidate"]
    assert seen["revision"] == 1
    corrected = a.post(
        f"/entries/{original['id']}/correct",
        {"journal_id": world.ids["main"], "expected_revision": 1, "values": {"amount_ml": 90}},
    )
    assert corrected.status_code == 200
    stale = confirm(b, world, [bottle(duplicate_decision=decision(seen, "same"))])
    assert stale.status_code == 409 and stale.json()["code"] == "stale_decision"
    assert stale.json()["items"][0]["candidate"]["revision"] == 2
    assert count(world, CareEntry) == 1 and count(world, CareEntryRevision) == 2


def test_a_decision_for_a_candidate_that_no_longer_applies_is_stale(world):
    original = first_feeding(world)
    b = world.actor("parent-b")
    far = {"at": "2026-12-22T11:00:00Z"}  # outside the 30 minute window of the candidate
    stale = confirm(
        b, world, [bottle(occurrence=far, duplicate_decision=decision(original, "same"))]
    )
    assert stale.status_code == 409 and stale.json()["code"] == "stale_decision"
    assert stale.json()["items"][0]["candidate"] is None


def test_the_server_asks_again_for_a_time_near_an_entry_even_after_the_client_moved_the_entry(
    world,
):
    # The review screen drops its duplicate question when the time is edited, so the server is the check that remains.
    original = first_feeding(world)
    b = world.actor("parent-b")
    world.clock.advance(minutes=20)
    near = {"at": "2026-12-22T15:10:00Z"}
    asked = confirm(b, world, [bottle(occurrence=near)], key="synthetic-moved-1")
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
    assert asked.json()["items"][0]["candidate"]["id"] == original["id"]
    assert count(world, CareEntry) == 1 and count(world, CareConfirmationReceipt) == 1
    # Moved to another day, the same item needs no decision and is saved.
    far = {"at": "2026-12-10T08:15:00Z"}
    saved = confirm(b, world, [bottle(occurrence=far)], key="synthetic-moved-1")
    assert saved.status_code == 201 and count(world, CareEntry) == 2


def test_the_same_parent_is_not_asked_about_their_own_entries_and_other_types_do_not_match(world):
    a = world.actor("parent-a")
    first_feeding(world)
    assert confirm(a, world, [bottle()]).status_code == 201
    assert confirm(world.actor("parent-b"), world, [{"type": "diaper"}]).status_code == 201


def test_two_items_may_not_complete_the_same_event(world):
    original = first_feeding(world)
    both = [
        bottle(duplicate_decision=decision(original, "same")),
        bottle(duplicate_decision=decision(original, "same")),
    ]
    refused = confirm(world.actor("parent-b"), world, both)
    assert refused.status_code == 422 and refused.json()["code"] == "duplicate_target"


def test_a_batch_with_one_open_decision_saves_nothing_so_the_client_resubmits_the_clear_items(
    world,
):
    original = first_feeding(world)
    b = world.actor("parent-b")
    batch = [{"type": "diaper"}, bottle()]
    asked = confirm(b, world, batch, key="synthetic-batch-1")
    assert asked.status_code == 409 and [p["index"] for p in asked.json()["items"]] == [1]
    assert count(world, CareEntry) == 1
    clear_only = confirm(b, world, [batch[0]], key="synthetic-batch-2")
    assert (
        clear_only.status_code == 201
        and original["id"] not in clear_only.json()["receipt"]["entry_ids"]
    )


# --- corrections ------------------------------------------------------------------------------


def test_corrections_append_history_merge_only_supplied_fields_and_guard_the_revision(world):
    entry = first_feeding(world, values={"kind": "bottle", "amount_ml": 100})
    b = world.actor("parent-b")
    path, journal = f"/entries/{entry['id']}/correct", world.ids["main"]
    fixed = b.post(
        path, {"journal_id": journal, "expected_revision": 1, "values": {"amount_ml": 105}}
    )
    assert fixed.status_code == 200
    assert (
        fixed.json()["values"] == {"kind": "bottle", "amount_ml": "105"}
        and fixed.json()["revision"] == 2
    )
    conflict = world.actor("parent-a").post(
        path, {"journal_id": journal, "expected_revision": 1, "note": "late"}
    )
    assert conflict.status_code == 409 and conflict.json()["code"] == "revision_conflict"
    assert (
        conflict.json()["current"]["revision"] == 2
        and conflict.json()["current"]["values"]["amount_ml"] == "105"
    )
    # A retry of the applied correction does not add history.
    assert (
        b.post(
            path, {"journal_id": journal, "expected_revision": 1, "values": {"amount_ml": 105}}
        ).status_code
        == 409
    )
    nothing = b.post(
        path, {"journal_id": journal, "expected_revision": 2, "values": {"amount_ml": 105}}
    )
    assert nothing.status_code == 422 and nothing.json()["code"] == "no_change"
    history = b.post(f"/entries/{entry['id']}/history", {"journal_id": journal}).json()["revisions"]
    assert [r["revision"] for r in history] == [1, 2] and history[1]["source"] == "typed_correction"
    assert history[0]["values"]["amount_ml"] == "100"


def test_a_correction_cannot_change_the_type_or_add_invalid_values(world):
    entry = first_feeding(world)
    a, journal = world.actor("parent-a"), world.ids["main"]
    path = f"/entries/{entry['id']}/correct"
    assert (
        a.post(
            path, {"journal_id": journal, "expected_revision": 1, "type": "diaper", "note": "x"}
        ).status_code
        == 422
    )
    assert (
        a.post(
            path, {"journal_id": journal, "expected_revision": 1, "values": {"kind": "wet"}}
        ).status_code
        == 422
    )
    assert (
        a.post(
            path, {"journal_id": journal, "expected_revision": 1, "values": {"amount_ml": None}}
        ).status_code
        == 422
    )
    assert count(world, CareEntryRevision) == 1


def test_an_explicit_timing_correction_moves_the_entry_on_the_timeline(world):
    entry = first_feeding(world)
    a, journal = world.actor("parent-a"), world.ids["main"]
    moved = a.post(
        f"/entries/{entry['id']}/correct",
        {
            "journal_id": journal,
            "expected_revision": 1,
            "occurrence": {"precision": "exact", "at": "2026-12-21T09:00:00Z"},
        },
    )
    assert moved.status_code == 200 and moved.json()["occurrence"]["source"] == "correction"
    assert timeline(a, world).json()["entries"] == []
    assert [e["id"] for e in timeline(a, world, day="2026-12-21").json()["entries"]] == [
        entry["id"]
    ]
    assert (
        timeline(a, world).json()["latest"]["id"] == entry["id"]
    )  # latest follows confirmation, not occurrence
    future = a.post(
        f"/entries/{entry['id']}/correct",
        {
            "journal_id": journal,
            "expected_revision": 2,
            "occurrence": {"at": "2026-12-23T09:00:00Z"},
        },
    )
    assert future.status_code == 422


# --- timeline ---------------------------------------------------------------------------------


def test_the_day_follows_the_journal_timezone_and_precisions_stay_explicit(world):
    world.clock.now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)  # 13:00 on the 23rd in Paris
    a = world.actor("parent-a")
    items = [
        {"type": "feeding", "occurrence": {"at": "2026-12-22T22:30:00Z"}},  # 23:30 Paris, the 22nd
        {"type": "diaper", "occurrence": {"at": "2026-12-22T23:30:00Z"}},  # 00:30 Paris, the 23rd
        {"type": "vaccine", "occurrence": {"precision": "date_only", "on": "2026-12-22"}},
        {"type": "mood", "occurrence": {"precision": "unknown"}, "values": {"mood": "calm"}},
    ]
    assert confirm(a, world, items).status_code == 201
    earlier = timeline(a, world, day="2026-12-22").json()
    assert [e["type"] for e in earlier["entries"]] == ["feeding"]
    assert [e["type"] for e in earlier["date_only"]] == ["vaccine"]
    assert (
        earlier["date_only"][0]["occurrence"]["on"] == "2026-12-22" and earlier["uncertain"] == []
    )
    today = timeline(a, world).json()
    assert today["day"] == today["today"] == "2026-12-23"
    assert [e["type"] for e in today["entries"]] == ["diaper"] and today["date_only"] == []
    assert [e["type"] for e in today["uncertain"]] == ["mood"]
    assert (
        today["uncertain"][0]["occurrence"]["at"] is None
        and today["uncertain"][0]["occurrence"]["on"] is None
    )


def test_a_backdated_entry_sits_at_its_time_and_is_not_the_latest_event(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(a, world, [{"type": "diaper"}])
    world.clock.advance(minutes=20)
    confirm(
        b,
        world,
        [
            {
                "type": "sleep",
                "occurrence": {"at": "2026-12-22T06:15:00Z"},
                "values": {"duration_min": 60},
            }
        ],
    )
    day = timeline(a, world).json()
    assert [e["type"] for e in day["entries"]] == ["sleep", "diaper"]
    # C10: "latest" is what happened last, not what was typed last.
    assert day["latest"]["type"] == "diaper"


def test_mobile_day_view_is_bounded_and_ordered(world):
    a = world.actor("parent-a")
    items = [
        {
            "type": "mood",
            "values": {"mood": "calm"},
            "occurrence": {"at": f"2026-12-22T0{h}:00:00Z"},
        }
        for h in (5, 3, 4)
    ]
    confirm(a, world, items)
    assert [e["occurrence"]["at"][11:13] for e in timeline(a, world).json()["entries"]] == [
        "03",
        "04",
        "05",
    ]


# --- audit, provisioning and isolation from other surfaces --------------------------------------


def test_success_and_denial_are_audited_without_values(world):
    a = world.actor("parent-a")
    saved = confirm(
        a,
        world,
        [bottle(note="synthetic-note-marker", values={"kind": "bottle", "amount_ml": 4242})],
    )
    world.actor("household").post("/timeline", {"journal_id": world.ids["main"]})
    with world.store() as db:
        rows = list(db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))))
    events = {r.event_type: r for r in rows}
    assert {"care.entries_confirmed", "care.access_denied"} <= set(events)
    confirmed = events["care.entries_confirmed"]
    assert confirmed.scope_key == "parents_child" and confirmed.entity_id == world.ids["main"]
    assert confirmed.metadata_json["entry_ids"] == [saved.json()["entries"][0]["id"]]
    text = " ".join(str(r.metadata_json) + str(r.before_json) + str(r.after_json) for r in rows)
    assert "synthetic-note-marker" not in text and "4242" not in text


def test_operator_functions_validate_and_never_reactivate(world):
    with world.store.begin() as db:
        with pytest.raises(ValueError):
            ops.create_journal(db, timezone="Mars/Olympus")
        main = uuid.UUID(world.ids["main"])
        with pytest.raises(ValueError):
            ops.add_member(db, main, db.get(User, world.ids["household"]))  # lacks the parent scope
        with pytest.raises(ValueError):
            ops.add_member(db, main, db.get(User, world.ids["parent-a"]))  # already a member
        revoked = ops.revoke_member(db, main, db.get(User, world.ids["parent-a"]))
        assert revoked.active is False and revoked.ended_at is not None
        with pytest.raises(ValueError):
            ops.revoke_member(db, main, db.get(User, world.ids["parent-a"]))
        with pytest.raises(ValueError):
            ops.add_member(db, main, db.get(User, world.ids["parent-a"]))


def test_no_other_application_module_reads_the_journal_tables():
    app_dir = Path(__file__).parents[1] / "app"
    names = re.compile(
        r"\bCare(?:Journal|JournalMember|Entry|EntryRevision|ConfirmationReceipt)\b|\bcare_(?:journals|journal_members|entries|entry_revisions|confirmation_receipts)\b"
    )
    offenders = [
        p.name
        for p in app_dir.glob("*.py")
        if not p.name.startswith("care_")
        and p.name not in {"models.py", "runtime_role.py"}
        and names.search(p.read_text())
    ]
    assert offenders == [], "search, memory, answers and other surfaces must not read the journal"


# --- review findings on PR #168 ---------------------------------------------------------------


def care_events(world, name):
    with world.store() as db:
        return list(db.scalars(select(AuditEvent).where(AuditEvent.event_type == name)))


def assert_ids_only(rows):
    text = " ".join(str(r.metadata_json) + str(r.before_json) + str(r.after_json) for r in rows)
    assert "synthetic-note-marker" not in text and "4242" not in text and "amount_ml" not in text


@pytest.mark.parametrize(
    "case", ["decision_required", "stale_decision", "conflicts_require_review"]
)
def test_confirm_review_409_is_audited_with_ids_only(world, case):
    original = first_feeding(
        world, note="synthetic-note-marker", values={"kind": "bottle", "amount_ml": 4242}
    )
    a, b = world.actor("parent-a"), world.actor("parent-b")
    world.clock.advance(minutes=10)
    item = bottle(values={"kind": "bottle", "amount_ml": 4242})
    if case == "stale_decision":
        seen = confirm(b, world, [item]).json()["items"][0]["candidate"]
        corrected = a.post(
            f"/entries/{original['id']}/correct",
            {"journal_id": world.ids["main"], "expected_revision": 1, "values": {"amount_ml": 90}},
        )
        assert corrected.status_code == 200
        item = {**item, "duplicate_decision": decision(seen, "same")}
    elif case == "conflicts_require_review":
        item = {
            **bottle(values={"kind": "bottle", "amount_ml": 1}),
            "duplicate_decision": decision(original, "same"),
        }
    before = len(care_events(world, "care.confirm_review_read"))
    response = confirm(b, world, [item])
    assert response.status_code == 409 and response.json()["code"] == case
    events = care_events(world, "care.confirm_review_read")
    assert len(events) == before + 1
    assert events[-1].metadata_json["entry_ids"] == [original["id"]]
    assert events[-1].metadata_json["codes"] == [case]
    assert_ids_only(events)


def test_confirm_replay_200_is_audited_with_ids_only(world):
    a = world.actor("parent-a")
    saved = confirm(a, world, [bottle(note="synthetic-note-marker")], key="synthetic-key-1")
    assert saved.status_code == 201
    assert care_events(world, "care.confirm_replayed") == []
    again = confirm(a, world, [bottle(note="synthetic-note-marker")], key="synthetic-key-1")
    assert again.status_code == 200 and again.json()["replayed"] is True
    (event,) = care_events(world, "care.confirm_replayed")
    assert event.metadata_json["entry_ids"] == [saved.json()["entries"][0]["id"]]
    assert event.scope_key == "parents_child" and event.entity_id == world.ids["main"]
    assert_ids_only([event])


def test_correct_revision_conflict_409_is_audited_with_ids_only(world):
    entry = first_feeding(world, note="synthetic-note-marker")
    path, journal = f"/entries/{entry['id']}/correct", world.ids["main"]
    fixed = world.actor("parent-b").post(
        path, {"journal_id": journal, "expected_revision": 1, "values": {"amount_ml": 105}}
    )
    assert fixed.status_code == 200
    stale = world.actor("parent-a").post(
        path, {"journal_id": journal, "expected_revision": 1, "note": "late"}
    )
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    (event,) = care_events(world, "care.revision_conflict_read")
    assert event.metadata_json["entry_ids"] == [entry["id"]]
    assert_ids_only([event])


def test_an_audit_write_failure_releases_no_content_and_stores_nothing(world, monkeypatch):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    original = first_feeding(world, note="synthetic-note-marker")
    earlier = bottle(occurrence={"at": "2026-12-22T10:00:00Z"})
    assert confirm(a, world, [earlier], key="synthetic-key-2").status_code == 201
    stored = (
        count(world, CareEntry),
        count(world, CareEntryRevision),
        count(world, CareConfirmationReceipt),
    )
    real = identity.audit

    def failing(db, event, *args, **kwargs):
        if event.startswith("care."):
            raise OperationalError("insert", {}, Exception("synthetic audit failure"))
        return real(db, event, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    world.clock.advance(minutes=10)
    path, journal = f"/entries/{original['id']}/correct", world.ids["main"]
    results = [
        confirm(b, world, [bottle()]),  # review 409
        confirm(a, world, [earlier], key="synthetic-key-2"),  # replay 200
        confirm(b, world, [bottle(occurrence={"at": "2026-12-22T09:00:00Z"})]),  # would store
        a.post(path, {"journal_id": journal, "expected_revision": 9, "note": "x"}),  # 409
        a.post(path, {"journal_id": journal, "expected_revision": 1, "values": {"amount_ml": 77}}),
    ]
    for response in results:
        assert response.status_code == 503
        assert "synthetic-note-marker" not in response.text and "entries" not in response.json()
    assert (
        count(world, CareEntry),
        count(world, CareEntryRevision),
        count(world, CareConfirmationReceipt),
    ) == stored


@pytest.mark.parametrize("kind", ["confirm", "correct"])
def test_a_date_only_occurrence_after_today_is_refused_except_for_appointments(world, kind):
    a, journal = world.actor("parent-a"), world.ids["main"]
    # 22 December 15:00 UTC is 16:00 in Paris: 23 December is tomorrow there, 22 December is today.
    tomorrow = {"precision": "date_only", "on": "2026-12-23"}
    today = {"precision": "date_only", "on": "2026-12-22"}
    if kind == "confirm":
        refused = confirm(a, world, [{"type": "diaper", "occurrence": tomorrow}])
        assert refused.status_code == 422 and refused.json()["code"] == "occurrence_in_future"
        assert count(world, CareEntry) == 0
        assert confirm(a, world, [{"type": "diaper", "occurrence": today}]).status_code == 201
        visit = {"type": "appointment", "values": {"title": "Synthetic visit"}}
        assert confirm(a, world, [{**visit, "occurrence": tomorrow}]).status_code == 201
    else:
        entry = confirm(a, world, [{"type": "diaper"}]).json()["entries"][0]
        path = f"/entries/{entry['id']}/correct"
        refused = a.post(
            path, {"journal_id": journal, "expected_revision": 1, "occurrence": tomorrow}
        )
        assert refused.status_code == 422 and refused.json()["code"] == "occurrence_in_future"
        assert count(world, CareEntryRevision) == 1
        fine = a.post(path, {"journal_id": journal, "expected_revision": 1, "occurrence": today})
        assert fine.status_code == 200


def test_today_for_date_only_follows_the_journal_timezone(world):
    # 23:30 UTC on 22 December is already 23 December in Paris.
    world.clock.now = datetime(2026, 12, 22, 23, 30, tzinfo=UTC)
    on = {"precision": "date_only", "on": "2026-12-23"}
    saved = confirm(world.actor("parent-a"), world, [{"type": "diaper", "occurrence": on}])
    assert saved.status_code == 201


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31", "1999-12-31", "2101-01-01"])
def test_extreme_timeline_days_are_a_422_not_a_500(world, day):
    response = timeline(world.actor("parent-a"), world, day=day)
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}


@pytest.mark.parametrize("on", ["0001-01-01", "9999-12-31"])
def test_extreme_date_only_values_are_a_422_not_a_500(world, on):
    visit = {"type": "appointment", "values": {"title": "Synthetic visit"}}
    response = confirm(
        world.actor("parent-a"),
        world,
        [{**visit, "occurrence": {"precision": "date_only", "on": on}}],
    )
    assert response.status_code == 422 and response.json() == {"detail": "Invalid request"}
    assert count(world, CareEntry) == 0


# --- C4: void, explicit clearing and adding a missing value ------------------------------------


def void_body(world, revision, reason="synthetic-void-reason"):
    return {"journal_id": world.ids["main"], "expected_revision": revision, "reason": reason}


def medicine(**changes):
    return {
        "type": "medicine",
        "values": {"kind": "medicine", "name": "synthetic-syrup", "amount": 5, "unit": "ml"},
        **changes,
    }


def test_a_voided_entry_leaves_timeline_latest_and_duplicate_checks_but_stays_in_history(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(a, world, [medicine(note="synthetic-note-marker")])
    assert saved.status_code == 201
    entry = saved.json()["entries"][0]
    voided = b.post(f"/entries/{entry['id']}/void", void_body(world, 1))
    assert voided.status_code == 200 and voided.json()["voided"] is True
    journal = {"journal_id": world.ids["main"]}
    for actor in (a, b):
        day = timeline(actor, world).json()
        assert day["entries"] == [] and day["latest"] is None
        assert [e["id"] for e in day["voided"]] == [entry["id"]]
        assert day["voided"][0]["void_reason"] == "synthetic-void-reason"
        history = actor.post(f"/entries/{entry['id']}/history", journal).json()["revisions"]
        assert [r["source"] for r in history] == ["typed_entry", "typed_void"]
        assert history[0]["values"]["name"] == "synthetic-syrup" and history[0]["voided"] is False
        assert history[1]["voided"] is True and history[1]["void_reason"] == "synthetic-void-reason"
        assert actor.post(f"/entries/{entry['id']}/read", journal).status_code == 404
    # The other parent's identical entry is not offered the voided one as a duplicate.
    again = confirm(b, world, [medicine()])
    assert again.status_code == 201 and again.json()["entries"][0]["id"] != entry["id"]
    # The live entry of the other parent is still offered as a duplicate.
    assert confirm(a, world, [medicine()]).status_code == 409
    draft = b.post("/draft", {**journal, "text": "vitamin", "language": "en"})
    assert draft.status_code == 200


def test_a_voided_entry_takes_no_further_revision_and_needs_a_reason_and_current_revision(world):
    entry = first_feeding(world)
    a, journal = world.actor("parent-a"), world.ids["main"]
    path = f"/entries/{entry['id']}/void"
    for reason in ("", "   ", "x" * 201):
        assert a.post(path, void_body(world, 1, reason)).status_code == 422
    stale = a.post(path, void_body(world, 2))
    assert stale.status_code == 409 and stale.json()["code"] == "revision_conflict"
    assert a.post(path, {**void_body(world, 1), "type": "diaper"}).status_code == 422
    assert count(world, CareEntryRevision) == 1
    assert a.post(path, void_body(world, 1)).status_code == 200
    again = a.post(path, void_body(world, 2))
    assert again.status_code == 409 and again.json()["code"] == "entry_voided"
    fixed = a.post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": journal, "expected_revision": 2, "note": "late"},
    )
    assert fixed.status_code == 409 and fixed.json()["code"] == "entry_voided"
    assert count(world, CareEntryRevision) == 2


def test_a_value_and_a_note_can_be_cleared_explicitly_and_a_missing_value_added(world):
    entry = first_feeding(
        world, note="synthetic-note-marker", values={"kind": "bottle", "amount_ml": 100}
    )
    a, journal = world.actor("parent-a"), world.ids["main"]
    path = f"/entries/{entry['id']}/correct"
    cleared = a.post(
        path,
        {
            "journal_id": journal,
            "expected_revision": 1,
            "clear_values": ["amount_ml"],
            "clear_note": True,
        },
    )
    assert cleared.status_code == 200
    assert cleared.json()["values"] == {"kind": "bottle"} and cleared.json()["note"] is None
    history = a.post(f"/entries/{entry['id']}/history", {"journal_id": journal}).json()["revisions"]
    assert history[0]["values"]["amount_ml"] == "100"
    assert history[0]["note"] == "synthetic-note-marker"


def test_a_missing_value_can_be_added_to_an_existing_entry(world):
    entry = first_feeding(world, values={"kind": "bottle"})
    a, journal = world.actor("parent-a"), world.ids["main"]
    added = a.post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": journal, "expected_revision": 1, "values": {"duration_min": 15}},
    )
    assert added.status_code == 200
    assert added.json()["values"] == {"kind": "bottle", "duration_min": 15}


@pytest.mark.parametrize(
    "change",
    [
        {"clear_values": ["nonsense"]},
        {"clear_values": ["amount_ml"], "values": {"amount_ml": 90}},
        {"clear_note": True, "note": "both"},
        {"clear_values": []},
        {"clear_values": ["kind", "kind"]},
        {"clear_note": False},
    ],
)
def test_clearing_refuses_unknown_fields_contradictions_and_empty_requests(world, change):
    entry = first_feeding(world, note="synthetic-note-marker")
    response = world.actor("parent-a").post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": world.ids["main"], "expected_revision": 1, **change},
    )
    assert response.status_code == 422
    assert count(world, CareEntryRevision) == 1


def test_a_required_value_cannot_be_cleared(world):
    a = world.actor("parent-a")
    saved = confirm(a, world, [{"type": "observation", "values": {"text": "synthetic"}}])
    entry = saved.json()["entries"][0]
    response = a.post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": world.ids["main"], "expected_revision": 1, "clear_values": ["text"]},
    )
    assert response.status_code == 422 and count(world, CareEntryRevision) == 1


def test_void_and_clearing_are_audited_with_ids_only(world):
    a = world.actor("parent-a")
    saved = confirm(
        a,
        world,
        [bottle(note="synthetic-note-marker", values={"kind": "bottle", "amount_ml": 4242})],
    )
    entry = saved.json()["entries"][0]
    cleared = a.post(
        f"/entries/{entry['id']}/correct",
        {"journal_id": world.ids["main"], "expected_revision": 1, "clear_note": True},
    )
    assert cleared.status_code == 200
    assert a.post(f"/entries/{entry['id']}/void", void_body(world, 2)).status_code == 200
    (event,) = care_events(world, "care.entry_voided")
    assert event.metadata_json["entry_ids"] == [entry["id"]]
    assert event.metadata_json["revision"] == 3
    rows = event, *care_events(world, "care.entry_corrected")
    assert_ids_only(rows)
    assert "synthetic-void-reason" not in " ".join(str(r.metadata_json) for r in rows)


# --- C10 latest means last happened, C11 truncation, C9 the same parent's double medicine -----------


def at(minutes_ago):
    return {"at": (START - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")}


def test_latest_is_the_last_event_that_happened_and_is_given_per_type(world):
    a = world.actor("parent-a")
    confirm(a, world, [bottle(occurrence=at(60))])  # fed 14:00Z, typed first
    confirm(a, world, [{"type": "diaper", "occurrence": at(30)}])
    world.clock.advance(minutes=5)
    # A late entry typed last about this morning must not replace the real last feed.
    late = confirm(
        a, world, [bottle(occurrence=at(600), values={"kind": "bottle", "amount_ml": 90})]
    )
    assert late.status_code == 201
    day = timeline(a, world).json()
    assert day["latest"]["type"] == "diaper"  # 14:30Z is the most recent occurrence of all
    last = day["latest_by_type"]
    assert set(last) == {"feeding", "diaper"}
    assert last["feeding"]["occurrence"]["at"] == "2026-12-22T14:00:00Z"
    assert last["feeding"]["values"]["amount_ml"] == "120"
    assert last["diaper"]["occurrence"]["at"] == "2026-12-22T14:30:00Z"


def test_latest_skips_future_appointments_unknown_times_and_voided_entries(world):
    a = world.actor("parent-a")
    confirm(a, world, [{"type": "mood", "values": {"mood": "calm"}, "occurrence": at(120)}])
    confirm(a, world, [{"type": "appointment", "occurrence": {"at": "2026-12-22T17:00:00Z"}}])
    confirm(a, world, [{"type": "diaper", "occurrence": {"precision": "unknown"}}])
    gone = confirm(a, world, [{"type": "sleep", "occurrence": at(10)}]).json()["entries"][0]
    assert a.post(f"/entries/{gone['id']}/void", void_body(world, 1)).status_code == 200
    day = timeline(a, world).json()
    assert day["latest"]["type"] == "mood" and set(day["latest_by_type"]) == {"mood"}


def test_a_date_only_entry_counts_from_the_start_of_its_day(world):
    a = world.actor("parent-a")
    today = {"precision": "date_only", "on": "2026-12-22"}
    confirm(a, world, [{"type": "vaccine", "occurrence": today}])
    confirm(a, world, [{"type": "diaper", "occurrence": at(30)}])
    day = timeline(a, world).json()
    assert day["latest"]["type"] == "diaper"
    assert set(day["latest_by_type"]) == {"vaccine", "diaper"}


def test_a_list_that_hits_its_limit_says_so_and_a_short_day_does_not(world, monkeypatch):
    from app import care_journal

    monkeypatch.setattr(care_journal, "LIST_LIMIT", 3)
    a = world.actor("parent-a")
    mood = {"type": "mood", "values": {"mood": "calm"}}
    confirm(a, world, [{**mood, "occurrence": at(m)} for m in (50, 40, 30)])
    short = timeline(a, world).json()
    assert short["truncated"] == {
        "entries": False,
        "date_only": False,
        "uncertain": False,
        "voided": False,
    }
    confirm(a, world, [{**mood, "occurrence": at(20)}])
    full = timeline(a, world).json()
    assert len(full["entries"]) == 3
    assert full["truncated"]["entries"] is True and full["truncated"]["date_only"] is False


def test_each_list_reports_its_own_truncation(world, monkeypatch):
    from app import care_journal

    monkeypatch.setattr(care_journal, "LIST_LIMIT", 2)
    a = world.actor("parent-a")
    dated = {"precision": "date_only", "on": "2026-12-22"}
    confirm(
        a,
        world,
        [{"type": "vaccine", "occurrence": dated}, {"type": "growth", "occurrence": dated}],
    )
    assert timeline(a, world).json()["truncated"]["date_only"] is False
    confirm(a, world, [{"type": "milestone", "values": {"text": "synthetic"}, "occurrence": dated}])
    day = timeline(a, world).json()
    assert day["truncated"]["date_only"] is True and day["truncated"]["entries"] is False
    assert len(day["date_only"]) == 2


def pass_time(world, minutes, *slugs):
    """Advance the clock in steps shorter than the idle limit, keeping the named sessions alive."""
    while minutes > 0:
        step = min(minutes, 20)
        world.clock.advance(minutes=step)
        minutes -= step
        for slug in slugs:
            assert timeline(world.actor(slug), world).status_code == 200


def named(name=None):
    return {"type": "medicine", "values": {"kind": "medicine", **({"name": name} if name else {})}}


def test_the_same_parent_is_asked_about_the_same_medicine_within_four_hours(world):
    a = world.actor("parent-a")
    first = confirm(a, world, [named("synthetic-syrup")]).json()["entries"][0]
    pass_time(world, 239, "parent-a")
    asked = confirm(a, world, [named("Synthetic-Syrup ")], key="synthetic-twice")
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
    (problem,) = asked.json()["items"]
    assert problem["candidate"]["id"] == first["id"]
    assert count(world, CareEntry) == 1
    # The parent can still say it is another dose, with the same key; nothing was consumed.
    other = {**named("Synthetic-Syrup "), "duplicate_decision": decision(first, "different")}
    again = confirm(a, world, [other], key="synthetic-twice")
    assert again.status_code == 201 and again.json()["entries"][0]["id"] != first["id"]
    assert count(world, CareEntry) == 2


def test_the_same_parent_can_confirm_the_repeat_as_the_same_entry(world):
    a = world.actor("parent-a")
    first = confirm(a, world, [named("synthetic-syrup")]).json()["entries"][0]
    pass_time(world, 20, "parent-a")
    same = {**named("synthetic-syrup"), "duplicate_decision": decision(first, "same")}
    merged = confirm(a, world, [same])
    assert merged.status_code == 201 and merged.json()["entries"][0]["id"] == first["id"]
    assert count(world, CareEntry) == 1


def test_after_four_hours_or_for_another_medicine_the_same_parent_is_not_asked(world):
    a = world.actor("parent-a")
    confirm(a, world, [named("synthetic-syrup")])
    assert confirm(a, world, [named("synthetic-other")]).status_code == 201
    pass_time(world, 241, "parent-a")
    assert confirm(a, world, [named("synthetic-syrup")]).status_code == 201


def test_the_same_medicine_under_another_name_still_asks_the_same_parent(world):
    """Spec 129: names are kept now, so a brand and its substance must still meet in the duplicate question."""
    a = world.actor("parent-a")
    confirm(a, world, [named("Doliprane")])
    pass_time(world, 120, "parent-a")
    asked = confirm(a, world, [named("paracétamol")])
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
    assert confirm(a, world, [named("Nurofen")]).status_code == 201


def test_the_window_is_measured_on_the_occurrence_so_a_backdated_repeat_asks(world):
    a = world.actor("parent-a")
    confirm(a, world, [named("synthetic-syrup")])  # 15:00Z
    far = {**named("synthetic-syrup"), "occurrence": at(5 * 60)}  # 10:00Z, 5 hours before
    assert confirm(a, world, [far]).status_code == 201
    near = {**named("synthetic-syrup"), "occurrence": at(3 * 60)}  # 12:00Z, 3 hours before
    asked = confirm(a, world, [near])
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"


@pytest.mark.parametrize(
    ("first", "second"), [("synthetic-syrup", None), (None, "synthetic-syrup"), (None, None)]
)
def test_a_missing_medicine_name_on_either_side_asks(world, first, second):
    a = world.actor("parent-a")
    confirm(a, world, [named(first)])
    pass_time(world, 90, "parent-a")
    asked = confirm(a, world, [named(second)])
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"


def test_only_medicine_is_questioned_for_the_same_parent(world):
    a = world.actor("parent-a")
    assert confirm(a, world, [{"type": "mood", "values": {"mood": "calm"}}]).status_code == 201
    assert confirm(a, world, [{"type": "mood", "values": {"mood": "calm"}}]).status_code == 201


def test_the_other_parent_is_asked_about_the_same_medicine_within_four_hours(world):
    """Spec 130, owner decision of 28 December 2026: both parents, four hours, a question and nothing else."""
    a, b = world.actor("parent-a"), world.actor("parent-b")
    first = confirm(a, world, [named("Doliprane")]).json()["entries"][0]
    pass_time(world, 60, "parent-a", "parent-b")
    # Another medicine is not asked once the thirty minutes of the general rule are over.
    assert confirm(b, world, [named("synthetic-other")]).status_code == 201
    pass_time(world, 179, "parent-a", "parent-b")  # 3 h 59 after the first dose
    asked = confirm(b, world, [named("paracetamol")], key="synthetic-both")
    assert asked.status_code == 409 and asked.json()["code"] == "decision_required"
    (problem,) = asked.json()["items"]
    assert problem["candidate"]["id"] == first["id"]
    assert count(world, CareEntry) == 2  # nothing was saved or merged by asking
    new = {**named("paracetamol"), "duplicate_decision": decision(first, "different")}
    saved = confirm(b, world, [new], key="synthetic-both")
    assert saved.status_code == 201 and saved.json()["entries"][0]["id"] != first["id"]
    assert count(world, CareEntry) == 3


def test_the_other_parent_can_say_it_is_the_same_dose(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    first = confirm(a, world, [named("Doliprane")]).json()["entries"][0]
    pass_time(world, 90, "parent-a", "parent-b")
    same = {**named("Doliprane"), "duplicate_decision": decision(first, "same")}
    merged = confirm(b, world, [same])
    assert merged.status_code == 201 and merged.json()["entries"][0]["id"] == first["id"]
    assert count(world, CareEntry) == 1


def test_after_four_hours_the_other_parent_is_not_asked(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(a, world, [named("Doliprane")])
    pass_time(world, 241, "parent-a", "parent-b")
    assert confirm(b, world, [named("Doliprane")]).status_code == 201


@pytest.mark.parametrize(("first", "second"), [("Doliprane", None), (None, "Doliprane")])
def test_a_missing_name_asks_the_other_parent_too(world, first, second):
    confirm(world.actor("parent-a"), world, [named(first)])
    pass_time(world, 120, "parent-a", "parent-b")
    assert confirm(world.actor("parent-b"), world, [named(second)]).status_code == 409


def test_a_dose_typed_in_late_is_compared_with_a_later_one_of_the_other_parent(world):
    confirm(world.actor("parent-a"), world, [named("Doliprane")])  # 15:00Z
    earlier = {**named("Doliprane"), "occurrence": at(3 * 60)}  # 12:00Z
    assert confirm(world.actor("parent-b"), world, [earlier]).status_code == 409


def test_within_thirty_minutes_the_other_parent_is_asked_about_any_medicine_as_before(world):
    confirm(world.actor("parent-a"), world, [named("synthetic-syrup")])
    pass_time(world, 29, "parent-a", "parent-b")
    assert confirm(world.actor("parent-b"), world, [named("synthetic-other")]).status_code == 409


def test_other_entry_types_keep_the_thirty_minutes(world):
    first_feeding(world)
    pass_time(world, 31, "parent-a", "parent-b")
    assert confirm(world.actor("parent-b"), world, [bottle()]).status_code == 201


def test_the_closest_dose_of_either_parent_is_the_one_asked_about(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(a, world, [named("Doliprane")])
    pass_time(world, 245, "parent-a", "parent-b")
    near = confirm(b, world, [named("Doliprane")]).json()["entries"][0]
    pass_time(world, 40, "parent-a", "parent-b")
    asked = confirm(a, world, [named("Doliprane")])
    assert asked.status_code == 409
    assert asked.json()["items"][0]["candidate"]["id"] == near["id"]


def test_a_voided_medicine_is_not_offered_to_the_same_parent(world):
    a = world.actor("parent-a")
    mistaken = confirm(a, world, [named("synthetic-syrup")]).json()["entries"][0]
    assert a.post(f"/entries/{mistaken['id']}/void", void_body(world, 1)).status_code == 200
    assert confirm(a, world, [named("synthetic-syrup")]).status_code == 201


def test_the_draft_shows_the_same_parents_earlier_medicine(world):
    a = world.actor("parent-a")
    first = confirm(a, world, [named()]).json()["entries"][0]
    pass_time(world, 25, "parent-a")
    body = {"journal_id": world.ids["main"], "text": "gave paracetamol 5 ml", "language": "en"}
    (proposal,) = a.post("/draft", body).json()["proposals"]
    assert proposal["type"] == "medicine" and proposal["status"] == "clear"
    assert proposal["possible_duplicate"]["id"] == first["id"]
