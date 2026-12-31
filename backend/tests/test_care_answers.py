"""Specs 144 and 149 through the real application on SQLite (synthetic values)."""

# ruff: noqa: F811  (the ``world`` and ``clock`` fixtures are imported from test_care_journal)
import pytest
from sqlalchemy import select
from test_care_journal import clock, confirm, decision, void_body, world  # noqa: F401

from app import care_answers, care_model
from app import care_model_wire as wire
from app.config import settings
from app.models import AuditEvent, CareEntry

# The clock of ``world`` starts on 22 December 2026 at 16:00 in Paris.
DOSE = {
    "type": "medicine",
    "occurrence": {"precision": "exact", "at": "2026-12-22T12:10:00Z"},
    "values": {"kind": "medicine", "name": "Doliprane", "amount": 2.5, "unit": "ml"},
}
MILK = {
    "type": "feeding",
    "occurrence": {"precision": "exact", "at": "2026-12-22T09:00:00Z"},
    "values": {"kind": "bottle", "amount_ml": 180},
}


def ask(actor, world, text, **more):
    return actor.post("/ask", {"journal_id": world.ids["main"], "text": text, **more})


def test_a_question_is_answered_with_its_entries_and_writes_nothing(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    saved = confirm(b, world, [DOSE, MILK])
    assert saved.status_code == 201
    body = ask(a, world, "When was the last Doliprane synthetic-marker?").json()
    assert body["understood"] is False and body["entries"] == []
    body = ask(a, world, "When was the last Doliprane?").json()
    assert body["text"] == "Last Doliprane: today at 13:10 (2 h 50 ago). Doliprane, 2.5 ml."
    assert body["used"] == 1 and body["reader"] is None
    assert [e["values"]["name"] for e in body["entries"]] == ["Doliprane"]
    advice = ask(a, world, "Can I give another Doliprane?").json()["text"]
    assert advice.startswith("Butler does not advise. Last Doliprane") and "possible" not in advice
    with world.store() as db:
        assert len(list(db.scalars(select(CareEntry)))) == 2
        rows = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type == "care.question_answered"))
        )
    assert len(rows) == 3 and "Doliprane" not in " ".join(str(r.metadata_json) for r in rows)


def test_a_voided_dose_is_not_the_last_one(world):
    a = world.actor("parent-a")
    entry = confirm(a, world, [DOSE]).json()["entries"][0]
    assert a.post(f"/entries/{entry['id']}/void", void_body(world, 1)).status_code == 200
    assert "Nothing recorded" in ask(a, world, "When was the last Doliprane?").json()["text"]


def test_the_model_gets_the_question_and_never_the_journal(world, monkeypatch):
    calls = []

    def relay(method, path, payload, limit, seconds):
        calls.append((path, payload))
        return {
            "model": "qwen4:synthetic",
            "request": {"want": "total", "type": "feeding", "period": "today"},
            "seconds": 1.2,
        }

    monkeypatch.setattr(settings, "childcare_model_enabled", True)
    monkeypatch.setattr(care_model, "ask", relay)
    a = world.actor("parent-a")
    confirm(a, world, [MILK])
    text = "roughly what quantity of milk went down so far"
    body = ask(a, world, text).json()
    assert body["text"].startswith("180 ml today") and body["reader"]["model"] == "qwen4:synthetic"
    ((path, sent),) = calls
    assert path == "/ask" and len(sent.pop("stamp")) == 64
    assert sent == {"now": "2026-12-22 16:00", "text": text, "model": None}
    # What the rules understand needs no model.
    ask(a, world, "How much milk today?")
    ask(a, world, text, reader="rules")
    assert len(calls) == 1

    def down(*_):
        raise wire.Unavailable("slow")

    monkeypatch.setattr(care_model, "ask", down)
    body = ask(a, world, text).json()
    assert body["understood"] is False and body["reader"]["reason"] == "slow"


