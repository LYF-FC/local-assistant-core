"""Spec 121 note import on SQLite through the real app and real login. Synthetic notes only.

SQLite cannot prove locking, grants, trigger functions or the isolation level; those cases are in
``integration/test_care_import_postgres.py``.
"""

import json
import uuid

import pytest
from care_note_fixtures import NOTE_V1, b64, docx, large_docx
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import func, select
from test_care_journal import PEOPLE, Actor, Clock, confirm, timeline

from app import care_docx
from app import care_provisioning as ops
from app.manage import provision
from app.models import (
    AuditEvent,
    CareConfirmationReceipt,
    CareEntry,
    CareEntryRevision,
    Task,
    TaskReminder,
    User,
)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def world(auth_client, auth_store, clock):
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


def rows(world, model):
    with world.store() as db:
        return db.scalar(select(func.count()).select_from(model))


def preview(actor, world, paragraphs=None, *, data=None, journal=None):
    content = data if data is not None else docx(paragraphs)
    return actor.post(
        "/import/preview",
        {"journal_id": journal or world.ids["main"], "content_base64": b64(content)},
    )


def do_import(actor, world, paragraphs, choices, *, key=None, data=None, journal=None):
    content = data if data is not None else docx(paragraphs)
    return actor.post(
        "/import/confirm",
        {
            "journal_id": journal or world.ids["main"],
            "submission_key": key or uuid.uuid4().hex,
            "content_base64": b64(content),
            "choices": choices,
        },
    )


def refs(response, *states):
    return [i["ref"] for i in response.json()["items"] if i["state"] in states]


def import_new(actor, world, paragraphs, **extra):
    seen = preview(actor, world, paragraphs)
    assert seen.status_code == 200, seen.text
    return do_import(actor, world, paragraphs, [{"ref": r} for r in refs(seen, "new")], **extra)


def entries_on(actor, world, day):
    body = timeline(actor, world, day=day).json()
    return body["entries"] + body["date_only"]


# --- preview ----------------------------------------------------------------------------------


def test_preview_writes_nothing_but_counts_and_shows_states(world):
    a = world.actor("parent-a")
    seen = preview(a, world, NOTE_V1)
    assert seen.status_code == 200
    body = seen.json()
    assert body["counts"] == {
        "new": 5,
        "already_imported": 0,
        "possible_duplicate": 0,
        "review": 0,
        "not_in_file": 0,
    }
    assert body["original_kept"] is False
    first = body["items"][0]
    assert (first["paragraph"], first["type"], first["time"], first["date"]) == (
        2,
        "feeding",
        "08:30",
        "2026-03-14",
    )
    assert rows(world, CareEntry) == rows(world, CareEntryRevision) == 0
    assert rows(world, CareConfirmationReceipt) == 0
    with world.store() as db:
        audit = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "care.import_previewed")
        )
        text = " ".join(
            str(r.metadata_json) + str(r.before_json) + str(r.after_json) for r in audit
        )
    assert "carrot" not in text and "bottle" not in text and first["ref"] not in text


# --- importing, replay and updated snapshots --------------------------------------------------


def test_import_saves_typed_entries_with_times_notes_and_provenance(world):
    a = world.actor("parent-a")
    saved = import_new(a, world, NOTE_V1)
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert (body["imported"], body["already_imported"], body["replayed"]) == (5, 0, False)
    day = {e["type"]: e for e in entries_on(a, world, "2026-03-14")}
    assert day["feeding"]["occurrence"]["at"] in {
        "2026-03-14T07:30:00Z",
        "2026-03-14T11:15:00Z",
    }
    meal = next(
        e
        for e in entries_on(a, world, "2026-03-14")
        if e["values"].get("foods") == ["carrot", "chicken"]
    )
    assert (
        meal["occurrence"]["at"] == "2026-03-14T11:15:00Z"
        and meal["note"] == "12:15 ate carrot and chicken"
    )
    assert meal["occurrence"]["source"] == "explicit"
    history = a.post(f"/entries/{meal['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert history["revisions"][0]["provenance"] == {
        "kind": "note_import",
        "paragraph": 4,
        "reading": "as_written",
    }
    with world.store() as db:
        stored = db.scalars(select(CareEntryRevision.snapshot)).all()
    assert all(s["provenance"]["kind"] == "note_import" for s in stored)
    assert all(len(s["provenance"]["line_key"]) == 64 for s in stored)
    # The history a parent sees never carries the line key or the file digest.
    assert "line_key" not in json.dumps(history) and "source_sha256" not in json.dumps(history)


