"""Spec 143 through the real application on SQLite: the draft with a local model, and the owner's choice of it.

The relay is replaced by an invented one; its own behaviour is in ``test_care_model_relay.py``.
"""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import hashlib
import json
import uuid

import pytest
from sqlalchemy import select
from test_care_journal import clock, confirm, world  # noqa: F401

from app import care_model, care_types
from app import care_model_wire as wire
from app import care_provisioning as ops
from app.config import settings
from app.models import AuditEvent, User

NAME, DIGEST = "qwen4:synthetic", "a" * 64
STAMP = hashlib.sha256(
    b"no-stamp"
).hexdigest()  # what a database without PostgreSQL's numbers gives
MODEL = {
    "name": NAME, "digest": DIGEST, "size": 1000, "parameters": "35B", "quantization": "Q4_K_M",
    "loaded": True, "always_thinks": False,
}  # fmt: skip
TEXT = "bottle 180 ml at 9:30 wet diaper synthetic-draft-marker"
EVENTS = [
    {
        "quote": "bottle 180 ml at 9:30",
        "type": "feeding",
        "happened": "yes",
        "amount": 180,
        "unit": "ml",
        "time": "09:30",
    },
    {
        "quote": "wet diaper synthetic-draft-marker",
        "type": "diaper",
        "happened": "yes",
        "kind": "wet",
    },
]


class Relay:
    def __init__(self):
        self.calls, self.models = [], [MODEL]
        self.selected = {"name": NAME, "digest": DIGEST, "stamp": STAMP}
        self.events, self.error, self.during = EVENTS, None, lambda: None
        self.lost = self.unreachable = False  # the answer to a change, or everything after it
        self.late = None  # a change that is still under way when its answer is given up
        self.made, self.ended = set(), set()

    def ask(self, method, path, payload, limit, seconds):
        if not settings.childcare_model_enabled:
            raise wire.Unavailable("off")
        self.calls.append((path, payload))
        self.during()
        if path == "/settle":
            if self.unreachable:
                raise wire.Unavailable("failed")
            made = payload["attempt"] in self.made
            if not made:
                self.ended.add(payload["attempt"])
            return {"made": made, "selected": self.selected}
        if self.error:
            raise wire.Unavailable(self.error)
        if path == "/models":
            return {"models": self.models, "selected": self.selected}
        if path == "/select":
            if self.late is not None:
                self.late = dict(payload)
                raise wire.Unavailable("slow")
            self.change(dict(payload))
            if self.lost:
                raise wire.Unavailable("slow")
            return {"selected": self.selected}
        return {"model": NAME, "events": self.events, "seconds": 2.4}

    def change(self, payload):
        attempt = payload.pop("attempt")
        if attempt not in self.ended:
            self.made.add(attempt)
            self.selected = payload or None


@pytest.fixture
def relay(monkeypatch):
    fake = Relay()
    monkeypatch.setattr(settings, "childcare_model_enabled", True)
    monkeypatch.setattr(care_model, "ask", fake.ask)
    return fake


def draft(actor, world, text=TEXT, **more):
    return actor.post(
        "/draft", {"journal_id": world.ids["main"], "text": text, "language": "en", **more}
    )


def test_the_model_reads_and_the_parent_still_saves(world, relay):
    a = world.actor("parent-a")
    response = draft(a, world)
    assert response.status_code == 200
    body = response.json()
    assert body["reader"] == {"mode": "model", "model": NAME, "reason": None, "seconds": 2.4}
    assert [(p["type"], p["status"]) for p in body["proposals"]] == [
        ("feeding", "clear"),
        ("diaper", "clear"),
    ]
    # Nothing was saved, and neither the text nor the model's answer is anywhere.
    timeline = a.post("/timeline", {"journal_id": world.ids["main"]}).json()
    assert timeline["entries"] == []
    with world.store() as db:
        rows = list(db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))))
    kept = " ".join(f"{r.metadata_json} {r.before_json} {r.after_json}" for r in rows)
    assert "synthetic-draft-marker" not in kept and "180" not in kept
    assert (
        next(r for r in rows if r.event_type == "care.draft_proposed").metadata_json["reader"][
            "model"
        ]
        == NAME
    )
    (call,) = relay.calls
    assert call == (
        "/read",
        {"now": "2026-12-22 16:00", "text": TEXT, "model": None, "stamp": STAMP},
    )


@pytest.mark.parametrize("reason", ["none", "changed", "restored", "busy", "slow", "failed"])
def test_without_the_model_the_rules_answer_and_say_why(world, relay, reason):
    relay.error = reason
    body = draft(world.actor("parent-a"), world, "wet diaper at 9:00").json()
    assert body["reader"] == {"mode": "rules", "model": None, "reason": reason, "seconds": None}
    assert body["proposals"][0]["type"] == "diaper"


