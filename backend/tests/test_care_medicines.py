"""Spec 140: medicine plans, reminders and the next possible time as pure functions (synthetic values)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app import care_medicines as m
from app.care_types import PlanContent, canonical_values

PARIS = ZoneInfo("Europe/Paris")
TODAY = date(2026, 12, 22)
YESTERDAY = TODAY - timedelta(days=1)
WRITTEN = datetime(2026, 12, 1, 8, tzinfo=UTC)
NOW = datetime(2026, 12, 22, 15, tzinfo=UTC)  # 16:00 in Paris


def content(name="Synthetic syrup", when="times", times=("08:00", "20:00"), **extra):
    raw = {"kind": "medicine", "name": name, "when": when, "starts_on": "2026-12-01", **extra}
    if when == "times":
        raw["times"] = list(times)
    return PlanContent.model_validate(raw).canonical()


def plan(body=None, plan_id="p", versions=None):
    versions = versions or [(body or content(), True, WRITTEN)]
    return m.Plan(
        plan_id, [m.Version(i, on, c, "a", at) for i, (c, on, at) in enumerate(versions, start=1)]
    )


def paris(day, clock):
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=PARIS).astimezone(UTC)


def dose(entry_id="d", at=None, name="Synthetic syrup", on=None, saved=NOW, **extra):
    return m.Dose(entry_id, at, on, saved, name, **extra)


def linked(plans, *doses, days=(YESTERDAY, TODAY)):
    slots = [s for day in days for p in plans for s in m.slots_of(p, day, TODAY, PARIS)]
    unclear = m.link_doses(slots, doses, PARIS)
    return {s.key: s.doses for s in slots if s.doses}, [(d.entry_id, len(c)) for d, c in unclear]


# --- what a parent can write ------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        {"ends_on": "2026-11-30"},  # before the start
        {"amount": "0", "unit": "ml"},
        {"amount": "5"},
        {"unit": "ml"},
        {"times": ["08:00", "08:00"]},
        {"times": ["8:00"]},
        {"times": []},
        {"name": "  "},
        {"name": "paracetamol and ibuprofen"},
        {"instruction": {"source": "leaflet"}},
        {"instruction": {"min_interval_min": 360}},  # without where it comes from
        {"instruction": {"source": "leaflet", "min_interval_min": 5}},
        {"stock": 3},
    ],
)
def test_a_plan_that_makes_no_sense_is_refused(bad):
    raw = {"kind": "medicine", "name": "A", "when": "times", "times": ["08:00"]}
    with pytest.raises(ValidationError):
        PlanContent.model_validate({**raw, "starts_on": "2026-12-01", **bad})


def test_the_unit_is_kept_as_written_and_nothing_is_added():
    written = content(amount="2.50", unit="dose-poids 8 kg", times=("20:00", "08:00"))
    assert (written["amount"], written["unit"]) == ("2.5", "dose-poids 8 kg")
    assert written["times"] == ["08:00", "20:00"]
    assert set(content()) == {"kind", "name", "when", "times", "starts_on"}


def test_a_dose_links_to_a_plan_and_a_reminder_or_to_neither():
    link = {"plan": "11111111-1111-4111-8111-111111111111", "slot": "2026-12-22 08:00"}
    assert canonical_values("medicine", {"name": "A", **link})["slot"] == "2026-12-22 08:00"
    for bad in ({"plan": link["plan"]}, {"slot": "extra"}, {**link, "slot": "2026-12-22 25:00"}):
        with pytest.raises(ValueError):
            canonical_values("medicine", {"name": "A", **bad})


# --- reminders of a day -----------------------------------------------------------------------


def test_reminders_run_from_the_first_to_the_last_day_and_never_beyond():
    p = plan(content(ends_on="2026-12-22"))
    assert [s.label for s in m.slots_of(p, TODAY, TODAY, PARIS)] == ["08:00", "20:00"]
    assert m.slots_of(p, TODAY + timedelta(days=1), TODAY + timedelta(days=1), PARIS) == []
    ahead = plan(content(starts_on="2026-12-23"))
    assert m.slots_of(ahead, TODAY, TODAY, PARIS) == []
    assert m.slots_of(plan(content(when="needed")), TODAY, TODAY, PARIS) == []


def test_times_that_had_passed_when_the_plan_was_written_are_not_due():
    written = paris(TODAY, "12:00")
    p = plan(versions=[(content(starts_on="2026-12-22"), True, written)])
    assert [s.label for s in m.slots_of(p, TODAY, TODAY, PARIS)] == ["20:00"]
    daily = plan(versions=[(content(when="daily"), True, written)])
    assert [s.label for s in m.slots_of(daily, TODAY, TODAY, PARIS)] == ["day"]


def test_a_change_made_today_does_not_rewrite_yesterday_and_a_stopped_plan_reminds_of_nothing():
    changed = paris(TODAY, "09:00")
    p = plan(versions=[(content(), True, WRITTEN), (content(times=("12:00",)), True, changed)])
    assert [s.label for s in m.slots_of(p, YESTERDAY, TODAY, PARIS)] == ["08:00", "20:00"]
    assert [s.label for s in m.slots_of(p, TODAY, TODAY, PARIS)] == ["12:00"]
    stopped = plan(versions=[(content(), True, WRITTEN), (content(), False, changed)])
    assert m.slots_of(stopped, TODAY, TODAY, PARIS) == []
    assert len(m.slots_of(stopped, YESTERDAY, TODAY, PARIS)) == 2


@pytest.mark.parametrize("day, utc_hour", [("2026-03-28", 7), ("2026-03-29", 6)])
def test_the_hour_is_the_familys_on_both_sides_of_the_clock_change(day, utc_hour):
    p = plan(versions=[(content(starts_on="2026-01-01"), True, datetime(2026, 1, 1, tzinfo=UTC))])
    slot = m.slots_of(p, date.fromisoformat(day), date.fromisoformat(day), PARIS)[0]
    assert slot.due_at.astimezone(UTC).hour == utc_hour


# --- which dose answers which reminder --------------------------------------------------------


def test_a_dose_near_one_reminder_answers_it_and_a_link_always_does():
    near = dose("near", paris(TODAY, "08:40"))
    assert linked([plan()], near) == ({"2026-12-22 08:00": ["near"]}, [])
    far = dose("far", paris(TODAY, "13:00"), plan="p", slot="2026-12-22 08:00")
    assert linked([plan()], far) == ({"2026-12-22 08:00": ["far"]}, [])


def test_a_dose_far_from_every_reminder_or_close_to_two_is_asked():
    assert linked([plan()], dose("far", paris(TODAY, "13:00"))) == ({}, [("far", 2)])
    close = plan(content(times=("08:00", "09:00")))
    assert linked([close], dose("mid", paris(TODAY, "08:30"))) == ({}, [("mid", 2)])
    assert linked([plan()], dose("day", on=TODAY)) == ({}, [("day", 2)])


def test_two_plans_for_the_same_medicine_are_asked():
    plans = [plan(plan_id="p"), plan(content(times=("14:00",)), plan_id="q")]
    assert linked(plans, dose("d", paris(TODAY, "08:00"))) == ({}, [("d", 3)])


def test_another_name_of_the_same_substance_is_asked_and_a_parent_may_link_it():
    p = plan(content("Doliprane"))
    other = dose("d", paris(TODAY, "08:00"), "Efferalgan")
    assert linked([p], other) == ({}, [("d", 2)])
    said = dose("d", other.at, "Efferalgan", plan="p", slot="2026-12-22 08:00")
    assert linked([p], said) == ({"2026-12-22 08:00": ["d"]}, [])
    assert linked([p], dose("d", other.at, "DOLIPRANE")) == ({"2026-12-22 08:00": ["d"]}, [])


def test_an_extra_dose_answers_nothing_and_is_not_asked_again():
    extra = dose("x", paris(TODAY, "13:00"), plan="p", slot="extra")
    assert linked([plan()], extra) == ({}, [])


def test_a_link_ends_when_the_name_is_corrected_to_another_medicine():
    wrong = dose("d", paris(TODAY, "08:00"), "Other", plan="p", slot="2026-12-22 08:00")
    assert linked([plan()], wrong) == ({}, [])


def test_a_daily_vitamin_is_answered_by_any_dose_of_the_day_also_without_a_time():
    p = plan(content("Vitamine D", when="daily", kind="vitamin"))
    for given in (
        dose("d", paris(TODAY, "23:50"), "vitamin D"),
        dose("d", None, "Vitamin D", TODAY),
    ):
        assert linked([p], given) == ({"2026-12-22 day": ["d"]}, [])
    after_midnight = dose("d", paris(TODAY, "00:10"), "vitamin D")
    assert linked([p], after_midnight)[0] == {"2026-12-22 day": ["d"]}


def test_a_dose_just_after_midnight_answers_the_late_reminder_of_the_evening():
    p = plan(content(times=("23:30",)))
    assert linked([p], dose("d", paris(TODAY, "00:10"))) == ({"2026-12-21 23:30": ["d"]}, [])


def test_another_medicine_and_a_dose_without_a_name_answer_nothing():
    others = [dose("o", paris(TODAY, "08:00"), "Other"), dose("n", paris(TODAY, "08:00"), None)]
    assert linked([plan()], *others) == ({}, [])


# --- the next possible time -------------------------------------------------------------------

SIX_HOURS = {"source": "leaflet", "min_interval_min": 360}


def timed(name="Doliprane", **instruction):
    return plan(content(name, when="needed", instruction={**SIX_HOURS, **instruction}))


def at(hours):
    return NOW - timedelta(hours=hours)


def test_a_schedule_or_a_daily_maximum_alone_gives_no_time():
    given = [dose("d", at(2))]
    assert m.next_time(plan(), given, NOW, PARIS) is None
    most = {"source": "leaflet", "max_per_day": 4}
    assert m.next_time(plan(content(instruction=most)), given, NOW, PARIS) is None


def test_the_time_is_the_last_dose_plus_what_the_parent_entered():
    result = m.next_time(
        timed(), [dose("a", at(9), "Doliprane"), dose("b", at(2), "Doliprane")], NOW, PARIS
    )
    assert (result["state"], result["at"], result["last_entry_id"]) == ("waiting", at(-4), "b")
    assert m.next_time(timed(), [dose("a", at(6), "Doliprane")], NOW, PARIS)["state"] == "over"
    assert m.next_time(timed(), [], NOW, PARIS) == {"state": "no_dose"}


def test_the_same_substance_under_another_name_only_moves_the_time_later():
    result = m.next_time(
        timed(), [dose("a", at(5), "Doliprane"), dose("b", at(1), "Efferalgan")], NOW, PARIS
    )
    assert result["at"] == at(-5) and result["last_name"] == "Efferalgan"
    # The instruction of one product is never used for a plan of another.
    assert (
        m.next_time(
            plan(content("Efferalgan", when="needed")), [dose("a", at(1), "Doliprane")], NOW, PARIS
        )
        is None
    )
    assert m.next_time(timed(), [dose("i", at(1), "Advil")], NOW, PARIS) == {"state": "no_dose"}


@pytest.mark.parametrize(
    "doubtful",
    [
        dose("u", at(3), None),  # no name
        dose("u", at(3), "paracetamol and ibuprofen"),
        dose("u", None, "Doliprane", TODAY),  # no time
        dose("u", None, "Efferalgan"),  # time unknown, saved just now
    ],
)
def test_a_recent_entry_that_leaves_doubt_stops_the_calculation(doubtful):
    given = [dose("a", at(5), "Doliprane"), doubtful]
    assert m.next_time(timed(), given, NOW, PARIS) == {"state": "unclear", "entry_ids": ["u"]}


def test_an_old_or_unrelated_doubt_does_not():
    old = [
        dose("u", at(8), None),
        dose("v", None, None, TODAY - timedelta(days=2)),
        dose("w", at(1), None, kind="vitamin"),
    ]
    assert m.next_time(timed(), [dose("a", at(5), "Doliprane"), *old], NOW, PARIS)["at"] == at(-1)


def test_the_most_in_a_day_counts_the_last_24_hours():
    given = [dose(str(h), at(h), "Doliprane") for h in (23, 17, 11, 7)]
    assert m.next_time(timed(), given, NOW, PARIS)["state"] == "over"
    result = m.next_time(timed(max_per_day=4), given, NOW, PARIS)
    assert (result["state"], result["at"]) == ("waiting", at(-1))


def test_a_check_belongs_to_the_parent_who_entered_the_instruction_not_to_a_new_schedule():
    first = content("Doliprane", instruction=SIX_HOURS)
    moved = content("Doliprane", times=("09:00",), instruction=SIX_HOURS)
    longer = content("Doliprane", instruction={**SIX_HOURS, "min_interval_min": 480})
    other = content("Efferalgan", instruction=SIX_HOURS)
    day = timedelta(days=1)
    p = plan(versions=[(first, True, WRITTEN), (moved, True, WRITTEN + day)])
    assert p.checked().revision == 1
    p = plan(versions=[(first, True, WRITTEN), (longer, True, WRITTEN + day)])
    assert p.checked().revision == 2
    p = plan(versions=[(first, True, WRITTEN), (other, True, WRITTEN + day)])
    assert p.checked().revision == 2
    assert plan().checked() is None


# --- the course -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "today, state, left",
    [("2026-01-04", "running", 3), ("2026-01-07", "running", 0), ("2026-01-08", "finished", None)],
)
def test_days_left(today, state, left):
    body = content(times=("09:00",), starts_on="2026-01-01", ends_on="2026-01-07")
    result = m.course(body, date.fromisoformat(today))
    assert (result["state"], result["days_left"], result["total"]) == (state, left, 7)
    assert result["reminders"] == ["2026-01-01 09:00", "2026-01-07 09:00"]


def test_a_short_course_shows_every_reminder_and_an_open_one_has_no_end():
    short = m.course(content(starts_on="2026-01-02", ends_on="2026-01-04"), date(2026, 1, 2))
    assert len(short["reminders"]) == short["total"] == 6
    assert m.course(content(), TODAY) == {"state": "running"}
    assert m.course(content(), TODAY, active=False) == {"state": "stopped"}


def test_a_vaccine_is_listed_from_two_weeks_before():
    day = date(2027, 1, 10)
    assert not m.vaccine_due(day, date(2026, 12, 26))
    assert m.vaccine_due(day, date(2026, 12, 27)) and m.vaccine_due(day, date(2027, 2, 1))


def test_a_newer_weight_is_pointed_out_and_nothing_is_recalculated():
    body = content(instruction={**SIX_HOURS, "weight_kg": "8"})
    checked = date(2026, 12, 1)
    assert m.newer_weight(body, checked, [(date(2026, 11, 1), "7500")]) is None
    assert m.newer_weight(body, checked, [(date(2026, 12, 5), "8000")]) is None
    later = [(date(2026, 12, 5), "8200"), (date(2026, 12, 9), "8300")]
    assert m.newer_weight(body, checked, later) == {"weight_g": "8300", "on": date(2026, 12, 9)}
    assert m.newer_weight(content(instruction=SIX_HOURS), checked, later) is None
