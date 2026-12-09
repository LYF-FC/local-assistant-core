"""Routine-derived agenda items in the daily briefing (spec 092, synthetic, SQLite)."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from test_approvals import signin
from test_calendars import briefing
from test_manual_tasks import create as create_task
from test_routines import BASE, call, clock, create, read

from app import routine_worker, routines
from app.manage import set_scope
from app.models import AuditEvent, ManualTask, Routine, RoutineOccurrence, User

__all__ = ["clock"]  # re-exported fixture


def agenda(client, h, day="2026-11-09", days=1, zone="Europe/Paris", scope="household_shared"):
    response = briefing(client, h, day=day, timezone=zone, horizon_days=days, scope=scope)
    assert response.status_code == 200, response.text
    return response.json()


def generate(client, store, clock):
    """One synthetic routine with its first occurrence materialised."""
    row = create(client, signin(client)).json()
    clock[0] = BASE + timedelta(hours=1, minutes=1)
    assert routine_worker.run_once(store)["generated"] == 1
    return row


def test_recorded_occurrence_is_labelled_and_reflects_task_state(auth_client, auth_store, clock):
    row = create(auth_client, signin(auth_client)).json()
    # Planned but not yet materialised slots are not derived.
    assert agenda(auth_client, signin(auth_client))["routines"] == []
    clock[0] = BASE + timedelta(hours=1, minutes=1)
    assert routine_worker.run_once(auth_store)["generated"] == 1
    h = signin(auth_client)
    body = agenda(auth_client, h)
    [item] = body["routines"]
    assert item["origin"] == "routine" and item["routine_id"] == row["id"]
    assert (item["local_date"], item["outcome"], item["task_status"]) == (
        "2026-11-09",
        "created",
        "open",
    )
    assert item["due_at"] == "2026-11-09T09:00:00+00:00" and item["task_id"]
    assert body["events"] == []
    assert body["limits"]["routines"] == {"shown": 1, "truncated": False, "omitted_at_least": 0}
    assert body["limits"]["unreadable_routine_items"] == 0
    version = 1
    for status in ("done", "open", "cancelled"):
        response = auth_client.post(
            f"/api/v1/tasks/{item['task_id']}/transition",
            headers=h,
            json={"scope": row["scope"], "expected_revision": version, "status": status},
        )
        assert response.status_code == 200, response.text
        version += 1
        assert agenda(auth_client, h)["routines"][0]["task_status"] == status
    with auth_store() as db:
        audits = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type == "calendar.briefing"))
        )
        assert any(a.metadata_json["routines"] for a in audits)
        assert "Synthetic" not in str([a.metadata_json for a in audits])
    row = read(auth_client, h, row)
    assert call(auth_client, h, row, "action", action="forget").status_code == 200
    forgotten = agenda(auth_client, h)
    # A forgotten routine is excluded, not counted as unreadable.
    assert forgotten["routines"] == []
    assert forgotten["limits"]["unreadable_routine_items"] == 0
    assert forgotten["limits"]["routines"]["shown"] == 0


def test_day_window_follows_display_timezone_and_horizon(auth_client, auth_store, clock):
    generate(auth_client, auth_store, clock)
    h = signin(auth_client)
    assert agenda(auth_client, h, day="2026-11-08")["routines"] == []
    assert agenda(auth_client, h, day="2026-11-10")["routines"] == []
    assert len(agenda(auth_client, h, day="2026-11-07", days=3)["routines"]) == 1
    # 09:00 UTC on the 9th is 23:00 on the 8th in Honolulu.
    assert len(agenda(auth_client, h, day="2026-11-08", zone="Pacific/Honolulu")["routines"]) == 1


def test_missed_and_skipped_receipts_follow_the_agenda_key(auth_client, auth_store, clock):
    clock[0] = datetime(2026, 3, 28, 0, tzinfo=UTC)
    create(
        auth_client,
        signin(auth_client),
        local_time="02:30",
        starts_on="2026-03-28",
        ends_on="2026-03-30",
        remind=False,
    )
    clock[0] = datetime(2026, 3, 30, 1, tzinfo=UTC)
    routine_worker.run_once(auth_store)
    items = agenda(auth_client, signin(auth_client), day="2026-03-28", days=3)["routines"]
    # The shared agenda key places entries without an instant first, then instants.
    assert [(i["outcome"], i["local_date"]) for i in items] == [
        ("dst_gap", "2026-03-29"),
        ("missed", "2026-03-28"),
        ("created", "2026-03-30"),
    ]
    assert items[0]["due_at"] is None and items[0]["task_id"] is None


def test_receipts_are_creator_only_and_scope_isolated(auth_client, auth_store, clock):
    signin(auth_client)
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "bob")), "household_shared", True)
    generate(auth_client, auth_store, clock)
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "member_b_private", True)
    h = signin(auth_client)
    assert len(agenda(auth_client, h)["routines"]) == 1
    assert agenda(auth_client, h, scope="member_b_private")["routines"] == []
    body = agenda(auth_client, signin(auth_client, "bob"))
    assert body["routines"] == [] and body["limits"]["routines"]["omitted_at_least"] == 0
    assert body["limits"]["unreadable_routine_items"] == 0


def test_truncation_is_counted(auth_client, auth_store, clock):
    h = signin(auth_client)
    for _ in range(9):
        assert create(auth_client, h).status_code == 201
    for day in range(3):
        clock[0] = BASE + timedelta(days=day, hours=1, minutes=1)
        routine_worker.run_once(auth_store)
    body = agenda(auth_client, signin(auth_client), days=3)
    assert len(body["routines"]) == 25
    assert body["limits"]["routines"] == {"shown": 25, "truncated": True, "omitted_at_least": 2}


def test_unreadable_routine_is_counted_not_dropped_silently(auth_client, auth_store, clock):
    row = create(auth_client, signin(auth_client)).json()
    clock[0] = BASE + timedelta(days=1, hours=1, minutes=1)
    routine_worker.run_once(auth_store)  # one missed receipt, one created
    with auth_store.begin() as db:
        db.get(Routine, UUID(row["id"])).data = {"plan": []}
    body = agenda(auth_client, signin(auth_client), days=2)
    # The created receipt still reads its title from the task.
    assert [i["outcome"] for i in body["routines"]] == ["created"]
    assert body["limits"]["unreadable_routine_items"] == 1
    assert body["limits"]["unreadable_items"] == 0


def test_version_one_response_is_unchanged(auth_client, auth_store, clock):
    generate(auth_client, auth_store, clock)
    body = briefing(auth_client, signin(auth_client), day="2026-11-09").json()
    assert body["schema_version"] == 1
    assert "routines" not in body and "limits" not in body


def test_audit_records_the_routines_and_linked_tasks_whose_text_was_released(
    auth_client, auth_store, clock
):
    generate(auth_client, auth_store, clock)
    h = signin(auth_client)
    [item] = agenda(auth_client, h)["routines"]
    with auth_store() as db:
        metadata = [
            a.metadata_json
            for a in db.scalars(
                select(AuditEvent)
                .where(AuditEvent.event_type == "calendar.briefing")
                .order_by(AuditEvent.occurred_at)
            )
        ][-1]
        task = db.get(ManualTask, UUID(item["task_id"]))
        assert metadata["routine_tasks"] == [{"id": item["task_id"], "revision": task.revision}]
        assert [r["id"] for r in metadata["routines"]] == [item["routine_id"]]
        assert "Synthetic" not in str(metadata)


def test_items_follow_the_agenda_key_not_the_receipt_id(auth_client, auth_store, clock):
    h = signin(auth_client)
    for hour in ("09:00", "09:30", "10:00"):
        assert create(auth_client, h, local_time=hour, timezone="UTC").status_code == 201
    clock[0] = BASE + timedelta(hours=3)
    routine_worker.run_once(auth_store)
    with auth_store.begin() as db:
        rows = sorted(db.scalars(select(RoutineOccurrence)), key=lambda r: r.due_at)
        # Receipt ids in the reverse order of their time, so an id sort would be wrong.
        for index, occurrence in enumerate(rows):
            occurrence.id = UUID(int=len(rows) - index)
    due = [i["due_at"] for i in agenda(auth_client, signin(auth_client), zone="UTC")["routines"]]
    assert len(due) == 3 and due == sorted(due)


def test_task_of_another_owner_or_scope_or_state_is_never_released(auth_client, auth_store, clock):
    generate(auth_client, auth_store, clock)
    h = signin(auth_client)
    [item] = agenda(auth_client, h)["routines"]
    other = create_task(auth_client, h, title="Foreign task title").json()
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "alice")), "member_b_private", True)
    h = signin(auth_client)
    private = create_task(auth_client, h, title="Private scope title", scope="member_b_private")
    assert private.status_code == 201, private.text
    private = private.json()
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "bob")), "household_shared", True)
    bob = signin(auth_client, "bob")
    bobs = create_task(auth_client, bob, title="Bob task title").json()
    for foreign in (private, bobs):
        with auth_store.begin() as db:
            occurrence = db.scalar(
                select(RoutineOccurrence).where(RoutineOccurrence.id == UUID(item["id"]))
            )
            occurrence.task_id = UUID(foreign["id"])
        shown = agenda(auth_client, signin(auth_client))["routines"][0]
        assert shown["title"] == "Synthetic routine" and shown["task_status"] is None
    assert other["title"] not in str(agenda(auth_client, signin(auth_client)))


def test_forgotten_linked_task_falls_back_to_the_routine_title(auth_client, auth_store, clock):
    generate(auth_client, auth_store, clock)
    h = signin(auth_client)
    [item] = agenda(auth_client, h)["routines"]
    task = {"id": item["task_id"], "scope": "household_shared", "revision": 1}
    forget = auth_client.post(
        f"/api/v1/tasks/{task['id']}/forget",
        headers=h,
        json={"scope": task["scope"], "expected_revision": 1},
    )
    assert forget.status_code == 200, forget.text
    [after] = agenda(auth_client, h)["routines"]
    assert after["task_status"] is None and after["title"] == "Synthetic routine"


def test_display_zone_ahead_of_the_routine_zone_still_finds_the_receipt(
    auth_client, auth_store, clock
):
    h = signin(auth_client)
    # 22:00 on the 9th in Honolulu is 22:00 on the 10th in Kiritimati: the local date is the day before.
    create(
        auth_client,
        h,
        timezone="Pacific/Honolulu",
        local_time="22:00",
        starts_on="2026-11-09",
        ends_on="2026-11-09",
    )
    clock[0] = datetime(2026, 11, 10, 9, tzinfo=UTC)
    routine_worker.run_once(auth_store)
    [item] = agenda(auth_client, signin(auth_client), day="2026-11-10", zone="Pacific/Kiritimati")[
        "routines"
    ]
    assert item["local_date"] == "2026-11-09" and item["outcome"] == "created"


def test_version_one_does_not_read_routines(auth_client, auth_store, clock, monkeypatch):
    generate(auth_client, auth_store, clock)

    def fail(*args, **kwargs):
        raise AssertionError("version 1 must not read routines")

    monkeypatch.setattr(routines, "briefing_items", fail)
    assert briefing(auth_client, signin(auth_client), day="2026-11-09").status_code == 200


def test_a_recorded_last_day_gives_an_item_and_an_independent_needs_candidate(
    auth_client, auth_store, clock
):
    h = signin(auth_client)
    row = create(auth_client, h, starts_on="2026-11-09", ends_on="2026-11-09").json()
    clock[0] = BASE + timedelta(hours=1, minutes=1)
    assert routine_worker.run_once(auth_store)["generated"] == 1
    body = agenda(auth_client, signin(auth_client))
    # The receipt (092) and the hint (090) name the same routine and neither changes the other.
    assert [i["routine_id"] for i in body["routines"]] == [row["id"]]
    window = [n for n in body["needs_candidates"]["items"] if n["rule"] == "routine_window_ending"]
    assert [n["sources"] for n in window] == [[{"type": "routine", "id": row["id"]}]]