@pytest.mark.parametrize(
    "events", [[], [{"quote": "never written", "type": "sleep", "happened": "yes"}], "text", None]
)
def test_a_useless_answer_falls_back_to_the_rules(world, relay, events):
    relay.events = events
    body = draft(world.actor("parent-a"), world, "wet diaper at 9:00").json()
    assert body["reader"]["reason"] == "failed" and body["proposals"][0]["type"] == "diaper"


def test_the_parent_can_skip_the_model_and_an_installation_without_it_never_asks(
    world, relay, monkeypatch
):
    a = world.actor("parent-a")
    assert draft(a, world, "wet diaper", reader="rules").json()["reader"] is None
    monkeypatch.setattr(settings, "childcare_model_enabled", False)
    assert draft(a, world, "wet diaper").json()["reader"] is None
    assert relay.calls == []
    assert draft(a, world, "wet diaper", reader="cloud").status_code == 422


def test_a_stranger_never_reaches_the_model(world, relay):
    for slug in ("household", "admin", "parent-c", "parent-x"):
        assert draft(world.actor(slug), world).status_code == 403
    assert relay.calls == []


def test_access_withdrawn_while_the_model_reads_shows_nothing(world, relay):
    def revoke():
        with world.store.begin() as db:
            ops.revoke_member(db, uuid.UUID(world.ids["main"]), db.get(User, world.ids["parent-r"]))

    parent = world.actor("parent-r")
    relay.during = revoke
    response = draft(parent, world)
    assert response.status_code == 403 and "proposals" not in response.json()


def test_a_likely_duplicate_is_still_found(world, relay):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(
        b,
        world,
        [{"type": "diaper", "occurrence": {"precision": "exact"}, "values": {"kind": "wet"}}],
    )
    assert saved.status_code == 201
    relay.events = [{"quote": "wet diaper", "type": "diaper", "happened": "yes", "kind": "wet"}]
    (proposal,) = draft(a, world, "wet diaper").json()["proposals"]
    assert proposal["possible_duplicate"]["type"] == "diaper"


# --- the settings ---


def setting(actor, path, **body):
    return actor.client.post(
        "/api/v1/childcare-model" + path,
        json={"scope": "technical_admin", **body},
        headers=actor.headers,
    )


def test_only_an_administrator_sees_tries_or_chooses(world, relay):
    for slug in ("parent-a", "household"):
        actor = world.actor(slug)
        assert setting(actor, "/read").status_code == 403
        assert setting(actor, "/select", name=NAME, digest=DIGEST).status_code == 403
        assert setting(actor, "/try", name=NAME, digest=DIGEST).status_code == 403
    admin = world.actor("admin")
    for path in ("/read", "/select", "/try"):
        body = {
            "scope": "technical_admin",
            **({} if path == "/read" else {"name": NAME, "digest": DIGEST}),
        }
        assert (
            admin.client.post("/api/v1/childcare-model" + path, json=body).status_code == 403
        )  # no CSRF token
    assert relay.calls == []


def test_the_list_follows_the_computer(world, relay):
    admin = world.actor("admin")
    assert setting(admin, "/read").json() == {
        "state": "ready", "models": [MODEL], "selected": {"name": NAME, "digest": DIGEST},
    }  # fmt: skip
    relay.models = [MODEL, {**MODEL, "name": "brand/new:12b", "digest": "c" * 64}]
    assert len(setting(admin, "/read").json()["models"]) == 2
    relay.models = [
        {**MODEL, "digest": "d" * 64}
    ]  # pulled again: another version under the same name
    assert setting(admin, "/read").json()["state"] == "changed"
    relay.models, relay.selected = [MODEL], {"name": NAME, "digest": DIGEST, "stamp": "9" * 64}
    restored = setting(admin, "/read").json()
    assert restored["state"] == "restored" and restored["selected"] == {
        "name": NAME,
        "digest": DIGEST,
    }
    relay.selected = None
    assert setting(admin, "/read").json()["state"] == "none"
    relay.error = "failed"
    assert setting(admin, "/read").json() == {"state": "failed", "models": [], "selected": None}


