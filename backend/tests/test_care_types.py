"""Spec 121: pure rules (no database)."""

import importlib.util
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import care_types as t
from app import models

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)


def item(**changes):
    return t.ConfirmItem.model_validate({"type": "feeding", **changes})


def test_lock_key_is_a_stable_signed_32_bit_value_per_journal():
    first, second = uuid.UUID(int=1), uuid.UUID(int=2)
    assert t.lock_key(first) == t.lock_key(first)
    assert t.lock_key(first) != t.lock_key(second)
    assert -(2**31) <= t.lock_key(first) < 2**31
    assert t.LOCK_NAMESPACE == 1508311


def test_entry_types_match_the_model_and_the_migration():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "0057_care_journal.py"
    spec = importlib.util.spec_from_file_location("migration_0057", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert t.ENTRY_TYPES == models.CARE_ENTRY_TYPES == module.TYPES
    assert module.revision == "0057_care_journal"
    assert module.down_revision == "0056_background_ocr_jobs"


def test_values_are_canonical_typed_and_only_what_was_provided():
    assert t.canonical_values("feeding", {}) == {}
    assert t.canonical_values("feeding", {"amount_ml": "120.50", "kind": "bottle"}) == {
        "amount_ml": "120.5",
        "kind": "bottle",
    }
    assert t.canonical_values("feeding", {"amount_ml": 120}) == {"amount_ml": "120"}
    assert t.canonical_values("feeding", {"foods": ["pear", "oats"]})["foods"] == ["pear", "oats"]
    assert t.canonical_values("temperature", {"value": "38.5", "unit": "C"}) == {
        "value": "38.5",
        "unit": "C",
    }
    assert t.canonical_values("growth", {"weight_g": 7200}) == {"weight_g": "7200"}


@pytest.mark.parametrize(
    "entry_type,raw",
    [
        ("feeding", {"amount_ml": None}),
        ("feeding", {"amount_ml": True}),
        ("feeding", {"amount_ml": 0}),
        ("feeding", {"amount_ml": -5}),
        ("feeding", {"duration_min": "5"}),
        ("feeding", {"duration_min": 5.5}),
        ("feeding", {"unknown": 1}),
        ("feeding", {"kind": "  "}),
        ("feeding", {"foods": []}),
        ("feeding", {"foods": [""]}),
        ("diaper", {"kind": "huge"}),
        ("medicine", {"amount": 5}),
        ("medicine", {"unit": "ml"}),
        ("medicine", {"amount": 5, "unit": "pounds"}),
        ("temperature", {"value": 38}),
        ("temperature", {"unit": "C"}),
        ("temperature", {"value": 99, "unit": "C"}),
        ("temperature", {"value": 38, "unit": "F"}),
        ("observation", {}),
        ("observation", {"text": " "}),
        ("milestone", {}),
        ("growth", {"weight_g": 0}),
    ],
)
def test_invalid_values_are_refused(entry_type, raw):
    with pytest.raises((ValueError, ValidationError)):
        t.canonical_values(entry_type, raw)


def test_unknown_type_and_non_object_values_are_refused():
    with pytest.raises(ValueError):
        t.canonical_values("nap", {})
    with pytest.raises(ValueError):
        t.canonical_values("feeding", ["bottle"])


def test_digest_ignores_representation_and_ui_ref_but_not_content():
    journal = uuid.UUID(int=7)
    one = item(values={"amount_ml": 120, "kind": "bottle"}, ref="p1")
    two = item(values={"kind": "bottle", "amount_ml": "120.0"}, ref="other")
    assert t.payload_digest(journal, [one.canonical()]) == t.payload_digest(
        journal, [two.canonical()]
    )
    changed = item(values={"kind": "bottle", "amount_ml": 121})
    noted = item(values={"kind": "bottle", "amount_ml": 120}, note="synthetic note")
    base = t.payload_digest(journal, [one.canonical()])
    assert t.payload_digest(journal, [changed.canonical()]) != base
    assert t.payload_digest(journal, [noted.canonical()]) != base
    assert t.payload_digest(uuid.UUID(int=8), [one.canonical()]) != base
    assert t.payload_digest(journal, [one.canonical(), one.canonical()]) != base
    assert len(base) == 64


def test_digest_binds_the_duplicate_decision_and_list_order():
    journal = uuid.UUID(int=7)
    decision = {
        "decision": "same",
        "candidate_id": str(uuid.UUID(int=9)),
        "candidate_revision": 1,
    }
    plain, decided = item(), item(duplicate_decision=decision)
    assert t.payload_digest(journal, [plain.canonical()]) != t.payload_digest(
        journal, [decided.canonical()]
    )
    a, b = item(values={"kind": "bottle"}), item(type="diaper")
    assert t.payload_digest(journal, [a.canonical(), b.canonical()]) != t.payload_digest(
        journal, [b.canonical(), a.canonical()]
    )


def test_canonical_instants_are_utc_with_fixed_precision():
    local = datetime(2026, 12, 22, 14, 30, tzinfo=timedelta(hours=1) and UTC)
    assert t.canonical_instant(local) == "2026-12-22T14:30:00.000000Z"
    paris = t.OccurrenceInput.model_validate({"at": "2026-12-22T15:30:00+01:00"})
    assert paris.canonical()["at"] == "2026-12-22T14:30:00.000000Z"


def test_occurrence_shapes():
    assert t.OccurrenceInput().precision == "exact" and not t.OccurrenceInput().explicit
    assert t.OccurrenceInput(at=NOW).explicit
    assert t.OccurrenceInput(precision="date_only", on=date(2026, 12, 1)).explicit
    assert t.OccurrenceInput(precision="unknown").explicit
    for bad in (
        {"precision": "date_only"},
        {"precision": "date_only", "on": "2026-12-01", "at": NOW.isoformat()},
        {"precision": "unknown", "on": "2026-12-01"},
        {"precision": "exact", "on": "2026-12-01"},
        {"at": "2026-12-22T15:00:00"},
        {"at": "1990-01-01T00:00:00Z"},
        {"precision": "approximately"},
        {"extra": 1},
    ):
        with pytest.raises(ValidationError):
            t.OccurrenceInput.model_validate(bad)


def test_resolution_defaults_to_entry_time_and_keeps_explicit_values():
    default = t.resolve_occurrence(t.OccurrenceInput(), NOW)
    assert (default.precision, default.at, default.source) == ("exact", NOW, "entry_time")
    explicit = t.resolve_occurrence(t.OccurrenceInput(at=NOW - timedelta(hours=2)), NOW)
    assert (explicit.at, explicit.source) == (NOW - timedelta(hours=2), "explicit")
    fixed = t.resolve_occurrence(t.OccurrenceInput(at=NOW), NOW, correction=True)
    assert fixed.source == "correction"
    uncertain = t.resolve_occurrence(t.OccurrenceInput(precision="unknown"), NOW)
    assert (uncertain.at, uncertain.on, uncertain.source) == (None, None, "explicit")
    with pytest.raises(ValueError):
        t.resolve_occurrence(t.OccurrenceInput(), NOW, correction=True)


def test_future_times_are_refused_except_for_appointments_and_within_the_tolerance():
    later = t.resolve_occurrence(t.OccurrenceInput(at=NOW + timedelta(hours=2)), NOW)
    today = NOW.date()
    assert t.future_problem("feeding", later, NOW, today)
    assert not t.future_problem("appointment", later, NOW, today)
    near = t.resolve_occurrence(t.OccurrenceInput(at=NOW + timedelta(minutes=4)), NOW)
    assert not t.future_problem("feeding", near, NOW, today)
    unknown = t.resolve_occurrence(t.OccurrenceInput(precision="unknown"), NOW)
    assert not t.future_problem("feeding", unknown, NOW, today)


def test_date_only_occurrences_after_today_are_future_except_for_appointments():
    today = NOW.date()
    ahead = t.resolve_occurrence(
        t.OccurrenceInput(precision="date_only", on=today + timedelta(days=1)), NOW
    )
    same = t.resolve_occurrence(t.OccurrenceInput(precision="date_only", on=today), NOW)
    assert t.future_problem("diaper", ahead, NOW, today)
    assert not t.future_problem("diaper", same, NOW, today)
    assert not t.future_problem("appointment", ahead, NOW, today)


@pytest.mark.parametrize(
    "bad",
    [
        {"precision": "date_only", "on": "9999-12-31"},
        {"precision": "date_only", "on": "0001-01-01"},
        {"at": "9999-12-31T23:59:59Z"},
        {"at": "0001-01-01T00:00:00+14:00"},
    ],
)
def test_extreme_occurrences_are_rejected_by_validation(bad):
    with pytest.raises(ValidationError):
        t.OccurrenceInput(**bad)


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31", "1999-12-31"])
def test_extreme_timeline_days_are_rejected_by_validation(day):
    with pytest.raises(ValidationError):
        t.TimelineRequest(journal_id=uuid.uuid4(), day=day)


def test_requests_reject_unknown_fields_and_bad_keys():
    good = {
        "journal_id": str(uuid.uuid4()),
        "submission_key": "abcdefgh",
        "items": [{"type": "diaper"}],
    }
    assert t.ConfirmRequest.model_validate(good).items[0].values == {}
    for bad in (
        {**good, "submission_key": "short"},
        {**good, "submission_key": "has space here"},
        {**good, "items": []},
        {**good, "items": [{"type": "nap"}]},
        {**good, "items": [{"type": "diaper", "kind": "wet"}]},
        {**good, "extra": 1},
    ):
        with pytest.raises(ValidationError):
            t.ConfirmRequest.model_validate(bad)
    with pytest.raises(ValidationError):
        t.CorrectRequest.model_validate({"journal_id": str(uuid.uuid4()), "expected_revision": 1})
    with pytest.raises(ValidationError):
        t.CorrectRequest.model_validate(
            {
                "journal_id": str(uuid.uuid4()),
                "expected_revision": 1,
                "occurrence": {"precision": "exact"},
            }
        )
    with pytest.raises(ValidationError):
        t.Decision.model_validate(
            {
                "decision": "different",
                "candidate_id": str(uuid.uuid4()),
                "candidate_revision": 1,
                "resolutions": {"kind": "use_incoming"},
            }
        )