def test_a_repeat_import_writes_nothing_under_the_same_or_a_new_key(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    key = "retry-key-1"
    first = import_new(a, world, NOTE_V1, key=key)
    again = import_new_with_key(a, world, key)
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert again.json()["receipt"] == first.json()["receipt"]
    fresh = preview(b, world, NOTE_V1)
    assert fresh.json()["counts"]["already_imported"] == 5 and fresh.json()["counts"]["new"] == 0
    # Even forced, the second parent's confirmation of already imported lines writes nothing.
    forced = do_import(b, world, NOTE_V1, [{"ref": i["ref"]} for i in fresh.json()["items"]])
    assert forced.status_code == 200
    assert (forced.json()["imported"], forced.json()["already_imported"]) == (0, 5)
    assert rows(world, CareEntry) == 5 and rows(world, CareConfirmationReceipt) == 1


def import_new_with_key(actor, world, key):
    seen = preview(actor, world, NOTE_V1)
    return do_import(
        actor, world, NOTE_V1, [{"ref": i["ref"]} for i in seen.json()["items"]], key=key
    )


def test_a_changed_request_under_a_used_key_is_refused_unchanged(world):
    a = world.actor("parent-a")
    import_new(a, world, NOTE_V1, key="same-key-77")
    other = [*NOTE_V1, "16:00 sleep 30 min"]
    seen = preview(a, world, other)
    clash = do_import(a, world, other, [{"ref": r} for r in refs(seen, "new")], key="same-key-77")
    assert clash.status_code == 409 and clash.json()["code"] == "submission_key_payload_changed"
    assert rows(world, CareEntry) == 5


def test_an_updated_full_snapshot_appends_reorders_and_drops_lines_without_touching_saved_entries(
    world,
):
    a = world.actor("parent-a")
    import_new(a, world, NOTE_V1)
    appended = [*NOTE_V1, "16:00 sleep 30 min"]
    seen = preview(a, world, appended)
    assert seen.json()["counts"]["new"] == 1 and seen.json()["counts"]["already_imported"] == 5
    assert do_import(a, world, appended, [{"ref": r} for r in refs(seen, "new")]).status_code == 201
    shuffled = [
        NOTE_V1[0],
        *reversed(NOTE_V1[1:4]),
        NOTE_V1[4],
        *reversed(NOTE_V1[5:]),
        "16:00 sleep 30 min",
    ]
    counts = preview(a, world, shuffled).json()["counts"]
    assert (counts["new"], counts["already_imported"], counts["not_in_file"]) == (0, 6, 0)
    trimmed = [NOTE_V1[0], NOTE_V1[1]]
    counts = preview(a, world, trimmed).json()["counts"]
    assert (counts["already_imported"], counts["new"], counts["not_in_file"]) == (1, 0, 5)
    assert rows(world, CareEntry) == 6 and rows(world, CareEntryRevision) == 6


def test_a_rewritten_date_layout_keeps_every_line_recognised(world):
    a = world.actor("parent-a")
    import_new(a, world, NOTE_V1)
    layout = ["14 March 2026", *NOTE_V1[1:4], "Sunday 15/03/2026", *NOTE_V1[5:]]
    assert preview(a, world, layout).json()["counts"]["already_imported"] == 5


# --- edited lines: the ambiguous correction ---------------------------------------------------


def edited_note(amount="150"):
    return ["2026-03-14", f"08:30 bottle {amount} ml", "09:10 wet diaper"]


def test_an_edited_line_next_to_its_old_entry_asks_and_never_rewrites_silently(world):
    a = world.actor("parent-a")
    import_new(a, world, edited_note("120"))
    seen = preview(a, world, edited_note("150"))
    item = next(i for i in seen.json()["items"] if i["state"] == "possible_duplicate")
    old = item["possible_duplicate"]
    assert old["values"]["amount_ml"] == "120"
    unanswered = do_import(a, world, edited_note("150"), [{"ref": item["ref"]}])
    assert unanswered.status_code == 409 and unanswered.json()["code"] == "decision_required"
    same = {"decision": "same", "candidate_id": old["id"], "candidate_revision": old["revision"]}
    review = do_import(
        a, world, edited_note("150"), [{"ref": item["ref"], "duplicate_decision": same}]
    )
    assert review.status_code == 409 and review.json()["code"] == "conflicts_require_review"
    fields = {c["field"] for c in review.json()["items"][0]["conflicts"]}
    assert "amount_ml" in fields
    answered = {**same, "resolutions": {field: "use_incoming" for field in fields}}
    done = do_import(
        a, world, edited_note("150"), [{"ref": item["ref"], "duplicate_decision": answered}]
    )
    assert done.status_code == 201, done.text
    assert done.json()["entries"][0]["revision"] == 2
    assert rows(world, CareEntry) == 2
    revisions = a.post(f"/entries/{old['id']}/history", {"journal_id": world.ids["main"]}).json()[
        "revisions"
    ]
    assert [r["values"]["amount_ml"] for r in revisions] == ["120", "150"]
    assert revisions[1]["provenance"]["kind"] == "note_import"
    # The edited note is now fully recognised, and so is the old version it replaced the entry of.
    assert preview(a, world, edited_note("150")).json()["counts"]["already_imported"] == 2
    assert preview(a, world, edited_note("120")).json()["counts"]["already_imported"] == 2


def test_an_edited_line_can_be_kept_as_a_different_event(world):
    a = world.actor("parent-a")
    import_new(a, world, edited_note("120"))
    item = next(
        i
        for i in preview(a, world, edited_note("150")).json()["items"]
        if i["state"] == "possible_duplicate"
    )
    old = item["possible_duplicate"]
    different = {
        "decision": "different",
        "candidate_id": old["id"],
        "candidate_revision": old["revision"],
    }
    done = do_import(
        a, world, edited_note("150"), [{"ref": item["ref"], "duplicate_decision": different}]
    )
    assert done.status_code == 201 and rows(world, CareEntry) == 3
    unchanged = a.post(f"/entries/{old['id']}/read", {"journal_id": world.ids["main"]}).json()
    assert unchanged["revision"] == 1


def test_a_stale_decision_asks_again(world):
    a = world.actor("parent-a")
    import_new(a, world, edited_note("120"))
    item = next(
        i
        for i in preview(a, world, edited_note("150")).json()["items"]
        if i["state"] == "possible_duplicate"
    )
    old = item["possible_duplicate"]
    assert (
        a.post(
            f"/entries/{old['id']}/correct",
            {"journal_id": world.ids["main"], "expected_revision": 1, "note": "checked"},
        ).status_code
        == 200
    )
    stale = {
        "decision": "different",
        "candidate_id": old["id"],
        "candidate_revision": old["revision"],
    }
    result = do_import(
        a, world, edited_note("150"), [{"ref": item["ref"], "duplicate_decision": stale}]
    )
    assert result.status_code == 409 and result.json()["code"] == "stale_decision"


# --- existing history, food and medicine ------------------------------------------------------


def test_an_existing_typed_food_entry_is_a_candidate_and_is_never_overwritten_silently(world):
    b = world.actor("parent-b")
    typed = confirm(
        b,
        world,
        [
            {
                "type": "feeding",
                "occurrence": {"precision": "exact", "at": "2026-03-14T11:10:00Z"},
                "values": {"kind": "solid", "foods": ["pear"]},
            }
        ],
    )
    assert typed.status_code == 201
    a = world.actor("parent-a")
    seen = preview(a, world, NOTE_V1)
    meal = next(i for i in seen.json()["items"] if i["state"] == "possible_duplicate")
    assert meal["possible_duplicate"]["values"]["foods"] == ["pear"] and meal["text"].endswith(
        "chicken"
    )
    others = [{"ref": r} for r in refs(seen, "new")]
    old = meal["possible_duplicate"]
    keep = {
        "decision": "same",
        "candidate_id": old["id"],
        "candidate_revision": 1,
        "resolutions": {"foods": "keep_existing", "occurrence": "keep_existing"},
    }
    done = do_import(a, world, NOTE_V1, [*others, {"ref": meal["ref"], "duplicate_decision": keep}])
    assert done.status_code == 201, done.text
    merged = a.post(f"/entries/{old['id']}/read", {"journal_id": world.ids["main"]}).json()
    assert merged["values"]["foods"] == ["pear"] and merged["revision"] == 2
    assert {c["display_name"] for c in merged["contributors"]} == {
        "Synthetic parent-a",
        "Synthetic parent-b",
    }
    history = a.post(f"/entries/{old['id']}/history", {"journal_id": world.ids["main"]}).json()
    assert history["revisions"][0]["values"]["foods"] == ["pear"]
    assert preview(a, world, NOTE_V1).json()["counts"]["already_imported"] == 5


def void_entry(actor, world, entry_id, reason="synthetic-void-reason"):
    body = {"journal_id": world.ids["main"], "expected_revision": 1, "reason": reason}
    return actor.post(f"/entries/{entry_id}/void", body)


def test_a_voided_imported_entry_stays_imported_and_is_never_written_again(world):
    a = world.actor("parent-a")
    assert import_new(a, world, NOTE_V1).status_code == 201
    meal = next(
        e
        for e in entries_on(a, world, "2026-03-14")
        if e["values"].get("foods") == ["carrot", "chicken"]
    )
    assert void_entry(a, world, meal["id"]).status_code == 200
    assert not [e for e in entries_on(a, world, "2026-03-14") if e["id"] == meal["id"]]
    seen = preview(a, world, NOTE_V1)
    assert seen.json()["counts"]["already_imported"] == 5 and seen.json()["counts"]["new"] == 0
    again = do_import(a, world, NOTE_V1, [{"ref": i["ref"]} for i in seen.json()["items"]])
    assert (again.status_code, again.json()["imported"], again.json()["already_imported"]) == (
        200,
        0,
        5,
    )
    assert rows(world, CareEntry) == 5


def test_a_voided_typed_entry_is_not_offered_as_a_duplicate_of_an_imported_line(world):
    b, a = world.actor("parent-b"), world.actor("parent-a")
    typed = confirm(
        b,
        world,
        [
            {
                "type": "feeding",
                "occurrence": {"precision": "exact", "at": "2026-03-14T11:10:00Z"},
                "values": {"kind": "solid", "foods": ["pear"]},
            }
        ],
    )
    assert typed.status_code == 201
    assert preview(a, world, NOTE_V1).json()["counts"]["possible_duplicate"] == 1
    assert void_entry(b, world, typed.json()["entries"][0]["id"]).status_code == 200
    counts = preview(a, world, NOTE_V1).json()["counts"]
    assert (counts["possible_duplicate"], counts["new"]) == (0, 5)
    assert import_new(a, world, NOTE_V1).status_code == 201


def test_the_importing_parents_own_recent_medicine_is_a_candidate_by_name(world):
    a = world.actor("parent-a")
    typed = confirm(
        a,
        world,
        [
            {
                "type": "medicine",
                "occurrence": {"precision": "exact", "at": "2026-03-15T08:30:00Z"},
                "values": {"kind": "medicine", "name": "Vitamin D", "amount": 2, "unit": "drops"},
            }
        ],
    )
    assert typed.status_code == 201
    seen = preview(a, world, NOTE_V1).json()
    duplicate = [i for i in seen["items"] if i["state"] == "possible_duplicate"]
    assert [i["type"] for i in duplicate] == ["medicine"]
    assert duplicate[0]["possible_duplicate"]["values"]["name"] == "Vitamin D"


def test_historical_medicine_lines_become_history_and_create_no_reminder_or_task(world):
    a = world.actor("parent-a")
    before = (rows(world, TaskReminder), rows(world, Task))
    saved = import_new(a, world, NOTE_V1)
    assert saved.status_code == 201
    kinds = {e["type"] for e in entries_on(a, world, "2026-03-15")}
    assert {"medicine", "temperature"} <= kinds
    assert (rows(world, TaskReminder), rows(world, Task)) == before


# --- lines that need an answer ----------------------------------------------------------------


def test_an_ambiguous_date_is_never_guessed(world):
    a = world.actor("parent-a")
    note = ["05/06/2026", "08:30 bottle 120 ml"]
    seen = preview(a, world, note)
    item = seen.json()["items"][0]
    assert item["state"] == "review" and item["review"] == "ambiguous_date"
    assert item["requires"] == ["reading"] and item["blocked"] is False and item["date"] is None
    assert item["readings"] == {"dmy": "2026-06-05", "mdy": "2026-05-06"}
    assert do_import(a, world, note, [{"ref": item["ref"]}]).status_code == 422
    assert rows(world, CareEntry) == 0
    done = do_import(a, world, note, [{"ref": item["ref"], "reading": "mdy"}])
    assert done.status_code == 201
    assert entries_on(a, world, "2026-05-06") and not entries_on(a, world, "2026-06-05")
    # The same line is recognised afterwards whichever reading was chosen.
    assert preview(a, world, note).json()["items"][0]["state"] == "already_imported"


def test_unrecognised_lines_need_an_explicit_choice_and_become_observations(world):
    a = world.actor("parent-a")
    note = ["2026-03-14", "went to the market with friends", "08:30 bottle 120 ml"]
    seen = preview(a, world, note)
    odd = next(i for i in seen.json()["items"] if i["review"] == "unrecognized")
    assert odd["requires"] == ["as_observation"] and odd["type"] is None
    assert do_import(a, world, note, [{"ref": odd["ref"]}]).status_code == 422
    done = do_import(a, world, note, [{"ref": odd["ref"], "as_observation": True}])
    assert done.status_code == 201
    entry = done.json()["entries"][0]
    assert entry["type"] == "observation" and "market" in entry["values"]["text"]
    assert entry["occurrence"]["precision"] == "date_only"


def test_a_repeated_identical_line_needs_allow_repeat(world):
    a = world.actor("parent-a")
    note = ["2026-03-14", "08:30 wet diaper", "08:30 wet diaper"]
    seen = preview(a, world, note)
    repeat = next(i for i in seen.json()["items"] if i["review"] == "repeated_line")
    assert repeat["requires"] == ["allow_repeat"]
    first = [{"ref": r} for r in refs(seen, "new")]
    assert do_import(a, world, note, [*first, {"ref": repeat["ref"]}]).status_code == 422
    assert do_import(a, world, note, first).status_code == 201
    assert rows(world, CareEntry) == 1


@pytest.mark.parametrize(
    ("note", "kind"),
    [
        (["08:30 bottle 120 ml"], "no_date"),
        (["31/02/2026", "08:30 bottle 120 ml"], "unreadable_date"),
        (["2027-01-10", "08:30 bottle 120 ml"], "future"),
        (["1999-01-10", "08:30 bottle 120 ml"], "unreadable_date"),
        (["2026-03-14", "x" * 501], "too_long"),
    ],
)
def test_lines_that_cannot_be_dated_or_are_in_the_future_are_blocked(world, note, kind):
    a = world.actor("parent-a")
    seen = preview(a, world, note)
    item = seen.json()["items"][0]
    assert (item["state"], item["review"], item["blocked"], item["requires"]) == (
        "review",
        kind,
        True,
        [],
    )
    refused = do_import(a, world, note, [{"ref": item["ref"]}])
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_choice"
    assert rows(world, CareEntry) == 0


def test_choices_must_name_distinct_lines_of_that_very_file(world):
    a = world.actor("parent-a")
    seen = preview(a, world, NOTE_V1)
    ref = refs(seen, "new")[0]
    assert do_import(a, world, NOTE_V1, [{"ref": "0" * 64}]).status_code == 422
    assert do_import(a, world, NOTE_V1, [{"ref": ref}, {"ref": ref}]).status_code == 422
    assert do_import(a, world, NOTE_V1[:1] + ["12:00 sleep"], [{"ref": ref}]).status_code == 422
    assert do_import(a, world, NOTE_V1, [{"ref": ref, "reading": "dmy"}]).status_code == 422
    assert do_import(a, world, NOTE_V1, [{"ref": ref, "as_observation": True}]).status_code == 422
    assert (
        a.post(
            "/import/confirm",
            {
                "journal_id": world.ids["main"],
                "submission_key": "abcdefgh1",
                "content_base64": b64(docx(NOTE_V1)),
                "choices": [{"ref": ref, "mystery": 1}],
            },
        ).status_code
        == 422
    )
    assert rows(world, CareEntry) == 0


# --- hostile files ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"not a zip at all", "not_docx"),
        (docx([], xml='<!DOCTYPE x [<!ENTITY e "x">]><w:document/>'), "unsafe_document"),
        (docx(["", " "]), "no_text"),
        (docx(["2026-03-14", "2026-03-15"]), "no_text"),
        (b"x" * (care_docx.MAX_FILE_BYTES + 1), "too_large"),
    ],
)
def test_hostile_or_empty_files_are_refused_with_a_closed_code_and_write_nothing(world, data, code):
    a = world.actor("parent-a")
    for response in (
        preview(a, world, data=data),
        do_import(a, world, None, [{"ref": "a" * 64}], data=data),
    ):
        assert response.status_code == 422 and response.json()["code"] == code
        assert "x" * 50 not in response.text
    assert rows(world, CareEntry) == rows(world, CareConfirmationReceipt) == 0