def test_choosing_is_audited_and_the_rules_alone_can_be_chosen(world, relay):
    admin = world.actor("admin")
    assert setting(admin, "/select", name=NAME, digest=DIGEST).json()["state"] == "ready"
    assert relay.selected["stamp"] == STAMP
    assert setting(admin, "/select", name=None, digest=None).json()["state"] == "none"
    relay.error = "changed"
    refused = setting(admin, "/select", name=NAME, digest=DIGEST)
    assert refused.status_code == 409 and refused.json()["code"] == "changed"
    with world.store() as db:
        rows = [
            (r.event_type, r.result_status, r.metadata_json.get("name"))
            for r in db.scalars(
                select(AuditEvent)
                .where(AuditEvent.event_type.like("childcare_model.%"))
                .order_by(AuditEvent.occurred_at)
            )
        ]
    assert sorted(rows, key=str) == sorted(
        [
            ("childcare_model.choice_requested", "success", NAME),
            ("childcare_model.chosen", "success", NAME),
            ("childcare_model.choice_requested", "success", None),
            ("childcare_model.chosen", "success", None),
            ("childcare_model.choice_requested", "success", NAME),
            ("childcare_model.choice_failed", "failed", NAME),
        ],
        key=str,
    )


def outcomes(world):
    with world.store() as db:
        rows = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type.like("childcare_model.cho%"))
        )
        return {(r.event_type.split(".")[1], r.result_status) for r in rows}


def test_a_change_whose_answer_was_lost_is_checked_before_it_is_told(world, relay):
    admin = world.actor("admin")
    relay.selected, relay.lost = None, True
    done = setting(admin, "/select", name=NAME, digest=DIGEST)
    assert done.status_code == 200 and done.json()["state"] == "ready"
    assert outcomes(world) == {("choice_requested", "success"), ("chosen", "success")}
    # Back to the rules only, with a lost answer too.
    assert setting(admin, "/select", name=None, digest=None).json()["state"] == "none"


def test_a_change_told_as_not_made_is_not_made_later(world, relay):
    admin = world.actor("admin")
    relay.selected, relay.late = None, {}
    done = setting(admin, "/select", name=NAME, digest=DIGEST)
    assert done.status_code == 409 and done.json()["code"] == "slow"
    assert outcomes(world) == {("choice_requested", "success"), ("choice_failed", "failed")}
    relay.change(relay.late)  # the first request goes on after all
    assert relay.selected is None
    assert setting(admin, "/read").json()["state"] == "none"


def test_the_same_choice_by_another_administrator_is_not_told_as_this_change(world, relay):
    """Two identical changes at once: one is made, the other is still under way when its answer is given up."""
    admin = world.actor("admin")
    relay.selected, relay.late = None, {}
    relay.during = lambda: (
        relay.calls[-1][0] == "/settle"
        and relay.change({"attempt": "f" * 32, "name": NAME, "digest": DIGEST, "stamp": STAMP})
    )
    done = setting(admin, "/select", name=NAME, digest=DIGEST)
    # The page is told what is in use, which is true. The audit does not say that this request did it.
    assert done.status_code == 200 and done.json()["state"] == "ready"
    assert outcomes(world) == {("choice_requested", "success"), ("choice_in_force", "success")}
    assert relay.made == {"f" * 32}
    relay.during = lambda: None
    relay.change(relay.late)
    assert relay.made == {"f" * 32}


def test_a_change_that_cannot_be_checked_is_told_as_unknown(world, relay):
    relay.lost = relay.unreachable = True
    done = setting(world.actor("admin"), "/select", name=NAME, digest=DIGEST)
    assert done.status_code == 409 and done.json()["code"] == "unknown"
    assert outcomes(world) == {("choice_requested", "success"), ("choice_unknown", "failed")}


@pytest.mark.parametrize(
    "body",
    [
        {"name": NAME},
        {"name": NAME, "digest": None},
        {"name": "../x", "digest": DIGEST},
        {"name": NAME, "digest": "x"},
    ],
)
def test_a_half_or_malformed_choice_is_refused(world, relay, body):
    assert setting(world.actor("admin"), "/select", **body).status_code == 422
    assert relay.calls == []


def test_try_runs_the_invented_sentences_and_says_which_were_right(world, relay):
    admin = world.actor("admin")
    result = setting(admin, "/try", name=NAME, digest=DIGEST).json()
    # This invented model quotes words that are in none of the sentences.
    assert result["of"] == 3 and [r["right"] for r in result["results"]] == [False] * 3
    assert all(call[1]["model"] == {"name": NAME, "digest": DIGEST} for call in relay.calls)
    relay.error = "slow"
    result = setting(admin, "/try", name=NAME, digest=DIGEST).json()
    assert [r["reason"] for r in result["results"]] == ["slow"]


def test_the_page_never_gets_more_than_the_list_says(world, relay):
    relay.models = [{**MODEL, "path": "/Users/private"}]
    assert "/Users/private" not in json.dumps(setting(world.actor("admin"), "/read").json())


def test_the_wire_types_are_the_journals_types():
    assert set(wire.TYPES) == set(care_types.ENTRY_TYPES)
