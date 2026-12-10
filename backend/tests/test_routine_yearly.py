"""Spec 097: yearly routines and the bounded holiday list. Synthetic members and dates only."""

from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import select
from test_approvals import signin
from test_routines import BASE, call, create, days, values

from alembic import command
from app import identity, routine_worker
from app import routine_contracts as contract
from app.models import (
    AuditEvent,
    ManualTask,
    RoutineHoliday,
    RoutineOccurrence,
    TaskReminder,
    User,
)

HOLIDAYS = "/api/v1/routines/holidays/"


@pytest.fixture
def clock(monkeypatch):
    value = [BASE]
    monkeypatch.setattr(identity, "now_utc", lambda: value[0])
    return value


def yearly(months, month_days, **changes):
    return {"frequency": "yearly", "months": months, "month_days": month_days, **changes}


def holiday(client, headers, operation, day, scope="household_shared"):
    return client.post(HOLIDAYS + operation, headers=headers, json={"scope": scope, "date": day})


def listed(client, headers, scope="household_shared"):
    return client.post(HOLIDAYS + "query", headers=headers, json={"scope": scope})


def receipts(client, headers, row):
    return call(client, headers, row, "occurrences").json()["occurrences"]["items"]


# ---- Contract -------------------------------------------------------------------------------------


def test_yearly_selects_every_month_and_day_pair_inside_the_window():
    rule = yearly([12, 11], [20, 10], starts_on="2026-11-09", ends_on="2027-01-31")
    assert days(**rule) == ["2026-11-10", "2026-11-20", "2026-12-10", "2026-12-20"]
    crossing = yearly([1, 12], [15], starts_on="2026-11-09", ends_on="2027-02-28")
    assert days(**crossing) == ["2026-12-15", "2027-01-15"]


def test_yearly_interval_counts_years_from_the_start_year():
    rule = yearly([12, 1], [15], interval=2, starts_on="2026-11-09", ends_on="2027-02-28")
    assert days(**rule) == ["2026-12-15"]  # 2027 is one year from the start: not aligned
    rule["interval"] = 1
    assert days(**rule) == ["2026-12-15", "2027-01-15"]


def test_yearly_leap_day_exists_only_in_leap_years_and_is_never_clamped():
    leap = yearly([2], [29], starts_on="2028-02-01", ends_on="2028-03-01")
    assert days(**leap) == ["2028-02-29"]
    # A window spanning both Februaries of 2027 and 2028 yields only the real date.
    both = yearly([2], [28, 29], starts_on="2027-03-01", ends_on="2028-02-29")
    assert days(**both) == ["2028-02-28", "2028-02-29"]
    with pytest.raises(ValueError):  # No 29 February in 2027; no substitute date.
        days(**yearly([2], [29], starts_on="2027-02-01", ends_on="2027-03-15"))
    assert days(**yearly([2], [28], starts_on="2027-02-01", ends_on="2027-03-15")) == ["2027-02-28"]


def test_exception_dates_still_remove_yearly_dates():
    rule = yearly([12], [10, 20], starts_on="2026-11-09", ends_on="2026-12-31")
    assert days(**rule, exceptions=["2026-12-10"]) == ["2026-12-20"]


@pytest.mark.parametrize(
    "change",
    [
        yearly([], [10]),  # yearly needs months
        yearly([12], []),  # and a day of the month
        yearly([0], [10]),
        yearly([13], [10]),
        yearly([12, 12], [10]),
        yearly([True], [10]),
        yearly("12", [10]),
        yearly(list(range(1, 13)) + [1], [10]),  # more than twelve
        yearly([12], [32]),
        {"frequency": "monthly", "month_days": [10], "months": [12]},  # months only for yearly
        {"frequency": "daily", "months": [12]},
        {"frequency": "weekly", "weekdays": [1], "months": [12]},
        {**yearly([12], [10]), "weekdays": [1]},
        {**yearly([12], [10]), "starts_on": "2026-11-09", "ends_on": "2027-11-10"},  # 367 days
        {**yearly([12], [10]), "interval": 5},
    ],
)
def test_yearly_bounds_are_enforced(change):
    with pytest.raises(ValueError):
        contract.Values(**values(**change))