def test_a_malformed_body_is_a_422_before_anything_is_read(world):
    a = world.actor("parent-a")
    for body in (
        {"journal_id": world.ids["main"], "content_base64": "!!!notbase64!!!"},
        {
            "journal_id": world.ids["main"],
            "content_base64": b64(docx(NOTE_V1)),
            "filename": "x.docx",
        },
        {"journal_id": world.ids["main"]},
    ):
        assert a.post("/import/preview", body).status_code == 422
    assert rows(world, CareEntry) == 0


# --- size: an actual compressed file over 200 KiB -----------------------------------------------


def test_an_actual_compressed_file_over_200_kib_is_previewed_and_confirmed(world):
    a = world.actor("parent-a")
    big = large_docx(NOTE_V1, media_bytes=210 * 1024)
    assert 200 * 1024 < len(big) < care_docx.MAX_FILE_BYTES  # compressed size, not a padded request
    assert len(b64(big)) > 64 * 1024  # the old proxy bound could never have carried it
    seen = preview(a, world, data=big)
    assert seen.status_code == 200 and seen.json()["counts"]["new"] == 5
    done = do_import(a, world, None, [{"ref": r} for r in refs(seen, "new")], data=big)
    assert done.status_code == 201 and done.json()["imported"] == 5
    assert rows(world, CareEntry) == 5
    again = preview(a, world, data=big)
    assert again.json()["counts"]["already_imported"] == 5


