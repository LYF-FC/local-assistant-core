"""Spec 134: the food history route on SQLite through the real app and real login (synthetic values)."""

import json

from sqlalchemy import select
from test_care_journal import PEOPLE, clock, confirm, count, void_body, world  # noqa: F401

from app.models import AuditEvent, CareEntryRevision, CareFoodDecision


def meal(*foods, on=None, at=None, which=None):
    when = {"precision": "date_only", "on": on} if on else {"precision": "exact", "at": at}
    return {
        "type": "feeding",
        "values": {"kind": "solid", "foods": list(foods), **({"meal": which} if which else {})},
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
            meal("pear", on="2026-12-08"),
            meal("pear", "oats", on="2026-12-10"),
            meal("some pears", on="2026-12-15"),
            meal("synthetic-mistake", on="2026-12-16"),
            symptom("2026-12-11"),
        ],
    )
    assert saved.status_code == 201, saved.text
    mistake = saved.json()["entries"][3]["id"]
    assert a.post(f"/entries/{mistake}/void", void_body(world, 1)).status_code == 200
    body = foods(b, world).json()
    assert body == foods(a, world).json()
    assert body["today"] == "2026-12-22" and body["truncated"] is False and body["total"] == 2
    assert body["longest_ago"] == [
        {
            "name": "some pears",
            "first_on": "2026-12-08",
            "last_on": "2026-12-15",
            "times": 3,
            "decision": 0,
        }
    ]
    # Oats were new when the symptom was noted; pears were eaten on three days.
    assert [f["name"] for f in body["asked"]] == ["oats"]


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


# --- slice B: follow-ups and decisions --------------------------------------------------------


def decide(actor, world, food, action, expected=0, symptom_id=None, **extra):  # noqa: F811
    body = {
        "journal_id": world.ids["main"],
        "food": food,
        "action": action,
        "expected_decision": expected,
        "symptom_id": symptom_id,
        **extra,
    }
    return actor.post("/foods/decide", body)


def listed(actor, world):  # noqa: F811
    body = foods(actor, world).json()
    kept = ("asked", "due", "paused", "excluded", "longest_ago", "offered_once", "symptom_noted")
    return {name: [f["name"] for f in body[name]] for name in kept if body[name]}


