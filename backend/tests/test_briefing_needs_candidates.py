"""Spec 090: deterministic, identifier-only needs candidates in briefing version 2 (SQLite)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect, select
from test_approvals import signin
from test_calendars import briefing, create
from test_documents import call as document_call
from test_documents import upload
from test_filing import filed, plan_ready
from test_manual_tasks import call as task_call
from test_manual_tasks import create as task
from test_notifications import delivered_reminder
from test_routines import call as routine_call
from test_routines import create as routine
from test_task_reminders import action

from app import filing, filing_worker, identity, notification_worker, routine_worker
from app import notifications as notes
from app.config import settings
from app.manage import set_scope
from app.models import (
    AuditEvent,
    FilingExecution,
    NotificationDelivery,
    Routine,
    TaskReminder,
    User,
)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime(2026, 11, 8, 12, tzinfo=UTC)}
    monkeypatch.setattr(identity, "now_utc", lambda: state["now"])
    return state


@pytest.fixture(autouse=True)
def no_providers(monkeypatch):
    """The whole path works with no provider store configured."""
    monkeypatch.setattr(settings, "calendar_synthetic_directory", None)


def shared_viewer(client, store):
    with store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "bob")), "household_shared", True)
    return signin(client, "bob")


def view(client, h, day="2026-11-09", days=3, scope="household_shared"):
    response = briefing(client, h, day=day, scope=scope, horizon_days=days, timezone="UTC")
    assert response.status_code == 200, response.text
    return response.json()


def codes(body, rule=None):
    return [n["code"] for n in body["needs_candidates"]["items"] if rule in (None, n["rule"])]


def test_no_records_or_unknown_coverage_produce_zero_candidates(auth_client):
    h = signin(auth_client)
    assert create(auth_client, h).status_code == 201  # never fetched: coverage unknown
    body = view(auth_client, h)
    assert body["calendars"][0]["source_state"] == "unknown_coverage"
    assert body["needs_candidates"] == {"items": [], "truncated": False}
    assert "missing, unknown or stale coverage never produces one" in body["notice"]
    assert len(body["notice"]) <= 1000


def test_version_one_keeps_its_shape_and_notice(auth_client):
    h = signin(auth_client)
    task(auth_client, h, due_at="2026-11-09T09:00:00Z")
    body = briefing(auth_client, h, day="2026-11-09", timezone="UTC").json()
    assert body["schema_version"] == 1 and "needs_candidates" not in body
    assert body["notice"].endswith("not inferred needs.")


def test_task_due_covers_first_and_last_day_only(auth_client, auth_store):
    h = signin(auth_client)
    first = task(auth_client, h, due_at="2026-11-09T00:00:00Z").json()
    last = task(auth_client, h, due_at="2026-11-11T23:59:59Z").json()
    late = task(auth_client, h, due_at="2026-11-08T23:59:59Z").json()  # task_overdue
    task(auth_client, h, due_at="2026-11-12T00:00:00Z")  # after the horizon
    task(auth_client, h)  # undated
    done = task(auth_client, h, due_at="2026-11-10T09:00:00Z").json()
    assert task_call(auth_client, h, done, "transition", status="done").status_code == 200
    body = view(auth_client, h)
    assert body["needs_candidates"]["items"] == [
        {
            "code": f"task_due:{row['id']}",
            "rule": "task_due",
            "label": "candidate",
            "confirmed": False,
            "sources": [{"type": "manual_task", "id": row["id"]}],
        }
        for row in (first, last)
    ] + [
        {
            "code": f"task_overdue:{late['id']}",
            "rule": "task_overdue",
            "label": "candidate",
            "confirmed": False,
            "sources": [{"type": "manual_task", "id": late["id"]}],
        }
    ]
    assert view(auth_client, h)["needs_candidates"] == body["needs_candidates"]
    with auth_store() as db:
        event = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "calendar.briefing")
        ).first()
        assert event.metadata_json["needs"] == codes(body)


@pytest.mark.parametrize(
    "day,found",
    [("2026-11-09", False), ("2026-11-10", True), ("2026-11-12", True), ("2026-11-13", False)],
)
def test_routine_end_date_boundaries(auth_client, clock, day, found):
    h = signin(auth_client)
    row = routine(auth_client, h, ends_on="2026-11-12").json()
    expected = [f"routine_window_ending:{row['id']}"] if found else []
    assert codes(view(auth_client, h, day=day), "routine_window_ending") == expected


def test_finished_routine_counts_while_paused_and_unreadable_do_not(auth_client, auth_store, clock):
    h = signin(auth_client)
    done = routine(auth_client, h, ends_on="2026-11-09", remind=False).json()
    paused = routine(auth_client, h).json()
    broken = routine(auth_client, h).json()
    assert routine_call(auth_client, h, paused, "action", action="pause").status_code == 200
    clock["now"] += timedelta(days=1)
    routine_worker.run_once(auth_store)
    with auth_store.begin() as db:
        assert db.get(Routine, UUID(done["id"])).state == "finished"
        row = db.get(Routine, UUID(broken["id"]))
        row.state, row.next_at, row.data = "finished", None, {"values": {}, "plan": []}
    body = view(auth_client, signin(auth_client), days=7)  # the earlier session has expired
    assert codes(body, "routine_window_ending") == [f"routine_window_ending:{done['id']}"]


def test_only_unreviewed_active_documents_are_candidates(auth_client):
    h = signin(auth_client)
    waiting = upload(auth_client, h).json()
    reviewed = upload(auth_client, h).json()
    gone = upload(auth_client, h).json()
    assert document_call(auth_client, h, reviewed, "correct").status_code == 200
    assert document_call(auth_client, h, gone, "forget").status_code == 200
    body = view(auth_client, h)
    assert codes(body) == [f"document_review:{waiting['id']}"]
    assert "Synthetic document" not in str(body)


def test_document_review_lists_only_the_viewers_own_documents(auth_client, auth_store):
    h = signin(auth_client)
    mine = upload(auth_client, h).json()
    other = shared_viewer(auth_client, auth_store)
    assert codes(view(auth_client, other), "document_review") == []
    assert codes(view(auth_client, signin(auth_client)), "document_review") == [
        f"document_review:{mine['id']}"
    ]


def test_document_rule_is_bounded_and_says_so(auth_client):
    h = signin(auth_client)
    ids = sorted(upload(auth_client, h).json()["id"] for _ in range(26))
    needs = view(auth_client, h)["needs_candidates"]
    assert needs["truncated"] is True
    assert [n["sources"][0]["id"] for n in needs["items"]] == ids[:25]


def test_failed_filing_is_owner_only_and_forgotten_documents_do_not_count(
    auth_client, auth_store, clock
):
    h = signin(auth_client)
    doc, receipt, path = plan_ready(auth_client, h)
    filed(auth_client, h, doc, receipt)
    assert codes(view(auth_client, h), "filing_failed") == []  # pending is not a failure
    destination = filing.SyntheticDestination()
    destination.files[path] = ("someone-else", "0" * 64, 1)
    assert filing_worker.run_once(destination, auth_store)["failed"] == 1
    with auth_store() as db:
        row = db.scalar(select(FilingExecution))
    (item,) = [
        n for n in view(auth_client, h)["needs_candidates"]["items"] if n["rule"] == "filing_failed"
    ]
    assert item["sources"] == [
        {"type": "filing_execution", "id": str(row.id)},
        {"type": "document", "id": doc["id"]},
    ]
    other = shared_viewer(auth_client, auth_store)
    assert codes(view(auth_client, other), "filing_failed") == []
    h = signin(auth_client)
    assert document_call(auth_client, h, doc, "forget").status_code == 200
    assert codes(view(auth_client, h), "filing_failed") == []


def test_failed_notification_is_owner_only_and_closed_reminders_do_not_count(
    auth_client, auth_store, clock
):
    h = signin(auth_client)
    task_row = delivered_reminder(auth_client, auth_store, clock, h)
    assert codes(view(auth_client, h), "notification_failed") == []  # pending is not a failure
    with auth_store() as db:
        alice = db.scalar(select(User.id).where(User.slug == "alice"))
    channel = notes.SyntheticChannel({notes.recipient_ref(alice): ["rejected"]})
    assert notification_worker.run_once(channel, auth_store)["failed"] == 1
    assert len(codes(view(auth_client, h), "notification_failed")) == 1
    other = shared_viewer(auth_client, auth_store)
    assert codes(view(auth_client, other), "notification_failed") == []
    h = signin(auth_client)
    with auth_store() as db:
        reminder = db.scalar(select(TaskReminder))
    current = {"revision": reminder.revision}
    response = action(auth_client, h, task_row, current, "acknowledge")
    assert response.status_code == 200, response.text
    assert codes(view(auth_client, h), "notification_failed") == []


def test_candidates_never_cross_scopes_or_private_owners(auth_client, auth_store):
    def grant(slug, enabled):
        with auth_store.begin() as db:
            user = db.scalar(select(User).where(User.slug == slug))
            set_scope(db, user, "member_a_private", enabled)

    grant("alice", True)
    grant("bob", True)
    h = signin(auth_client)
    private = task(auth_client, h, scope="member_a_private", due_at="2026-11-09T09:00:00Z").json()
    paper = upload(auth_client, h, scope="member_a_private").json()
    assert codes(view(auth_client, h)) == []
    assert codes(view(auth_client, h, scope="member_a_private")) == [
        f"task_due:{private['id']}",
        f"document_review:{paper['id']}",
    ]
    other = signin(auth_client, "bob")
    assert codes(view(auth_client, other, scope="member_a_private")) == []
    grant("bob", False)
    refused = briefing(auth_client, other, scope="member_a_private", horizon_days=1)
    assert refused.status_code == 403 and "needs_candidates" not in refused.json()


def grant_private(store, *slugs):
    with store.begin() as db:
        for slug in slugs:
            set_scope(
                db, db.scalar(select(User).where(User.slug == slug)), "member_a_private", True
            )


def test_a_private_routine_never_reaches_another_members_briefing(auth_client, auth_store, clock):
    grant_private(auth_store, "alice", "bob")
    h = signin(auth_client)
    row = routine(auth_client, h, scope="member_a_private", ends_on="2026-11-10").json()
    mine = f"routine_window_ending:{row['id']}"
    assert codes(view(auth_client, h, scope="member_a_private"), "routine_window_ending") == [mine]
    bob = shared_viewer(auth_client, auth_store)
    assert codes(view(auth_client, bob), "routine_window_ending") == []
    assert codes(view(auth_client, bob, scope="member_a_private"), "routine_window_ending") == []
    assert mine not in str(view(auth_client, bob))


def failed_filing(client, store):
    h = signin(client)
    doc, receipt, path = plan_ready(client, h)
    filed(client, h, doc, receipt)
    destination = filing.SyntheticDestination()
    destination.files[path] = ("someone-else", "0" * 64, 1)
    assert filing_worker.run_once(destination, store)["failed"] == 1
    with store() as db:
        return h, doc, db.scalar(select(FilingExecution))


def test_filing_failure_in_another_scope_is_not_composed(auth_client, auth_store, clock):
    h, _, row = failed_filing(auth_client, auth_store)
    assert len(codes(view(auth_client, h), "filing_failed")) == 1
    with auth_store.begin() as db:
        db.get(FilingExecution, row.id).scope_key = "member_a_private"
    assert codes(view(auth_client, signin(auth_client)), "filing_failed") == []


def test_a_later_plan_revision_supersedes_an_earlier_failed_filing(auth_client, auth_store, clock):
    _, _, row = failed_filing(auth_client, auth_store)
    with auth_store.begin() as db:
        old = db.get(FilingExecution, row.id)
        copy = {column.key: getattr(old, column.key) for column in inspect(FilingExecution).columns}
        copy.update(id=uuid4(), plan_revision=old.plan_revision + 1)
        db.add(FilingExecution(**copy))
        later = copy["id"]
    sources = [
        item["sources"][0]["id"]
        for item in view(auth_client, signin(auth_client))["needs_candidates"]["items"]
        if item["rule"] == "filing_failed"
    ]
    assert sources == [str(later)]


def test_a_scrubbed_filing_failure_is_not_a_candidate(auth_client, auth_store, clock):
    _, _, row = failed_filing(auth_client, auth_store)
    with auth_store.begin() as db:
        scrubbed = db.get(FilingExecution, row.id)
        scrubbed.destination_key, scrubbed.scrubbed_at = None, clock["now"]
    assert codes(view(auth_client, signin(auth_client)), "filing_failed") == []


def failed_notification(client, store, clock):
    h = signin(client)
    delivered_reminder(client, store, clock, h)
    with store() as db:
        alice = db.scalar(select(User.id).where(User.slug == "alice"))
    channel = notes.SyntheticChannel({notes.recipient_ref(alice): ["rejected"]})
    assert notification_worker.run_once(channel, store)["failed"] == 1
    assert len(codes(view(client, h), "notification_failed")) == 1
    return h


def test_notification_failure_in_another_scope_is_not_composed(auth_client, auth_store, clock):
    failed_notification(auth_client, auth_store, clock)
    with auth_store.begin() as db:
        db.scalar(select(NotificationDelivery)).scope_key = "member_a_private"
    assert codes(view(auth_client, signin(auth_client)), "notification_failed") == []


def test_a_notification_failure_from_an_older_reminder_cycle_is_not_a_candidate(
    auth_client, auth_store, clock
):
    failed_notification(auth_client, auth_store, clock)
    with auth_store.begin() as db:
        db.scalar(select(TaskReminder)).cycle += 1
    assert codes(view(auth_client, signin(auth_client)), "notification_failed") == []


def test_a_long_task_list_marks_the_candidates_truncated(auth_client):
    h = signin(auth_client)
    for _ in range(26):
        assert task(auth_client, h, due_at="2026-11-09T09:00:00Z").status_code == 201
    needs = view(auth_client, h)["needs_candidates"]
    assert needs["truncated"] is True and len(needs["items"]) == 25


def test_a_deleted_document_is_not_reviewable(auth_client):
    h = signin(auth_client)
    row = upload(auth_client, h).json()
    assert document_call(auth_client, h, row, "forget").status_code == 200
    assert codes(view(auth_client, h), "document_review") == []