def test_yearly_values_are_normalized_and_older_plans_read_as_empty():
    rule = contract.Values(**values(**yearly([12, 3], [20, 4], ends_on="2026-12-31")))
    dumped = rule.model_dump(mode="json")
    assert dumped["months"] == [3, 12] and dumped["month_days"] == [4, 20]
    legacy = {key: value for key, value in values(frequency="monthly", month_days=[9]).items()}
    assert contract.Values.model_validate(legacy).months == []


# ---- Rule through the API -------------------------------------------------------------------------


def test_yearly_routine_is_saved_with_its_plan_and_invalid_rules_are_sanitized(auth_client, clock):
    h = signin(auth_client)
    row = create(auth_client, h, **yearly([11, 12], [10], ends_on="2026-12-31"))
    assert row.status_code == 201
    body = row.json()
    assert [p["day"] for p in body["data"]["plan"]] == ["2026-11-10", "2026-12-10"]
    assert body["data"]["values"]["months"] == [11, 12]
    bad = create(auth_client, h, **yearly([], [10]))
    assert bad.status_code == 422 and "Synthetic" not in str(bad.json())
    nothing = create(
        auth_client, h, **yearly([2], [29], starts_on="2027-02-01", ends_on="2027-03-15")
    )
    assert nothing.status_code == 422


# ---- Holiday list ---------------------------------------------------------------------------------


def test_holidays_are_added_listed_removed_and_audited(auth_client, auth_store, clock):
    h = signin(auth_client)
    assert listed(auth_client, h).json()["items"] == []
    added = holiday(auth_client, h, "add", "2026-12-25")
    assert added.status_code == 201
    holiday(auth_client, h, "add", "2026-11-11")
    body = listed(auth_client, h).json()
    assert body["limit"] == 64 and body["scope"] == "household_shared"
    assert [i["date"] for i in body["items"]] == ["2026-11-11", "2026-12-25"]
    removed = holiday(auth_client, h, "remove", "2026-11-11")
    assert removed.status_code == 200
    assert [i["date"] for i in removed.json()["items"]] == ["2026-12-25"]
    with auth_store() as db:
        events = [
            (e.event_type, e.metadata_json)
            for e in db.scalars(
                select(AuditEvent).where(AuditEvent.event_type.like("routines.holiday_%"))
            )
        ]
    assert sorted(
        (e for e in events if e[0] != "routines.holiday_query"), key=lambda e: e[1]["date"] + e[0]
    ) == [
        ("routines.holiday_added", {"date": "2026-11-11", "count": 2}),
        ("routines.holiday_removed", {"date": "2026-11-11", "count": 1}),
        ("routines.holiday_added", {"date": "2026-12-25", "count": 1}),
    ]


def test_holiday_bounds_and_states(auth_client, auth_store, clock):
    h = signin(auth_client)
    for refused, status in [
        ("2026-11-07", 422),  # more than a day in the past
        ("2031-11-20", 422),  # beyond 1830 days
    ]:
        r = holiday(auth_client, h, "add", refused)
        assert r.status_code == status and r.json() == {"detail": "Access denied"}
    assert holiday(auth_client, h, "add", "2026-11-08").status_code == 201  # yesterday is allowed
    assert holiday(auth_client, h, "add", "2026-11-08").status_code == 409
    assert holiday(auth_client, h, "remove", "2026-12-24").status_code == 404
    for bad in ["not-a-date", "2026-13-01", "2026-12-25T00:00:00", 20261225, None]:
        assert holiday(auth_client, h, "add", bad).status_code == 422
    extra = auth_client.post(
        HOLIDAYS + "add",
        headers=h,
        json={"scope": "household_shared", "date": "2026-12-25", "x": 1},
    )
    assert extra.status_code == 422
    with auth_store() as db:
        assert db.scalar(select(RoutineHoliday.holiday_date)) is not None
        denied = {
            e.event_type
            for e in db.scalars(select(AuditEvent).where(AuditEvent.result_status == "denied"))
        }
    assert {
        "routines.invalid_holiday",
        "routines.holiday_exists",
        "routines.holiday_not_found",
    } <= denied