def test_a_file_just_over_the_cap_is_refused_with_a_code_and_far_over_by_the_schema(world):
    a = world.actor("parent-a")
    real = large_docx(NOTE_V1, media_bytes=400 * 1024)
    just_over = real + b"\0" * (
        care_docx.MAX_FILE_BYTES + 1 - len(real)
    )  # a valid zip with trailing bytes
    assert len(just_over) == care_docx.MAX_FILE_BYTES + 1
    for response in (
        preview(a, world, data=just_over),
        do_import(a, world, None, [{"ref": "a" * 64}], data=just_over),
    ):
        assert response.status_code == 422 and response.json()["code"] == "too_large"
    way_over = b"x" * (
        2 * 1024 * 1024
    )  # base64 beyond the schema bound: refused before it is decoded
    for response in (
        preview(a, world, data=way_over),
        do_import(a, world, None, [{"ref": "a" * 64}], data=way_over),
    ):
        assert response.status_code == 422 and "code" not in response.json()
    assert rows(world, CareEntry) == rows(world, CareConfirmationReceipt) == 0


def test_a_large_body_is_still_authenticated_and_scoped_first(world, auth_client):
    big = large_docx(NOTE_V1, media_bytes=210 * 1024)
    body = {"journal_id": world.ids["main"], "content_base64": b64(big)}
    assert auth_client.post("/api/v1/care/import/preview", json=body).status_code in {401, 403}
    assert world.actor("parent-a").post("/import/preview", body, headers={}).status_code == 403
    for slug in ("parent-c", "parent-x", "household"):
        stranger = world.actor(slug)
        assert preview(stranger, world, data=big).status_code == 403
        assert do_import(stranger, world, None, [{"ref": "a" * 64}], data=big).status_code == 403
    assert rows(world, CareEntry) == rows(world, CareConfirmationReceipt) == 0


