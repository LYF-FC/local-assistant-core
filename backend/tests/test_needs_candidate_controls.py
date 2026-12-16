"""Spec 099: overdue tasks and pending approvals as candidates; confirm, dismiss and snooze."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import create as approval
from test_approvals import decide, signin
from test_briefing_needs_candidates import codes, view
from test_manual_tasks import call as task_call
from test_manual_tasks import create as task
from test_routines import create as routine

from app import identity
from app.config import settings
from app.manage import set_scope
from app.models import Approval, AuditEvent, NeedsCandidateState, User

NOW = datetime(2026, 11, 8, 12, tzinfo=UTC)
OVERDUE = "2026-11-01T09:00:00Z"


@pytest.fixture
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(identity, "now_utc", lambda: state["now"])
    return state


@pytest.fixture(autouse=True)
def no_providers(monkeypatch):
    monkeypatch.setattr(settings, "calendar_synthetic_directory", None)


def grant(store, slug, scope="household_shared", enabled=True):
    with store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == slug)), scope, enabled)


def choose(client, h, action, code, scope="household_shared", **extra):
    rule, source = code.split(":")
    return client.post(
        f"/api/v1/needs/{action}",
        headers=h,
        json={"scope": scope, "rule": rule, "source_id": source, **extra},
    )


def snooze(client, h, code, until):
    return choose(client, h, "snooze", code, until=until.isoformat())


def items(body):
    return {n["code"]: n["confirmed"] for n in body["needs_candidates"]["items"]}


def stored(store):
    with store() as db:
        return list(db.scalars(select(NeedsCandidateState)))


def events(store):
    with store() as db:
        return list(
            db.scalars(
                select(AuditEvent)
                .where(AuditEvent.event_type.startswith("needs."))
                .order_by(AuditEvent.occurred_at)
            )
        )


def test_overdue_tasks_and_pending_approvals_are_candidates(auth_client, clock):
    h = signin(auth_client)
    late = task(auth_client, h, due_at=OVERDUE).json()
    done = task(auth_client, h, due_at=OVERDUE).json()
    assert task_call(auth_client, h, done, "transition", status="done").status_code == 200
    task(auth_client, h)  # undated
    waiting = approval(auth_client, h).json()
    decided = approval(auth_client, h).json()
    assert decide(auth_client, h, decided).status_code == 200
    body = view(auth_client, h)
    assert body["needs_candidates"]["items"] == [
        {
            "code": f"{rule}:{row['id']}",
            "rule": rule,
            "label": "candidate",
            "confirmed": False,
            "sources": [{"type": kind, "id": row["id"]}],
        }
        for rule, kind, row in (
            ("task_overdue", "manual_task", late),
            ("approval_pending", "approval", waiting),
        )
    ]
    assert "synthetic approval" not in str(body["needs_candidates"])


def test_approval_expiry_boundaries(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = approval(auth_client, h).json()
    legacy = uuid4()
    with auth_store.begin() as db:
        db.add(
            Approval(
                id=legacy,
                scope_key="household_shared",
                action_type="validation.noop",
                requested_by="synthetic-legacy",
                status="pending",
            )
        )
    code = f"approval_pending:{row['id']}"
    old = f"approval_pending:{legacy}"
    assert sorted(codes(view(auth_client, h))) == sorted([code, old])
    clock["now"] += timedelta(seconds=900)  # the default approval lifetime
    h = signin(auth_client)
    assert codes(view(auth_client, h)) == [old]
    assert choose(auth_client, h, "confirm", code).status_code == 404


def test_confirm_persists_and_dismiss_removes(auth_client, auth_store, clock):
    h = signin(auth_client)
    first = task(auth_client, h, due_at=OVERDUE).json()
    second = task(auth_client, h, due_at="2026-11-09T09:00:00Z").json()
    a, b = f"task_overdue:{first['id']}", f"task_due:{second['id']}"
    response = choose(auth_client, h, "confirm", a)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "schema_version": 1,
        "scope": "household_shared",
        "code": a,
        "state": "confirmed",
        "snoozed_until": None,
    }
    assert items(view(auth_client, h)) == {b: False, a: True}
    h = signin(auth_client)
    assert items(view(auth_client, h)) == {b: False, a: True}
    assert choose(auth_client, h, "dismiss", a).status_code == 200
    assert choose(auth_client, h, "dismiss", b).status_code == 200
    assert items(view(auth_client, h)) == {}
    # The latest choice wins and there is still one row per candidate.
    assert choose(auth_client, h, "confirm", a).status_code == 200
    assert items(view(auth_client, h)) == {a: True}
    assert sorted((r.rule, r.state) for r in stored(auth_store)) == [
        ("task_due", "dismissed"),
        ("task_overdue", "confirmed"),
    ]
    recorded = events(auth_store)
    assert [e.event_type for e in recorded] == [
        "needs.confirmed",
        "needs.dismissed",
        "needs.dismissed",
        "needs.confirmed",
    ]
    assert recorded[0].metadata_json == {"code": a}
    assert recorded[0].entity_id == first["id"] and recorded[0].entity_type == "manual_task"


def test_snooze_hides_until_it_ends_and_then_returns_unconfirmed(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "confirm", code).status_code == 200
    until = NOW + timedelta(days=2)
    response = snooze(auth_client, h, code, until)
    assert response.json()["state"] == "snoozed"
    assert response.json()["snoozed_until"] == until.isoformat()
    assert items(view(auth_client, h)) == {}
    clock["now"] = until - timedelta(seconds=1)
    assert items(view(auth_client, signin(auth_client))) == {}
    clock["now"] = until
    assert items(view(auth_client, signin(auth_client))) == {code: False}
    assert events(auth_store)[-1].metadata_json == {
        "code": code,
        "snoozed_until": until.isoformat(),
    }


@pytest.mark.parametrize(
    "until,status",
    [
        (NOW, 422),
        (NOW - timedelta(seconds=1), 422),
        (NOW + timedelta(days=90), 200),
        (NOW + timedelta(days=90, seconds=1), 422),
    ],
)
def test_snooze_bounds(auth_client, auth_store, clock, until, status):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    assert snooze(auth_client, h, f"task_overdue:{row['id']}", until).status_code == status
    assert len(stored(auth_store)) == (status == 200)


def test_snooze_needs_a_zone_and_unknown_input_is_refused(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "snooze", code, until="2026-11-20T09:00:00").status_code == 422
    assert choose(auth_client, h, "snooze", code).status_code == 422
    assert choose(auth_client, h, "confirm", f"inferred_need:{row['id']}").status_code == 422
    assert choose(auth_client, h, "confirm", code, note="x").status_code == 422
    assert stored(auth_store) == []


def test_choices_are_private_to_their_viewer(auth_client, auth_store, clock):
    h = signin(auth_client)
    shared = task(auth_client, h, due_at=OVERDUE).json()
    waiting = approval(auth_client, h).json()
    late = f"task_overdue:{shared['id']}"
    pending = f"approval_pending:{waiting['id']}"
    assert choose(auth_client, h, "dismiss", late).status_code == 200
    assert choose(auth_client, h, "confirm", pending).status_code == 200
    grant(auth_store, "bob")
    bob = signin(auth_client, "bob")
    assert items(view(auth_client, bob)) == {late: False, pending: False}
    assert snooze(auth_client, bob, pending, NOW + timedelta(days=1)).status_code == 200
    assert items(view(auth_client, signin(auth_client))) == {pending: True}

    grant(auth_store, "alice", "member_a_private")
    grant(auth_store, "bob", "member_a_private")
    h = signin(auth_client)
    private = task(auth_client, h, scope="member_a_private", due_at=OVERDUE).json()
    code = f"task_overdue:{private['id']}"
    bob = signin(auth_client, "bob")
    # A grant on the scope does not reveal another member's private task, and the record is not
    # reachable through another scope the viewer does hold.
    assert codes(view(auth_client, bob, scope="member_a_private"), "task_overdue") == []
    for scope in ("member_a_private", "household_shared"):
        assert choose(auth_client, bob, "dismiss", code, scope=scope).status_code == 404
    h = signin(auth_client)
    assert codes(view(auth_client, h, scope="member_a_private")) == [code]


def test_a_refused_action_writes_nothing(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "dismiss", f"task_overdue:{uuid4()}").status_code == 404
    assert choose(auth_client, h, "dismiss", f"approval_pending:{row['id']}").status_code == 404
    assert choose(auth_client, {"X-CSRF-Token": "wrong"}, "dismiss", code).status_code == 403
    grant(auth_store, "alice", enabled=False)
    assert choose(auth_client, h, "dismiss", code).status_code == 403
    auth_client.cookies.clear()
    assert choose(auth_client, h, "dismiss", code).status_code == 401
    assert stored(auth_store) == []
    assert {e.result_status for e in events(auth_store)} == {"denied"}


def test_an_audit_failure_keeps_the_choice_out(auth_client, auth_store, clock, monkeypatch):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    real = identity.audit

    def fail(db, event, *args, **kwargs):
        if event == "needs.dismissed":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", fail)
    assert choose(auth_client, h, "dismiss", f"task_overdue:{row['id']}").status_code == 503
    assert stored(auth_store) == []


def test_a_routine_candidate_can_be_dismissed(auth_client, clock):
    h = signin(auth_client)
    row = routine(auth_client, h, ends_on="2026-11-10").json()
    code = f"routine_window_ending:{row['id']}"
    assert code in codes(view(auth_client, h))
    assert choose(auth_client, h, "dismiss", code).status_code == 200
    assert code not in codes(view(auth_client, h))


def test_overdue_cap_counts_only_what_is_still_shown(auth_client, clock):
    h = signin(auth_client)
    for _ in range(26):
        assert task(auth_client, h, due_at=OVERDUE).status_code == 201
    needs = view(auth_client, h)["needs_candidates"]
    first = [n["code"] for n in needs["items"]]
    assert len(first) == 25 and needs["truncated"] is True
    assert choose(auth_client, h, "dismiss", first[0]).status_code == 200
    after = view(auth_client, h)["needs_candidates"]
    # The 26th takes the freed place; the flag stays set because the task list is still cut.
    assert len(after["items"]) == 25 and first[0] not in [n["code"] for n in after["items"]]
    assert after["truncated"] is True


def test_task_due_cap_is_applied_to_the_briefing_task_list_before_state(auth_client, clock):
    """The documented exception (spec.md): task_due only examines the briefing's own first 25 tasks, so a
    dismissed one still uses a place and the 26th is not pulled in. This pins that behaviour."""
    h = signin(auth_client)
    for _ in range(26):
        assert task(auth_client, h, due_at="2026-11-09T09:00:00Z").status_code == 201
    needs = view(auth_client, h)["needs_candidates"]
    first = [n["code"] for n in needs["items"] if n["code"].startswith("task_due:")]
    assert len(first) == 25 and needs["truncated"] is True
    assert choose(auth_client, h, "dismiss", first[0]).status_code == 200
    after = view(auth_client, h)["needs_candidates"]
    shown = [n["code"] for n in after["items"] if n["code"].startswith("task_due:")]
    assert len(shown) == 24 and first[0] not in shown
    assert after["truncated"] is True


def test_approval_cap_and_truncation(auth_client, clock):
    h = signin(auth_client)
    ids = sorted(approval(auth_client, h).json()["id"] for _ in range(26))
    needs = view(auth_client, h)["needs_candidates"]
    assert needs["truncated"] is True
    assert [n["sources"][0]["id"] for n in needs["items"]] == ids[:25]
    assert choose(auth_client, h, "dismiss", f"approval_pending:{ids[0]}").status_code == 200
    needs = view(auth_client, h)["needs_candidates"]
    assert needs["truncated"] is False
    assert [n["sources"][0]["id"] for n in needs["items"]] == ids[1:]


# Spec 111: undo of a snooze or a dismissal.


def undo(client, h, code, scope="household_shared", **extra):
    rule, source = code.split(":")
    return client.post(
        "/api/v1/needs/undo",
        headers=h,
        json={"scope": scope, "rule": rule, "source_id": source, **extra},
    )


def listing(client, h, scope="household_shared"):
    return client.post("/api/v1/needs/choices", headers=h, json={"scope": scope})


def hidden(client, h, scope="household_shared"):
    response = listing(client, h, scope)
    assert response.status_code == 200, response.text
    return {item["code"]: item for item in response.json()["items"]}


def undone(store):
    return [e for e in events(store) if e.event_type == "needs.undone"]


@pytest.mark.parametrize("action", ["dismiss", "snooze"])
def test_undo_returns_a_hidden_candidate_unconfirmed(auth_client, auth_store, clock, action):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "confirm", code).status_code == 200
    if action == "dismiss":
        assert choose(auth_client, h, "dismiss", code).status_code == 200
    else:
        assert snooze(auth_client, h, code, NOW + timedelta(days=2)).status_code == 200
    assert items(view(auth_client, h)) == {}
    assert list(hidden(auth_client, h)) == [code]
    response = undo(auth_client, h, code)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "schema_version": 1,
        "scope": "household_shared",
        "code": code,
        "state": "neutral",
        "snoozed_until": None,
        "changed": True,
    }
    # Neutral, not the earlier confirmation, and no longer listed.
    assert items(view(auth_client, h)) == {code: False}
    assert hidden(auth_client, h) == {}
    (neutral,) = stored(auth_store)
    assert (neutral.state, neutral.snoozed_until) == (None, None)
    (event,) = undone(auth_store)
    assert event.result_status == "success" and event.entity_id == row["id"]
    assert event.metadata_json == {
        "code": code,
        "from": "dismissed" if action == "dismiss" else "snoozed",
    }
    # The latest choice still wins afterwards, on the same row.
    assert choose(auth_client, h, "confirm", code).status_code == 200
    assert items(view(auth_client, h)) == {code: True}
    assert len(stored(auth_store)) == 1


def test_a_repeated_undo_leaves_one_reversal_and_one_event(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "dismiss", code).status_code == 200
    first = undo(auth_client, h, code)
    (before,) = stored(auth_store)
    clock["now"] += timedelta(minutes=5)
    again = [undo(auth_client, h, code) for _ in range(3)]
    assert first.json()["changed"] is True
    assert [r.status_code for r in again] == [200] * 3
    assert [r.json() for r in again] == [{**first.json(), "changed": False}] * 3
    (after,) = stored(auth_store)
    assert (after.state, after.snoozed_until, after.updated_at) == (None, None, before.updated_at)
    assert len(undone(auth_store)) == 1


def test_only_an_active_choice_can_be_undone(auth_client, auth_store, clock):
    h = signin(auth_client)
    rows = [task(auth_client, h, due_at=OVERDUE).json() for _ in range(3)]
    confirmed, elapsed, never = (f"task_overdue:{r['id']}" for r in rows)
    assert choose(auth_client, h, "confirm", confirmed).status_code == 200
    assert snooze(auth_client, h, elapsed, NOW + timedelta(days=1)).status_code == 200
    clock["now"] += timedelta(days=1)
    h = signin(auth_client)

    def snapshot():
        return sorted(
            ((r.source_id, r.state, r.snoozed_until) for r in stored(auth_store)),
            key=lambda row: str(row[0]),
        )

    before = snapshot()
    for code in (confirmed, elapsed, never, f"task_overdue:{uuid4()}"):
        assert undo(auth_client, h, code).status_code == 409
    assert snapshot() == before
    assert items(view(auth_client, h))[confirmed] is True
    assert hidden(auth_client, h) == {}
    assert undone(auth_store) == []
    denied = [e.event_type for e in events(auth_store) if e.result_status == "denied"]
    assert denied == ["needs.nothing_to_undo"] * 4


def test_undo_covers_the_other_supported_rules(auth_client, auth_store, clock):
    h = signin(auth_client)
    waiting = approval(auth_client, h).json()
    ending = routine(auth_client, h, ends_on="2026-11-10").json()
    wanted = [f"approval_pending:{waiting['id']}", f"routine_window_ending:{ending['id']}"]
    for code in wanted:
        assert choose(auth_client, h, "dismiss", code).status_code == 200
    assert set(hidden(auth_client, h)) == set(wanted)
    for code in wanted:
        assert undo(auth_client, h, code).json()["changed"] is True
    assert hidden(auth_client, h) == {}
    assert len(undone(auth_store)) == 2


def test_one_viewer_cannot_see_or_undo_anothers_choice(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "dismiss", code).status_code == 200
    grant(auth_store, "bob")
    bob = signin(auth_client, "bob")
    assert hidden(auth_client, bob) == {}
    assert undo(auth_client, bob, code).status_code == 409
    assert [r.state for r in stored(auth_store)] == ["dismissed"]
    assert items(view(auth_client, bob)) == {code: False}
    h = signin(auth_client)
    assert items(view(auth_client, h)) == {}
    assert list(hidden(auth_client, h)) == [code]
    # A viewer whose grant was revoked cannot list or undo their own choice either.
    grant(auth_store, "alice", enabled=False)
    assert undo(auth_client, h, code).status_code == 403
    assert listing(auth_client, h).status_code == 403
    assert [r.state for r in stored(auth_store)] == ["dismissed"]
    assert undone(auth_store) == []


def test_undo_refuses_bad_sessions_and_input(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert choose(auth_client, h, "dismiss", code).status_code == 200
    assert undo(auth_client, {"X-CSRF-Token": "wrong"}, code).status_code == 403
    assert undo(auth_client, h, f"inferred_need:{row['id']}").status_code == 422
    assert undo(auth_client, h, code, until="2026-11-20T09:00:00Z").status_code == 422
    auth_client.cookies.clear()
    assert undo(auth_client, h, code).status_code == 401
    assert listing(auth_client, h).status_code == 401
    assert [r.state for r in stored(auth_store)] == ["dismissed"]
    assert undone(auth_store) == []


def test_an_audit_failure_keeps_the_undo_out(auth_client, auth_store, clock, monkeypatch):
    h = signin(auth_client)
    row = task(auth_client, h, due_at=OVERDUE).json()
    code = f"task_overdue:{row['id']}"
    assert snooze(auth_client, h, code, NOW + timedelta(days=2)).status_code == 200
    real = identity.audit

    def fail(db, event, *args, **kwargs):
        if event == "needs.undone":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", fail)
    response = undo(auth_client, h, code)
    assert response.status_code == 503 and "changed" not in response.text
    (kept,) = stored(auth_store)
    assert kept.state is None and kept.snoozed_until is not None
    assert undone(auth_store) == []
    assert items(view(auth_client, h)) == {}


def test_the_hidden_list_is_bounded_and_leaves_out_records_no_longer_open(
    auth_client, clock, monkeypatch
):
    h = signin(auth_client)
    rows = [task(auth_client, h, due_at=OVERDUE).json() for _ in range(3)]
    wanted = [f"task_overdue:{r['id']}" for r in rows]
    for code in wanted:
        clock["now"] += timedelta(minutes=1)
        assert choose(auth_client, h, "dismiss", code).status_code == 200
    listed = listing(auth_client, h).json()
    assert [i["code"] for i in listed["items"]] == wanted[::-1] and listed["truncated"] is False
    assert set(listed["items"][0]) == {
        "code",
        "rule",
        "source_type",
        "source_id",
        "choice",
        "snoozed_until",
    }
    monkeypatch.setattr("app.needs.CHOICE_LIMIT", 2)
    capped = listing(auth_client, h).json()
    assert [i["code"] for i in capped["items"]] == wanted[::-1][:2]
    assert capped["truncated"] is True
    monkeypatch.setattr("app.needs.CHOICE_LIMIT", 100)
    assert task_call(auth_client, h, rows[2], "forget").status_code == 200
    assert set(hidden(auth_client, h)) == set(wanted[:2])
