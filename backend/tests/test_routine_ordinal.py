"""Spec 098: "nth weekday of the month" routines. Synthetic members and dates only."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_approvals import signin
from test_routine_yearly import holiday, receipts, run_at
from test_routines import BASE, call, create, days, values

from app import identity
from app import routine_contracts as contract
from app.models import ManualTask, TaskReminder

EVERY_MONTH = list(range(1, 13))
TUESDAY, FRIDAY = 2, 5


@pytest.fixture
def clock(monkeypatch):
    value = [BASE]
    monkeypatch.setattr(identity, "now_utc", lambda: value[0])
    return value


def ordinal(nth, weekday, months=EVERY_MONTH, **changes):
    return {"frequency": "ordinal", "nth": nth, "weekday": weekday, "months": months, **changes}


# ---- Contract -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nth,expected",
    [
        (1, ["2027-01-05", "2027-02-02", "2027-03-02", "2027-04-06"]),
        (2, ["2027-01-12", "2027-02-09", "2027-03-09", "2027-04-13"]),
        (3, ["2027-01-19", "2027-02-16", "2027-03-16", "2027-04-20"]),
        (4, ["2027-01-26", "2027-02-23", "2027-03-23", "2027-04-27"]),
        (5, ["2027-01-26", "2027-02-23", "2027-03-30", "2027-04-27"]),  # last, not fifth
    ],
)
def test_ordinal_selects_the_nth_weekday_of_each_month(nth, expected):
    rule = ordinal(nth, TUESDAY, starts_on="2027-01-01", ends_on="2027-04-30")
    assert days(**rule) == expected


@pytest.mark.parametrize("weekday", range(1, 8))
def test_every_weekday_has_one_second_and_one_last_date_a_month(weekday):
    for nth, low, high in [(2, 8, 14), (5, 22, 31)]:
        found = days(**ordinal(nth, weekday, starts_on="2027-01-01", ends_on="2027-12-31"))
        parsed = [datetime.fromisoformat(day) for day in found]
        assert [d.month for d in parsed] == EVERY_MONTH
        assert all(d.isoweekday() == weekday and low <= d.day <= high for d in parsed)


def test_last_weekday_of_february_follows_the_leap_year():
    leap = ordinal(5, TUESDAY, [2], starts_on="2028-02-01", ends_on="2028-03-01")
    assert days(**leap) == ["2028-02-29"]
    common = ordinal(5, 7, [2], starts_on="2027-02-01", ends_on="2027-03-01")
    assert days(**common) == ["2027-02-28"]


def test_ordinal_months_filter_and_interval_count_months_from_the_start_month():
    window = {"starts_on": "2026-11-09", "ends_on": "2027-04-30"}
    assert days(**ordinal(1, TUESDAY, [12, 3], **window)) == ["2026-12-01", "2027-03-02"]
    # Every second month from November: November, January, March.
    assert days(**ordinal(2, TUESDAY, interval=2, **window)) == [
        "2026-11-10",
        "2027-01-12",
        "2027-03-09",
    ]
    # The month filter applies on top of the interval alignment.
    assert days(**ordinal(2, TUESDAY, [12, 1], interval=2, **window)) == ["2027-01-12"]
    with pytest.raises(ValueError):  # December is never an aligned month.
        days(**ordinal(2, TUESDAY, [12], interval=2, **window))


def test_ordinal_respects_the_rule_dates_and_exceptions():
    # The first Tuesday of November 2026 is before the start date; it is not moved.
    rule = ordinal(1, TUESDAY, starts_on="2026-11-09", ends_on="2027-01-04")
    assert days(**rule) == ["2026-12-01"]
    wider = {**rule, "ends_on": "2027-01-05"}
    assert days(**wider) == ["2026-12-01", "2027-01-05"]
    assert days(**wider, exceptions=["2026-12-01"]) == ["2027-01-05"]


def test_ordinal_fills_a_366_day_window_across_a_year_boundary():
    found = days(**ordinal(5, FRIDAY, starts_on="2027-03-01", ends_on="2028-02-29"))
    assert len(found) == 12 and found[0] == "2027-03-26" and found[-1] == "2028-02-25"


def test_ordinal_keeps_local_time_and_clock_change_rules():
    # Paris: the last Sunday of March 2026 has no 02:30; October's occurs twice.
    rule = contract.Values(
        **values(
            **ordinal(
                5, 7, [3, 10], local_time="02:30", starts_on="2026-03-01", ends_on="2026-10-31"
            )
        )
    )
    plan = contract.resolve(rule, datetime(2026, 3, 1, tzinfo=UTC))["plan"]
    assert plan == [
        {"day": "2026-03-29", "due_at": None},
        {"day": "2026-10-25", "due_at": "2026-10-25T00:30:00+00:00"},
    ]


@pytest.mark.parametrize(
    "change",
    [
        ordinal(None, TUESDAY),
        ordinal(2, None),
        ordinal(0, TUESDAY),
        ordinal(6, TUESDAY),
        ordinal(-1, TUESDAY),
        ordinal(True, TUESDAY),
        ordinal("2", TUESDAY),
        ordinal(2.0, TUESDAY),
        ordinal(2, 0),
        ordinal(2, 8),
        ordinal(2, True),
        ordinal(2, [2]),
        ordinal(2, TUESDAY, []),
        ordinal(2, TUESDAY, [13]),
        ordinal(2, TUESDAY, weekdays=[2]),
        ordinal(2, TUESDAY, month_days=[10]),
        ordinal(2, TUESDAY, starts_on="2026-11-09", ends_on="2027-11-10"),  # 367 days
        ordinal(2, TUESDAY, interval=5),
        {"nth": 2},  # nth and weekday belong to ordinal rules only
        {"weekday": 2},
        {"frequency": "weekly", "weekdays": [1], "nth": 1},
        {"frequency": "monthly", "month_days": [10], "weekday": 2},
        {"frequency": "yearly", "months": [1], "month_days": [10], "nth": 1, "weekday": 2},
    ],
)
def test_ordinal_bounds_are_enforced(change):
    with pytest.raises(ValueError):
        contract.Values(**values(**change))


def test_only_ordinal_plans_store_nth_and_weekday():
    plan = contract.resolve(contract.Values(**values()), BASE)
    assert "nth" not in plan["values"] and "weekday" not in plan["values"]
    # The browser may send explicit nulls for other frequencies.
    nulls = contract.Values(**values(nth=None, weekday=None))
    assert contract.resolve(nulls, BASE) == plan
    rule = contract.Values(**values(**ordinal(2, TUESDAY, [12, 11], ends_on="2026-12-31")))
    stored = contract.resolve(rule, BASE)["values"]
    assert (stored["nth"], stored["weekday"], stored["months"]) == (2, TUESDAY, [11, 12])
    assert contract.Values.model_validate(stored) == rule


# ---- API and worker -------------------------------------------------------------------------------


def test_ordinal_routine_is_saved_corrected_resumed_and_refused_cleanly(auth_client, clock):
    h = signin(auth_client)
    row = create(auth_client, h, **ordinal(2, TUESDAY, ends_on="2026-12-31"))
    assert row.status_code == 201
    body = row.json()
    assert [p["day"] for p in body["data"]["plan"]] == ["2026-11-10", "2026-12-08"]
    assert (body["data"]["values"]["nth"], body["data"]["values"]["weekday"]) == (2, TUESDAY)

    changed = call(auth_client, h, body, "correct", **ordinal(5, FRIDAY, ends_on="2026-12-31"))
    assert changed.status_code == 200
    body = changed.json()
    planned = ["2026-11-27", "2026-12-25"]
    assert [p["day"] for p in body["data"]["plan"]] == planned
    paused = call(auth_client, h, body, "action", action="pause").json()
    resumed = call(auth_client, h, paused, "action", action="resume")
    assert resumed.status_code == 200
    assert [p["day"] for p in resumed.json()["data"]["plan"]] == planned

    bad = create(auth_client, h, **ordinal(6, TUESDAY))
    assert bad.status_code == 422 and "Synthetic" not in str(bad.json())
    nothing = create(auth_client, h, **ordinal(1, TUESDAY, ends_on="2026-11-30"))
    assert nothing.status_code == 422


def test_ordinal_worker_creates_one_task_and_skips_a_holiday(auth_client, auth_store, clock):
    h = signin(auth_client)
    row = create(auth_client, h, **ordinal(2, TUESDAY, ends_on="2027-01-31")).json()
    assert [p["day"] for p in row["data"]["plan"]] == ["2026-11-10", "2026-12-08", "2027-01-12"]
    assert holiday(auth_client, h, "add", "2026-12-08").status_code == 201

    assert run_at(auth_store, clock, BASE + timedelta(days=1, hours=1))["generated"] == 1
    skipped = run_at(auth_store, clock, datetime(2026, 12, 8, 10, tzinfo=UTC))
    assert (skipped["generated"], skipped["advanced"]) == (0, 1)
    with auth_store() as db:
        assert len(list(db.scalars(select(ManualTask)))) == 1
        assert len(list(db.scalars(select(TaskReminder)))) == 1
    assert run_at(auth_store, clock, datetime(2027, 1, 12, 10, tzinfo=UTC))["generated"] == 1

    h = signin(auth_client)
    items = receipts(auth_client, h, row)
    assert [(r["local_date"], r["outcome"]) for r in items] == [
        ("2026-11-10", "created"),
        ("2026-12-08", "holiday"),
        ("2027-01-12", "created"),
    ]
    assert items[1]["task_id"] is None and items[1]["task"] is None