# --- negative visibility ----------------------------------------------------------------------


@pytest.mark.parametrize("slug", ["parent-c", "parent-x", "household", "admin"])
def test_only_active_members_with_the_parent_scope_can_import(world, slug):
    stranger, parent = world.actor(slug), world.actor("parent-a")
    import_new(parent, world, NOTE_V1)
    good = docx(NOTE_V1)
    for data in (good, b"garbage", docx(["", " "])):
        for response in (
            preview(stranger, world, data=data),
            do_import(stranger, world, None, [{"ref": "a" * 64}], data=data),
        ):
            assert response.status_code == 403 and response.json() == {"detail": "Access denied"}
    assert rows(world, CareEntry) == 5 and rows(world, CareConfirmationReceipt) == 1
    # A member of another journal learns nothing of the first by naming the other.
    if slug == "parent-x":
        elsewhere = preview(stranger, world, NOTE_V1, journal=world.ids["other"])
        assert elsewhere.status_code == 200 and elsewhere.json()["counts"]["already_imported"] == 0
        assert rows(world, CareEntry) == 5


def test_missing_session_csrf_and_foreign_origin_are_refused(world, auth_client):
    a = world.actor("parent-a")
    body = {"journal_id": world.ids["main"], "content_base64": b64(docx(NOTE_V1))}
    assert a.post("/import/preview", body, headers={}).status_code == 403
    with_origin = a.client.post(
        "/api/v1/care/import/preview",
        json=body,
        headers={**a.headers, "Origin": "https://evil.example"},
    )
    assert with_origin.status_code == 403
    assert auth_client.post("/api/v1/care/import/preview", json=body).status_code in {401, 403}