def test_holiday_list_is_capped_at_64_per_scope(auth_client, auth_store, clock):
    h = signin(auth_client)
    start = BASE.date()
    for offset in range(64):
        day = (start + timedelta(days=offset)).isoformat()
        assert holiday(auth_client, h, "add", day).status_code == 201
    over = holiday(auth_client, h, "add", (start + timedelta(days=64)).isoformat())
    assert over.status_code == 429 and over.json() == {"detail": "Too many attempts"}
    assert len(listed(auth_client, h).json()["items"]) == 64
    # A removal frees one place; the cap is per scope, not global.
    assert holiday(auth_client, h, "remove", start.isoformat()).status_code == 200
    assert (
        holiday(auth_client, h, "add", (start + timedelta(days=64)).isoformat()).status_code == 201
    )
    with auth_store() as db:
        assert len(list(db.scalars(select(RoutineHoliday)))) == 64
        assert "routines.holiday_limit" in {
            e.event_type for e in db.scalars(select(AuditEvent)) if e.result_status == "denied"
        }


def test_holiday_lists_are_scoped_and_authorized(auth_client, auth_store, clock):
    alice = signin(auth_client)
    assert holiday(auth_client, alice, "add", "2026-12-25").status_code == 201
    bob = signin(auth_client, "bob")  # Bob has member_b_private but no household_shared.
    for operation in ("query", "add", "remove"):
        body = {
            "scope": "household_shared",
            **({} if operation == "query" else {"date": "2026-12-25"}),
        }
        r = auth_client.post(HOLIDAYS + operation, headers=bob, json=body)
        assert r.status_code == 403 and "2026" not in r.text
    assert holiday(auth_client, bob, "add", "2026-12-24", "member_b_private").status_code == 201
    assert [i["date"] for i in listed(auth_client, bob, "member_b_private").json()["items"]] == [
        "2026-12-24"
    ]
    # One client holds one session cookie, so Alice signs in again.
    alice = signin(auth_client)
    # Alice has no grant for Bob's private list and cannot read, add to or remove from it.
    for operation in ("query", "add", "remove"):
        body = {
            "scope": "member_b_private",
            **({} if operation == "query" else {"date": "2026-12-24"}),
        }
        r = auth_client.post(HOLIDAYS + operation, headers=alice, json=body)
        assert r.status_code == 403 and "2026" not in r.text
    # The shared list never shows private dates, and unknown scopes are refused.
    assert [i["date"] for i in listed(auth_client, alice).json()["items"]] == ["2026-12-25"]
    unknown = auth_client.post(HOLIDAYS + "query", headers=alice, json={"scope": "finance_private"})
    assert unknown.status_code == 422
    # Missing CSRF token, forged origin and an unauthenticated client are refused.
    assert holiday(auth_client, {}, "add", "2026-12-26").status_code == 403
    forged = {**alice, "Origin": "https://other.invalid"}
    assert holiday(auth_client, forged, "add", "2026-12-26").status_code == 403
    auth_client.cookies.clear()
    assert holiday(auth_client, alice, "add", "2026-12-26").status_code in {401, 403}
    with auth_store() as db:
        assert sorted(r.holiday_date.isoformat() for r in db.scalars(select(RoutineHoliday))) == [
            "2026-12-24",
            "2026-12-25",
        ]


