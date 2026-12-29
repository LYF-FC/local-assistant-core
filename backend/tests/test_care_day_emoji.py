"""Spec 139: one emoji per day, on SQLite through the real app and real login (synthetic values)."""

import pytest
from test_care_journal import clock, confirm, timeline, void_body, world  # noqa: F401

DAY = "2026-12-20"


def mark(emoji="🥳", on=DAY, **values):
    when = {"precision": "date_only", "on": on}
    return {"type": "mood", "values": {"day_emoji": emoji, **values}, "occurrence": when}


def seen(actor, world):  # noqa: F811
    return timeline(actor, world, day=DAY).json()["day_emoji"]


def test_both_parents_see_the_days_emoji_and_other_days_have_none(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    assert seen(a, world) is None
    saved = confirm(a, world, [mark("🚫💩")])
    assert saved.status_code == 201, saved.text
    entry = saved.json()["entries"][0]
    assert seen(b, world) == {"emoji": "🚫💩", "entry_id": entry["id"], "revision": 1}
    assert timeline(a, world).json()["day_emoji"] is None


def test_changing_it_keeps_one_emoji_and_its_history(world):  # noqa: F811
    a, b = world.actor("parent-a"), world.actor("parent-b")
    entry = confirm(a, world, [mark("🥳")]).json()["entries"][0]
    # The other parent is asked, instead of the day getting a second emoji unseen.
    asked = confirm(b, world, [mark("😭")])
    assert asked.status_code == 409 and asked.json()["items"][0]["candidate"]["id"] == entry["id"]
    body = {
        "journal_id": world.ids["main"],
        "expected_revision": 1,
        "values": {"day_emoji": "😭"},
    }
    assert b.post(f"/entries/{entry['id']}/correct", body).status_code == 200
    assert seen(a, world)["emoji"] == "😭"
    history = a.post(f"/entries/{entry['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert [r["values"]["day_emoji"] for r in history["revisions"]] == ["🥳", "😭"]


def test_two_saved_from_old_screens_show_the_one_written_last(world):  # noqa: F811
    a = world.actor("parent-a")
    confirm(a, world, [mark("🥳")])
    world.clock.advance(minutes=1)
    confirm(a, world, [mark("🦷")])
    assert seen(a, world)["emoji"] == "🦷"


def test_a_voided_emoji_leaves_the_day_and_a_plain_mood_is_not_one(world):  # noqa: F811
    a = world.actor("parent-a")
    entry = confirm(a, world, [mark()]).json()["entries"][0]
    assert a.post(f"/entries/{entry['id']}/void", void_body(world, 1)).status_code == 200
    plain = {**mark(), "values": {"mood": "crying"}}
    assert confirm(a, world, [plain]).status_code == 201
    assert seen(a, world) is None


@pytest.mark.parametrize("bad", ["fever", "🥳 at 8", "<b>🥳</b>", "1", "🥳" * 17, "!"])
def test_only_pictures_are_accepted(world, bad):  # noqa: F811
    assert confirm(world.actor("parent-a"), world, [mark(bad)]).status_code == 422