def test_revocation_denies_an_existing_session_before_and_after_a_preview(world):
    r = world.actor("parent-r")
    assert preview(r, world, NOTE_V1).status_code == 200
    with world.store.begin() as db:
        ops.revoke_member(db, uuid.UUID(world.ids["main"]), db.get(User, world.ids["parent-r"]))
    assert preview(r, world, NOTE_V1).status_code == 403
    assert import_new_blind(r, world).status_code == 403
    assert rows(world, CareEntry) == 0


def import_new_blind(actor, world):
    return do_import(actor, world, NOTE_V1, [{"ref": "b" * 64}])


def test_imported_content_stays_out_of_the_audit_trail_and_other_journals(world):
    a, x = world.actor("parent-a"), world.actor("parent-x")
    saved = import_new(a, world, NOTE_V1)
    other = x.post("/timeline", {"journal_id": world.ids["other"], "day": "2026-03-14"}).json()
    assert (
        other["entries"] == other["date_only"] == other["uncertain"] == []
        and other["latest"] is None
    )
    with world.store() as db:
        events = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("care.import%")))
        )
    text = " ".join(str(e.metadata_json) + str(e.before_json) + str(e.after_json) for e in events)
    for marker in ("carrot", "chicken", "bottle", "120", "line_key", "source_sha256"):
        assert marker not in text
    confirmed = next(e for e in events if e.event_type == "care.import_confirmed")
    assert confirmed.scope_key == "parents_child"
    assert confirmed.metadata_json["entry_ids"] == [e["id"] for e in saved.json()["entries"]]
    assert confirmed.metadata_json["already_imported"] == 0