def test_every_holiday_change_rolls_back_with_its_audit(
    auth_client, auth_store, clock, monkeypatch
):
    from sqlalchemy.exc import SQLAlchemyError

    h = signin(auth_client)
    real = identity.audit

    def failing(db, event_type, *args, **kwargs):
        if event_type == "routines.holiday_added":
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event_type, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", failing)
    assert holiday(auth_client, h, "add", "2026-12-25").status_code == 503
    with auth_store() as db:
        assert db.scalar(select(RoutineHoliday)) is None


# ---- Worker ---------------------------------------------------------------------------------------


def run_at(auth_store, clock, moment):
    clock[0] = moment
    return routine_worker.run_once(auth_store)


def test_a_holiday_is_skipped_and_recorded_not_shifted(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = create(auth_client, h, ends_on="2026-11-11").json()  # 9, 10 and 11 November
    assert holiday(auth_client, h, "add", "2026-11-09").status_code == 201
    first = run_at(auth_store, clock, BASE + timedelta(hours=1))
    assert (first["generated"], first["advanced"]) == (0, 1)
    with auth_store() as db:
        assert db.scalar(select(ManualTask)) is None and db.scalar(select(TaskReminder)) is None
        events = [
            e.metadata_json
            for e in db.scalars(
                select(AuditEvent).where(AuditEvent.event_type == "routines.processed")
            )
        ]
        assert events == [{"task_id": None, "missed": 0, "holidays": 1}]
    h = signin(auth_client)
    [skip] = receipts(auth_client, h, row)
    assert skip["outcome"] == "holiday" and skip["local_date"] == "2026-11-09"
    assert skip["task_id"] is None and skip["task"] is None and skip["due_at"]
    # The next date still creates its own task on its own day; nothing moved onto it.
    assert run_at(auth_store, clock, BASE + timedelta(days=1, hours=1))["generated"] == 1
    h = signin(auth_client)
    assert [(r["local_date"], r["outcome"]) for r in receipts(auth_client, h, row)] == [
        ("2026-11-09", "holiday"),
        ("2026-11-10", "created"),
    ]
    with auth_store() as db:
        assert [t.due_at.date().isoformat() for t in db.scalars(select(ManualTask))] == [
            "2026-11-10"
        ]
    assert run_at(auth_store, clock, BASE + timedelta(days=1, hours=2))["checked"] == 0


def test_a_holiday_wins_over_missed_and_dst_gap_for_its_own_date(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = create(auth_client, h, ends_on="2026-11-11").json()
    holiday(auth_client, h, "add", "2026-11-10")
    run_at(auth_store, clock, BASE + timedelta(days=2, hours=1))  # downtime until the 11th
    h = signin(auth_client)
    assert [(r["local_date"], r["outcome"]) for r in receipts(auth_client, h, row)] == [
        ("2026-11-09", "missed"),
        ("2026-11-10", "holiday"),
        ("2026-11-11", "created"),
    ]


def test_a_holiday_on_a_skipped_local_time_is_still_a_holiday(auth_client, auth_store, clock):
    clock[0] = datetime(2026, 3, 28, 0, tzinfo=UTC)
    h = signin(auth_client)
    gap = create(
        auth_client,
        h,
        local_time="02:30",
        starts_on="2026-03-28",
        ends_on="2026-03-30",
        remind=False,
    ).json()
    assert [p["due_at"] is None for p in gap["data"]["plan"]] == [False, True, False]
    # The API refuses a date this far in the past, so the row is declared directly.
    with auth_store.begin() as db:
        db.add(
            RoutineHoliday(
                scope_key="household_shared",
                holiday_date=datetime(2026, 3, 29).date(),
                created_by=db.scalar(select(User.id).where(User.slug == "alice")),
                created_at=clock[0],
            )
        )
    run_at(auth_store, clock, datetime(2026, 3, 30, 1, tzinfo=UTC))
    h = signin(auth_client)
    items = receipts(auth_client, h, gap)
    assert [r["outcome"] for r in items] == ["missed", "holiday", "created"]
    assert items[1]["due_at"] is None and items[1]["task_id"] is None


@pytest.mark.parametrize(
    "rule",
    [
        {"starts_on": "2026-11-10", "ends_on": "2026-11-11"},
        {
            "frequency": "weekly",
            "weekdays": [2],
            "starts_on": "2026-11-10",
            "ends_on": "2026-11-17",
        },
        {
            "frequency": "monthly",
            "month_days": [10],
            "starts_on": "2026-11-10",
            "ends_on": "2026-12-10",
        },
        yearly([11], [10], starts_on="2026-11-10", ends_on="2027-01-10"),
    ],
    ids=["daily", "weekly", "monthly", "yearly"],
)
def test_holidays_apply_to_every_frequency(auth_client, auth_store, clock, rule):
    h = signin(auth_client)
    row = create(auth_client, h, **rule).json()
    assert row["data"]["plan"][0]["day"] == "2026-11-10"
    holiday(auth_client, h, "add", "2026-11-10")
    result = run_at(auth_store, clock, BASE + timedelta(days=1, hours=1))
    assert (result["generated"], result["advanced"]) == (0, 1)
    h = signin(auth_client)
    assert [(r["local_date"], r["outcome"]) for r in receipts(auth_client, h, row)] == [
        ("2026-11-10", "holiday")
    ]
    with auth_store() as db:
        assert db.scalar(select(ManualTask)) is None


def test_exception_dates_beat_holidays_and_other_scopes_do_not_apply(
    auth_client, auth_store, clock
):
    h = signin(auth_client)
    row = create(auth_client, h, ends_on="2026-11-10", exceptions=["2026-11-09"]).json()
    holiday(auth_client, h, "add", "2026-11-09")
    holiday(auth_client, h, "add", "2026-11-10")
    other = auth_client  # A private list of a different scope must not apply to a shared routine.
    bob = signin(other, "bob")
    holiday(other, bob, "add", "2026-11-10", "member_b_private")
    # Remove the shared holiday on the 10th so only the private one (wrong scope) is left.
    h = signin(auth_client)
    assert holiday(auth_client, h, "remove", "2026-11-10").status_code == 200
    run_at(auth_store, clock, BASE + timedelta(days=1, hours=1))
    h = signin(auth_client)
    # 9 November is an exception (no receipt at all); the 10th is created, not skipped.
    assert [(r["local_date"], r["outcome"]) for r in receipts(auth_client, h, row)] == [
        ("2026-11-10", "created")
    ]


def test_a_removed_holiday_no_longer_skips(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = create(auth_client, h).json()
    holiday(auth_client, h, "add", "2026-11-09")
    holiday(auth_client, h, "remove", "2026-11-09")
    assert run_at(auth_store, clock, BASE + timedelta(hours=1))["generated"] == 1
    h = signin(auth_client)
    assert receipts(auth_client, h, row)[0]["outcome"] == "created"
    with auth_store() as db:
        assert db.scalar(select(RoutineOccurrence.outcome)) == "created"


# ---- Migration ------------------------------------------------------------------------------------


def test_migration_0046_renders_upgrade_and_downgrade_sql():
    """Offline rendering only; applying it is covered by the PostgreSQL suites."""
    backend = Path(__file__).resolve().parents[1]

    def render(direction, revisions):
        output = StringIO()
        config = Config(str(backend / "alembic.ini"), output_buffer=output)
        config.set_main_option("script_location", str(backend / "alembic"))
        getattr(command, direction)(config, revisions, sql=True)
        return output.getvalue()

    older, newer = "0045_capacity_observations", "0046_routine_holidays"
    up = render("upgrade", f"{older}:{newer}")
    assert "CREATE TABLE public.routine_holidays" in up and "outcome='holiday'" in up
    assert "pg_advisory_xact_lock" in up and ">= 64" in up
    down = render("downgrade", f"{newer}:{older}")
    assert "DROP TABLE public.routine_holidays" in down and "outcome='holiday'" not in down
