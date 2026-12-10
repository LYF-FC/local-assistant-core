"""Spec 100: the calendar rule with its freshness flag, and suggested next actions (SQLite)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_approvals import create as approval
from test_approvals import decide, signin
from test_briefing_needs_candidates import codes, view
from test_calendars import call, create, occurrence, window
from test_manual_tasks import call as task_call
from test_manual_tasks import create as task
from test_needs_candidate_controls import choose, grant, items, snooze, stored

from app import calendar_view, calendars, identity
from app.config import settings
from app.models import AuditEvent, User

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


def events(count, day="2026-11-09"):
    return [
        occurrence(
            uid=f"synthetic-{day}-{i}",
            start=f"{day}T{8 + i:02d}:00:00+00:00",
            end=f"{day}T{8 + i:02d}:30:00+00:00",
        )
        for i in range(count)
    ]


def calendar(client, h, entries, scope="household_shared"):
    row = create(client, h, scope=scope).json()
    snapshot = window(
        timezone="UTC", start_date="2026-11-08", end_date="2026-11-14", events=entries
    )
    response = call(client, h, row, "import", window=snapshot)
    assert response.status_code == 200, response.text
    return row["id"]


def overload(body):
    return {
        n["code"]: n["freshness"]
        for n in body["needs_candidates"]["items"]
        if n["rule"] == "calendar_overload_day"
    }


@pytest.mark.parametrize("count,fires", [(6, False), (7, True)])
def test_the_rule_fires_above_six_events_on_one_day(auth_client, clock, count, fires):
    h = signin(auth_client)
    source = calendar(auth_client, h, events(count))
    body = view(auth_client, h)
    expected = [
        {
            "code": f"calendar_overload_day:{source}",
            "rule": "calendar_overload_day",
            "label": "candidate",
            "confirmed": False,
            "sources": [{"type": "calendar_source", "id": source}],
            "freshness": "trusted",
        }
    ]
    assert body["needs_candidates"]["items"] == (expected if fires else [])


def test_events_are_counted_per_day_and_per_source(auth_client, clock):
    h = signin(auth_client)
    calendar(auth_client, h, events(4) + events(4, "2026-11-10"))
    calendar(auth_client, h, events(4))
    assert overload(view(auth_client, h)) == {}
    busy = calendar(auth_client, h, events(7) + events(7, "2026-11-10"))
    assert list(overload(view(auth_client, h))) == [f"calendar_overload_day:{busy}"]
    # A day outside the requested horizon is not counted.
    assert overload(view(auth_client, h, day="2026-11-11")) == {}


@pytest.mark.parametrize("state", calendar_view.STATES)
def test_freshness_is_trusted_only_for_an_available_source(auth_client, clock, monkeypatch, state):
    h = signin(auth_client)
    source = calendar(auth_client, h, events(7))
    monkeypatch.setattr(calendar_view, "manual_state", lambda *args, **kwargs: state)
    body = view(auth_client, h)
    assert overload(body) == {
        f"calendar_overload_day:{source}": "trusted" if state == "available" else "untrusted"
    }


def test_a_stale_snapshot_still_produces_a_flagged_candidate(auth_client, clock):
    h = signin(auth_client)
    source = calendar(auth_client, h, events(7))
    clock["now"] += timedelta(hours=25)
    body = view(auth_client, signin(auth_client))
    assert body["calendars"][0]["source_state"] == "stale"
    assert overload(body) == {f"calendar_overload_day:{source}": "untrusted"}


def test_confirm_dismiss_and_snooze_apply_per_viewer(auth_client, auth_store, clock):
    h = signin(auth_client)
    source = calendar(auth_client, h, events(7) + events(7, "2026-11-10"))
    code = f"calendar_overload_day:{source}"
    assert choose(auth_client, h, "confirm", code).status_code == 200
    assert items(view(auth_client, h)) == {code: True}
    assert snooze(auth_client, h, code, NOW + timedelta(days=1)).status_code == 200
    assert overload(view(auth_client, h)) == {}
    assert choose(auth_client, h, "dismiss", code).status_code == 200
    # The choice is for the calendar, so it covers a later day too.
    assert overload(view(auth_client, h, day="2026-11-10")) == {}
    grant(auth_store, "bob")
    bob = signin(auth_client, "bob")
    assert items(view(auth_client, bob)) == {code: False}
    assert [r.source_type for r in stored(auth_store)] == ["calendar_source"]


def test_a_private_calendar_never_reaches_another_member(auth_client, auth_store, clock):
    grant(auth_store, "alice", "member_a_private")
    grant(auth_store, "bob", "member_a_private")
    grant(auth_store, "bob")
    h = signin(auth_client)
    source = calendar(auth_client, h, events(7), scope="member_a_private")
    code = f"calendar_overload_day:{source}"
    assert list(overload(view(auth_client, h, scope="member_a_private"))) == [code]
    assert overload(view(auth_client, h)) == {}
    bob = signin(auth_client, "bob")
    assert overload(view(auth_client, bob, scope="member_a_private")) == {}
    for scope in ("member_a_private", "household_shared"):
        assert choose(auth_client, bob, "dismiss", code, scope=scope).status_code == 404
    assert stored(auth_store) == []


def test_the_calendar_rule_is_capped(auth_client, clock, monkeypatch):
    # One owner may hold only 10 sources, so the cap is lowered instead of creating 26.
    monkeypatch.setattr(calendars, "NEEDS_PER_RULE", 2)
    h = signin(auth_client)
    sources = sorted(calendar(auth_client, h, events(7)) for _ in range(3))
    needs = view(auth_client, h)["needs_candidates"]
    assert needs["truncated"] is True
    assert [n["sources"][0]["id"] for n in needs["items"]] == sources[:2]


def test_truncated_is_set_when_the_briefing_left_sources_out(auth_client, auth_store, clock):
    signin(auth_client)
    with auth_store() as db:
        user = db.scalar(select(User))
        first = clock["now"].date()
        args = (db, user, "household_shared", first, first, clock["now"], [], {})
        assert calendars.needs_candidates(*args, True)["truncated"] is True
        assert calendars.needs_candidates(*args, False)["truncated"] is False


def test_next_actions_list_overdue_tasks_and_pending_approvals(auth_client, auth_store, clock):
    h = signin(auth_client)
    late = task(auth_client, h, due_at=OVERDUE).json()
    done = task(auth_client, h, due_at=OVERDUE).json()
    assert task_call(auth_client, h, done, "transition", status="done").status_code == 200
    task(auth_client, h, due_at="2026-11-09T09:00:00Z")  # due inside the day, not overdue
    task(auth_client, h)  # undated
    waiting = approval(auth_client, h).json()
    assert decide(auth_client, h, approval(auth_client, h).json()).status_code == 200
    body = view(auth_client, h)
    assert body["next_actions"] == {
        "items": [
            {"action": "review_task", "source": {"type": "manual_task", "id": late["id"]}},
            {"action": "decide_approval", "source": {"type": "approval", "id": waiting["id"]}},
        ],
        "truncated": False,
    }
    with auth_store() as db:
        event = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "calendar.briefing")
        ).one()
        assert event.metadata_json["next_actions"] == [
            f"review_task:{late['id']}",
            f"decide_approval:{waiting['id']}",
        ]
        assert event.metadata_json["needs"] == codes(body)
    # Choices on candidates do not remove next actions (spec 100, open question 5).
    assert choose(auth_client, h, "dismiss", f"task_overdue:{late['id']}").status_code == 200
    assert view(auth_client, h)["next_actions"] == body["next_actions"]


def test_an_expired_approval_is_not_a_next_action(auth_client, clock):
    h = signin(auth_client)
    approval(auth_client, h)
    clock["now"] += timedelta(seconds=900)
    assert view(auth_client, signin(auth_client))["next_actions"]["items"] == []


def test_next_actions_never_cross_private_owners(auth_client, auth_store, clock):
    grant(auth_store, "alice", "member_a_private")
    grant(auth_store, "bob", "member_a_private")
    h = signin(auth_client)
    task(auth_client, h, scope="member_a_private", due_at=OVERDUE)
    assert view(auth_client, h)["next_actions"]["items"] == []
    assert len(view(auth_client, h, scope="member_a_private")["next_actions"]["items"]) == 1
    bob = signin(auth_client, "bob")
    assert view(auth_client, bob, scope="member_a_private")["next_actions"]["items"] == []


def test_each_next_action_is_capped(auth_client, clock):
    h = signin(auth_client)
    for _ in range(26):
        assert task(auth_client, h, due_at=OVERDUE).status_code == 201
    approval(auth_client, h)
    actions = view(auth_client, h)["next_actions"]
    assert actions["truncated"] is True
    assert [a["action"] for a in actions["items"]] == ["review_task"] * 25 + ["decide_approval"]
