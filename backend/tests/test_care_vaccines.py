"""Spec 138: the vaccine record on SQLite through the real app and real login (synthetic values)."""

import json

import pytest
from sqlalchemy import select
from test_care_journal import (  # noqa: F401
    PEOPLE,
    clock,
    confirm,
    timeline,
    void_body,
    world,
)

from app.models import AuditEvent

FULL = {
    "name": "Synthetic vaccine A",
    "status": "given",
    "doctor": "Dr Synthetic",
    "address": "1 Example Street",
    "phone": "+33 1 00 00 00 00",
    "lot": "SYN-001",
}


def vaccine(on=None, **values):
    when = {"precision": "date_only", "on": on} if on else {"precision": "unknown"}
    return {"type": "vaccine", "values": values, "occurrence": when}


def vaccines(actor, world, journal="main"):  # noqa: F811
    return actor.post("/vaccines", {"journal_id": world.ids[journal]})


def names(rows):
    return [r["values"].get("name") for r in rows]


def test_both_parents_read_every_detail_given_newest_first_and_planned_soonest_first(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(
        a,
        world,
        [
            vaccine("2026-02-05", **FULL),
            vaccine("2026-06-05", name="B"),  # no status: given, as in older entries
            vaccine(name="undated", status="given"),
            vaccine("2027-06-01", name="later", status="planned"),
            vaccine("2027-01-10", name="next", status="planned"),
            vaccine(name="some day", status="planned"),
        ],
    )
    assert saved.status_code == 201, saved.text
    body = vaccines(b, world).json()
    assert body == vaccines(a, world).json()
    assert names(body["given"]) == ["B", "Synthetic vaccine A", "undated"]
    assert body["given"][1]["values"] == FULL
    assert names(body["planned"]) == ["next", "later", "some day"]
    assert body["today"] == "2026-12-22" and body["truncated"] is False


@pytest.mark.parametrize("status", [{}, {"status": "given"}])
def test_only_a_planned_vaccine_may_lie_ahead(world, status):  # noqa: F811
    a = world.actor("parent-a")
    refused = confirm(a, world, [vaccine("2026-12-23", name="A", **status)])
    assert (refused.status_code, refused.json()["code"]) == (422, "occurrence_in_future")
    assert confirm(a, world, [vaccine("2026-12-23", name="A", status="planned")]).status_code == 201


def test_a_planned_vaccine_becomes_given_only_with_a_day_that_has_come(world):  # noqa: F811
    a = world.actor("parent-a")
    entry = confirm(a, world, [vaccine("2027-01-10", name="A", status="planned")]).json()[
        "entries"
    ][0]
    path = f"/entries/{entry['id']}/correct"
    body = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "values": {"status": "given", "lot": "SYN-002"},
    }
    refused = a.post(path, body)
    assert (refused.status_code, refused.json()["code"]) == (422, "occurrence_in_future")
    # Leaving the status out, or clearing it, is no way around it.
    cleared = {**body, "values": {"lot": "x"}, "clear_values": ["status"]}
    assert a.post(path, cleared).status_code == 422
    done = a.post(path, {**body, "occurrence": {"precision": "date_only", "on": "2026-12-22"}})
    assert done.status_code == 200, done.text
    result = vaccines(a, world).json()
    assert result["planned"] == [] and result["given"][0]["values"]["lot"] == "SYN-002"


def test_a_planned_vaccine_is_never_the_last_thing_that_happened(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [vaccine("2026-12-20", name="missed", status="planned")])
    body = timeline(a, world).json()
    assert body["latest"] is None and body["latest_by_type"] == {}
    confirm(a, world, [vaccine("2026-12-01", name="done", status="given")])
    assert timeline(a, world).json()["latest_by_type"]["vaccine"]["values"]["name"] == "done"


@pytest.mark.parametrize(
    "bad", [{"phone": "call me"}, {"status": "due"}, {"doctor": "x" * 201}, {"country": "FR"}]
)
def test_unknown_or_malformed_details_are_refused(world, bad):  # noqa: F811
    refused = confirm(world.actor("parent-a"), world, [vaccine("2026-12-01", name="A", **bad)])
    assert refused.status_code == 422


def test_voided_entries_leave_the_record(world):  # noqa: F811
    a = world.actor("parent-a")
    entry = confirm(a, world, [vaccine("2026-12-01", name="A")]).json()["entries"][0]
    assert a.post(f"/entries/{entry['id']}/void", void_body(world, 1)).status_code == 200
    assert vaccines(a, world).json()["given"] == []


def test_everyone_else_is_refused_alike(world):  # noqa: F811
    for slug in set(PEOPLE) - {"parent-a", "parent-b", "parent-r"}:
        refused = vaccines(world.actor(slug), world)
        assert (refused.status_code, refused.json()) == (403, {"detail": "Access denied"}), slug
    assert vaccines(world.actor("parent-a"), world, "other").status_code == 403


def test_the_audit_holds_no_vaccine_doctor_or_lot(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [vaccine("2026-02-05", **FULL)])
    vaccines(a, world)
    with world.store() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.%"))).all()
        text = json.dumps([[r.before_json, r.after_json, r.metadata_json] for r in rows])
    assert "care.vaccines_read" in {r.event_type for r in rows}
    for secret in (v for k, v in FULL.items() if k != "status"):
        assert secret not in text
