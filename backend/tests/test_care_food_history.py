"""Spec 134: the food history route on SQLite through the real app and real login (synthetic values)."""

import json

from sqlalchemy import select
from test_care_journal import PEOPLE, clock, confirm, count, void_body, world  # noqa: F401

from app.models import AuditEvent, CareEntryRevision


def meal(*foods, on=None, at=None):
    when = {"precision": "date_only", "on": on} if on else {"precision": "exact", "at": at}
    return {
        "type": "feeding",
        "values": {"kind": "solid", "foods": list(foods)},
        "occurrence": when,
    }


def symptom(on):
    return {
        "type": "symptom",
        "values": {"name": "synthetic rash"},
        "occurrence": {"precision": "date_only", "on": on},
    }


def foods(actor, world, journal="main"):  # noqa: F811
    return actor.post("/foods", {"journal_id": world.ids[journal]})


def test_both_parents_read_one_history_from_live_entries(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(
        a,
        world,
        [
            meal("pear", "oats", on="2026-12-10"),
            meal("some pears", on="2026-12-15"),
            meal("synthetic-mistake", on="2026-12-16"),
            symptom("2026-12-11"),
        ],
    )
    assert saved.status_code == 201, saved.text
    mistake = saved.json()["entries"][2]["id"]
    assert a.post(f"/entries/{mistake}/void", void_body(world, 1)).status_code == 200
    body = foods(b, world).json()
    assert body == foods(a, world).json()
    assert body["today"] == "2026-12-22" and body["truncated"] is False and body["total"] == 2
    assert body["longest_ago"] == [
        {"name": "some pears", "first_on": "2026-12-10", "last_on": "2026-12-15", "times": 2}
    ]
    assert [f["name"] for f in body["symptom_noted"]] == ["oats"]


def test_the_day_is_the_journals_own(world):  # noqa: F811
    # 23:30 UTC is already the next day in the journal's zone.
    confirm(world.actor("parent-a"), world, [meal("pear", at="2026-12-20T23:30:00Z")])
    assert (
        foods(world.actor("parent-a"), world).json()["offered_once"][0]["last_on"] == "2026-12-21"
    )


def test_everyone_else_is_refused_alike(world):  # noqa: F811
    confirm(world.actor("parent-a"), world, [meal("pear", on="2026-12-10")])
    for slug in set(PEOPLE) - {"parent-a", "parent-b", "parent-r"}:
        refused = foods(world.actor(slug), world)
        assert (refused.status_code, refused.json()) == (403, {"detail": "Access denied"}), slug
    assert foods(world.actor("parent-a"), world, "other").status_code == 403
    extra = {"journal_id": world.ids["main"], "limit": 1}
    assert world.actor("parent-a").post("/foods", extra).status_code == 422
    assert world.actor("parent-a").post("/foods", headers={}).status_code in {403, 422}


def test_reading_changes_nothing_and_the_audit_names_no_food(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [meal("synthetic-secret-food", on="2026-12-10")])
    before = count(world, CareEntryRevision)
    assert foods(a, world).status_code == 200
    assert count(world, CareEntryRevision) == before
    with world.store() as db:
        rows = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "care.foods_read")
        ).all()
        assert len(rows) == 1
        assert "synthetic-secret-food" not in json.dumps(
            [rows[0].before_json, rows[0].after_json, rows[0].metadata_json]
        )


def test_an_old_entry_beyond_the_limit_is_reported_as_missing(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.care_journal.FOOD_LIMIT", 1)
    a = world.actor("parent-a")
    confirm(a, world, [meal("pear", on="2026-12-10")])
    world.clock.advance(minutes=1)
    confirm(a, world, [meal("oats", on="2026-12-11")])
    body = foods(a, world).json()
    assert body["truncated"] is True and [f["name"] for f in body["longest_ago"]] == ["oats"]