def test_older_entries_that_were_not_read_are_said(world, monkeypatch):
    a = world.actor("parent-a")
    pear = {
        "type": "feeding",
        "occurrence": {"precision": "exact", "at": "2026-12-01T11:00:00Z"},
        "values": {"kind": "solid", "foods": ["pear"]},
    }
    again = {**pear, "occurrence": {"precision": "exact", "at": "2026-12-20T11:00:00Z"}}
    assert confirm(a, world, [pear, again, MILK]).status_code == 201
    assert "2026-12-01" in ask(a, world, "When was the first pear?").json()["text"]
    monkeypatch.setattr(care_answers, "MOST", 2)
    text = ask(a, world, "When was the first pear?").json()["text"]
    assert text.startswith("First pear since 2026-12-20: ") and "2026-12-01" not in text
    assert text.endswith("back to 2026-12-20. There may be more.")
    text = ask(a, world, "Has he had kiwi?").json()["text"]
    assert "since 2026-12-20" in text and text.endswith("back to 2026-12-20. There may be more.")
    assert confirm(a, world, [DOSE]).status_code == 201
    # Only entries of the kind that is asked for count towards the limit.
    assert "partial" not in ask(a, world, "When was the last Doliprane?").json()["text"]
    # A day that was read completely needs no warning.
    assert ask(a, world, "How much milk today?").json()["text"].startswith("180 ml today")


def test_an_entry_of_the_same_moment_that_was_left_out_makes_the_answer_partial(world, monkeypatch):
    a = world.actor("parent-a")
    at = {"precision": "exact", "at": "2026-12-22T09:00:00Z"}
    three = [
        {"type": "feeding", "occurrence": at, "values": {"kind": "bottle", "amount_ml": ml}}
        for ml in (50, 60, 70)
    ]
    for one in three:
        response = confirm(a, world, [one])
        if response.status_code == 409:  # told apart from the one before, so that all three stay
            candidate = response.json()["items"][0]["candidate"]
            told_apart = {**one, "duplicate_decision": decision(candidate, "different")}
            response = confirm(a, world, [told_apart])
        assert response.status_code == 201, response.text
    monkeypatch.setattr(care_answers, "MOST", 2)
    text = ask(a, world, "How much milk today?").json()["text"]
    assert "This answer is partial" in text and "back to 2026-12-22" in text


def test_the_handover_and_the_doctors_page(world):
    a, b = world.actor("parent-a"), world.actor("parent-b")
    confirm(b, world, [DOSE, MILK])
    body = a.post(
        "/handover", {"journal_id": world.ids["main"], "since": "2026-12-22T11:00:00Z"}
    ).json()
    found = {s["title"]: s["lines"] for s in body["sections"]}
    assert found["Medicines"] == ["today at 13:10: Doliprane, 2.5 ml"]
    assert found["Food and milk"] == ["None recorded since 12:00. Last one today at 10:00"]
    page = a.post(
        "/doctor", {"journal_id": world.ids["main"], "days": 14, "parts": ["medicines", "feeding"]}
    ).json()
    assert (page["from"], page["to"]) == ("2026-12-09", "2026-12-22")
    assert [s["part"] for s in page["sections"]] == ["medicines", "feeding"]
    assert len(page["sections"][1]["days_without"]) == 13


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/ask", {"text": ""}),
        ("/ask", {"text": "x" * 301}),
        ("/handover", {"since": "2026-12-01T00:00:00Z"}),
        ("/handover", {"since": "2026-12-23T00:00:00Z"}),
        ("/handover", {"since": "2026-12-22T00:00:00"}),
        ("/doctor", {"days": 0, "parts": ["sleep"]}),
        ("/doctor", {"days": 91, "parts": ["sleep"]}),
        ("/doctor", {"days": 14, "parts": []}),
        ("/doctor", {"days": 14, "parts": ["finance"]}),
    ],
)
def test_out_of_range_requests_are_refused(world, path, body):
    response = world.actor("parent-a").post(path, {"journal_id": world.ids["main"], **body})
    assert response.status_code == 422


def test_everyone_else_is_refused_alike(world):
    for path, body in (
        ("/ask", {"text": "How much milk today?"}),
        ("/handover", {"since": "2026-12-22T11:00:00Z"}),
        ("/doctor", {"days": 14, "parts": ["medicines"]}),
    ):
        for slug in ("household", "admin", "parent-c", "parent-x"):
            response = world.actor(slug).post(path, {"journal_id": world.ids["main"], **body})
            assert (response.status_code, response.json()) == (403, {"detail": "Access denied"})