def test_a_new_food_at_lunch_is_due_at_the_second_lunch_for_both_parents(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    assert confirm(a, world, [meal("carrot", on="2026-12-18", which="lunch")]).status_code == 201
    assert foods(b, world).json()["due"][0]["due"] == "lunch_after_next"
    world.clock.advance(minutes=1)
    confirm(b, world, [meal("pear", on="2026-12-19", which="lunch")])
    due = {f["name"]: f["due"] for f in foods(a, world).json()["due"]}
    assert due == {"carrot": "next_lunch", "pear": "lunch_after_next"}
    world.clock.advance(minutes=1)
    confirm(a, world, [meal("carrot", on="2026-12-20", which="dinner")])
    assert [f["name"] for f in foods(b, world).json()["due"]] == ["pear"]


def test_a_possible_reaction_holds_the_food_until_either_parent_answers(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(
        a, world, [meal("egg", on="2026-12-18", which="lunch"), symptom("2026-12-19")]
    ).json()["entries"]
    noted = saved[1]["id"]
    assert listed(b, world) == {"asked": ["egg"]}
    asked = foods(b, world).json()["asked"][0]
    assert asked["symptom"] == {"entry_id": noted, "on": "2026-12-19", "name": "synthetic rash"}
    # The answer must be about the symptom that was shown.
    assert decide(b, world, "egg", "paused").status_code == 409
    world.clock.advance(minutes=1)
    paused = decide(b, world, "Eggs", "paused", symptom_id=noted)
    assert (paused.status_code, paused.json()) == (
        201,
        {"decision": 1, "action": "paused", "replayed": False},
    )
    held = foods(a, world).json()["paused"]
    assert held == [{"name": "egg", "decision": 1, "since": "2026-12-22"}]
    world.clock.advance(minutes=1)
    assert decide(a, world, "egg", "resumed", 1).json()["decision"] == 2
    assert listed(b, world) == {"due": ["egg"]}
    # A symptom noted after the answer opens the question again.
    world.clock.advance(minutes=1)
    confirm(b, world, [symptom("2026-12-18")])
    assert listed(a, world) == {"asked": ["egg"]}


def test_an_excluded_food_stays_out_until_a_parent_brings_it_back(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(a, world, [meal("pear", on="2026-12-10")])
    assert decide(a, world, "pear", "excluded").status_code == 201
    world.clock.advance(minutes=1)
    confirm(b, world, [meal("pears", on="2026-12-15")])
    assert listed(b, world) == {"excluded": ["pears"]}
    for action in ("paused", "resumed", "excluded"):
        assert decide(b, world, "pear", action, 1).status_code == 409, action
    assert decide(b, world, "pear", "brought_back", 1).status_code == 201
    assert listed(a, world) == {"longest_ago": ["pears"]}


def test_a_decision_on_an_old_view_is_refused_and_the_same_one_twice_is_one(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(a, world, [meal("pear", "oats", on="2026-12-10")])
    assert decide(a, world, "pear", "paused").status_code == 201
    assert decide(b, world, "oats", "excluded").json()["decision"] == 2
    again = decide(a, world, "pear", "paused")
    assert (again.status_code, again.json()) == (
        200,
        {"decision": 1, "action": "paused", "replayed": True},
    )
    # The other parent did not see that decision, and another action on the old view is no replay.
    for actor, action in ((b, "paused"), (a, "excluded"), (b, "excluded")):
        refused = decide(actor, world, "pear", action)
        assert refused.status_code == 409 and refused.json()["code"] == "food_changed"
    assert decide(a, world, "pear", "resumed", 2).status_code == 409  # another food's number
    assert count(world, CareFoodDecision) == 2


def test_only_a_food_of_the_journal_and_a_known_action_are_accepted(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [meal("pear", on="2026-12-10")])
    assert decide(a, world, "synthetic-unknown", "paused").status_code == 404
    assert decide(a, world, "pear", "allergic").status_code == 422
    assert decide(a, world, "pear", "paused", -1).status_code == 422
    assert decide(a, world, "pear", "paused", note="x").status_code == 422
    assert decide(a, world, "pear", "paused", symptom_id=world.ids["main"]).status_code == 409
    assert count(world, CareFoodDecision) == 0


def test_nobody_else_can_decide_about_a_food(world):  # noqa: F811
    confirm(world.actor("parent-a"), world, [meal("pear", on="2026-12-10")])
    for slug in set(PEOPLE) - {"parent-a", "parent-b", "parent-r"}:
        refused = decide(world.actor(slug), world, "pear", "excluded")
        assert (refused.status_code, refused.json()) == (403, {"detail": "Access denied"}), slug
    assert count(world, CareFoodDecision) == 0


def test_decisions_are_exported_and_their_audit_names_no_food(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [meal("synthetic-secret-food", on="2026-12-10")])
    decide(a, world, "synthetic-secret-food", "excluded")
    (decision,) = a.post("/export", {"journal_id": world.ids["main"]}).json()["food_decisions"]
    assert decision["parent"]["display_name"] == "Synthetic parent-a"
    assert (decision["number"], decision["food"], decision["action"]) == (
        1,
        "synthetic-secret-food",
        "excluded",
    )
    with world.store() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))).all()
        (row,) = [r for r in rows if r.event_type == "care.food_decided"]
        assert row.metadata_json == {"entry_ids": [], "action": "excluded", "number": 1}
        assert "synthetic-secret-food" not in json.dumps(
            [[r.before_json, r.after_json, r.metadata_json] for r in rows]
        )
