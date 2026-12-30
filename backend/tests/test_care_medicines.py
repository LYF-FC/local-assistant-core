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
    slots = [s for day in days for p in plans for s in m.slots_of(p, day, PARIS)]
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
    assert [s.label for s in m.slots_of(p, TODAY, PARIS)] == ["08:00", "20:00"]
    assert m.slots_of(p, TODAY + timedelta(days=1), PARIS) == []
    ahead = plan(content(starts_on="2026-12-23"))
    assert m.slots_of(ahead, TODAY, PARIS) == []
    assert m.slots_of(plan(content(when="needed")), TODAY, PARIS) == []


def test_times_that_had_passed_when_the_plan_was_written_are_not_due():
    written = paris(TODAY, "12:00")
    p = plan(versions=[(content(starts_on="2026-12-22"), True, written)])
    assert [s.label for s in m.slots_of(p, TODAY, PARIS)] == ["20:00"]
    daily = plan(versions=[(content(when="daily"), True, written)])
    assert [s.label for s in m.slots_of(daily, TODAY, PARIS)] == ["day"]


def test_a_change_made_today_does_not_rewrite_yesterday_and_a_stopped_plan_reminds_of_nothing():
    changed = paris(TODAY, "09:00")
    p = plan(versions=[(content(), True, WRITTEN), (content(times=("12:00",)), True, changed)])
    assert [s.label for s in m.slots_of(p, YESTERDAY, PARIS)] == ["08:00", "20:00"]
    # The reminder of 08:00 had been due before the change. It is kept only to show a dose that answered it.
    assert [(s.label, s.current) for s in m.slots_of(p, TODAY, PARIS)] == [
        ("08:00", False),
        ("12:00", True),
    ]
    stopped = plan(versions=[(content(), True, WRITTEN), (content(), False, changed)])
    assert [(s.label, s.current) for s in m.slots_of(stopped, TODAY, PARIS)] == [("08:00", False)]
    assert len(m.slots_of(stopped, YESTERDAY, PARIS)) == 2


def edited(new, clock="12:00", old=None):
    """A plan changed today at ``clock``."""
    old = old or content(amount="5", unit="ml")
    return plan(versions=[(old, True, WRITTEN), (new, True, paris(TODAY, clock))])


@pytest.mark.parametrize(
    "change", [{"amount": "7", "unit": "ml"}, {"name": "Synthetic drops", "amount": "5"}]
)
def test_after_a_change_of_product_or_amount_a_due_reminder_keeps_what_the_plan_said_then(change):
    p = edited(content(**{"unit": "ml", **change}))
    morning, evening = m.slots_of(p, TODAY, PARIS)
    assert (morning.version.revision, evening.version.revision) == (1, 2)
    assert morning.current and evening.current
    assert all(s.version.revision == 1 for s in m.slots_of(p, YESTERDAY, PARIS))


def test_a_dose_given_before_the_product_changed_still_answers_its_reminder():
    p = edited(content("Synthetic drops"))
    link = {"plan": "p", "slot": "2026-12-22 08:00"}
    assert linked([p], dose("d", paris(TODAY, "08:05")))[0] == {"2026-12-22 08:00": ["d"]}
    assert linked([p], dose("d", paris(TODAY, "11:00"), **link))[0] == {"2026-12-22 08:00": ["d"]}
    # The new product answers the same reminder when a parent says so, and then names it.
    slots = m.slots_of(p, TODAY, PARIS)
    m.link_doses(slots, [dose("n", paris(TODAY, "12:30"), "Synthetic drops", **link)], PARIS)
    assert slots[0].doses == ["n"] and slots[0].version.revision == 2
    # The old product is no answer to a reminder that never named it.
    late = dose("o", paris(TODAY, "20:00"), plan="p", slot="2026-12-22 20:00")
    assert linked([p], late)[0] == {}


NEW = "Synthetic drops"


def test_a_product_the_plan_took_on_later_never_answers_for_an_earlier_dose():
    """Changed at 12:00. A dose of the new product at 08:05 was no answer then and is none now."""
    link = {"plan": "p", "slot": "2026-12-22 08:00"}
    p, early = edited(content(NEW)), paris(TODAY, "08:05")
    before = dose("d", early, NEW, **link, linked_at=early)
    assert linked([plan()], before) == linked([p], before) == ({}, [])
    # Nobody linked it: a parent is asked, and an answer given after the change counts.
    assert linked([p], dose("d", early, NEW)) == ({}, [("d", 2)])
    answered = dose("d", early, NEW, **link, linked_at=paris(TODAY, "13:00"))
    assert linked([p], answered)[0] == {"2026-12-22 08:00": ["d"]}
    after = dose("d", paris(TODAY, "12:30"), NEW, **link, linked_at=paris(TODAY, "12:31"))
    assert linked([p], after)[0] == {"2026-12-22 08:00": ["d"]}


def test_the_earlier_product_answers_only_what_was_due_or_given_before_the_change():
    p = edited(content(NEW))
    late = dose("d", paris(TODAY, "12:30"), linked_at=paris(TODAY, "12:31"))
    morning = m.Dose(**{**vars(late), "plan": "p", "slot": "2026-12-22 08:00"})
    evening = m.Dose(**{**vars(late), "plan": "p", "slot": "2026-12-22 20:00"})
    assert linked([p], morning)[0] == {"2026-12-22 08:00": ["d"]}  # it named this one
    assert linked([p], evening) == ({}, [])
    # Given ten minutes early, and the plan changed before the reminder was due.
    soon = edited(content(NEW), "19:55")
    early = dose("e", paris(TODAY, "19:50"))
    slots = m.slots_of(soon, TODAY, PARIS)
    m.link_doses(slots, [early], PARIS)
    assert [(s.label, s.version.revision, s.doses) for s in slots] == [
        ("08:00", 1, []),
        ("20:00", 1, ["e"]),
    ]


def test_a_daily_reminder_asks_about_a_dose_of_the_other_product():
    old, new = (content(name, when="daily", kind="vitamin") for name in ("Vitamin D", "Vitamin K"))
    p = edited(new, old=old)
    asked = ({}, [("d", 1)])
    assert linked([p], dose("d", paris(TODAY, "08:00"), "Vitamin K")) == asked
    assert linked([p], dose("d", paris(TODAY, "13:00"), "Vitamin D")) == asked
    assert (
        linked([p], dose("d", None, "Vitamin K", TODAY)) == asked
    )  # no time: which product was it?
    assert linked([p], dose("d", paris(TODAY, "13:00"), "Vitamin K"))[1] == []


def test_a_dose_given_before_the_plan_was_written_counts_for_its_day():
    written = paris(TODAY, "12:00")
    p = plan(versions=[(content("Vitamin D", when="daily", kind="vitamin"), True, written)])
    assert linked([p], dose("d", paris(TODAY, "08:00"), "Vitamin D"))[0] == {
        "2026-12-22 day": ["d"]
    }


def test_a_daily_reminder_keeps_the_dose_of_the_earlier_product():
    vitamin = content("Vitamin D", when="daily", kind="vitamin")
    p = edited(content("Vitamin K", when="daily", kind="vitamin"), old=vitamin)
    slots = m.slots_of(p, TODAY, PARIS)
    assert [s.version.revision for s in slots] == [2]
    m.link_doses(slots, [dose("d", paris(TODAY, "08:00"), "Vitamine D")], PARIS)
    assert slots[0].doses == ["d"] and slots[0].version.revision == 1


def test_a_moved_reminder_shows_the_dose_that_was_given_at_the_old_time():
    p = edited(content(times=("09:00",)), "08:30")
    given = dose("d", paris(TODAY, "08:05"), plan="p", slot="2026-12-22 08:00")
    assert linked([p], given) == ({"2026-12-22 08:00": ["d"]}, [])


def test_a_time_added_after_it_had_passed_is_no_reminder():
    p = edited(content(times=("08:00", "10:00", "20:00")))
    assert [s.label for s in m.slots_of(p, TODAY, PARIS)] == ["08:00", "20:00"]


@pytest.mark.parametrize("day, utc_hour", [("2026-03-28", 7), ("2026-03-29", 6)])
def test_the_hour_is_the_familys_on_both_sides_of_the_clock_change(day, utc_hour):
    p = plan(versions=[(content(starts_on="2026-01-01"), True, datetime(2026, 1, 1, tzinfo=UTC))])
    slot = m.slots_of(p, date.fromisoformat(day), PARIS)[0]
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


@pytest.mark.parametrize(
    "change, needed",
    [
        ({"times": ["09:00"]}, False),
        ({"ends_on": "2026-12-30"}, False),
        ({"when": "needed"}, False),
        ({"name": "Efferalgan"}, True),
        ({"amount": "3"}, True),
        ({"unit": "mg"}, True),
        ({"kind": "vitamin"}, True),
        ({"instruction": {**SIX_HOURS, "max_per_day": 3}}, True),
        ({"instruction": None}, False),
    ],
)
def test_a_new_or_changed_instruction_or_product_has_to_be_checked(change, needed):
    before = content("Doliprane", amount="2.5", unit="ml", instruction=SIX_HOURS)
    raw = {k: v for k, v in {**before, **change}.items() if v is not None}
    if raw["when"] != "times":
        raw.pop("times")
    after = PlanContent.model_validate(raw).canonical()
    assert m.needs_check(before, after) is needed
    assert m.needs_check(None, before) and not m.needs_check(None, content())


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


D = date.fromisoformat


@pytest.mark.parametrize(
    "history, plan",
    [
        ([("2026-12-21", "2026-12-22")], False),  # behind when it was imported
        ([("2026-12-22", "2026-12-22")], True),  # the same day
        ([("2026-12-21", "2026-12-22"), ("2026-12-21", "2026-12-23")], False),  # a note edited
        # Moved to a day after the import, but already past when it was moved.
        ([("2026-12-21", "2026-12-22"), ("2026-12-24", "2026-12-28")], False),
        ([("2026-12-21", "2026-12-22"), ("2027-01-05", "2026-12-28")], True),
        # Once a plan, a later note does not change it, whenever it is written.
        (
            [
                ("2026-12-21", "2026-12-22"),
                ("2027-01-05", "2026-12-28"),
                ("2027-01-05", "2027-01-09"),
            ],
            True,
        ),
        ([("2026-12-30", "2026-12-22"), ("2026-12-30", "2027-01-09")], True),
        ([(None, "2026-12-22")], False),
        ([(None, "2026-12-22"), ("2027-01-05", "2026-12-28")], True),
    ],
)
def test_an_imported_plan_is_history_until_a_new_date_makes_it_a_plan(history, plan):
    days = [(True, planned and D(planned), D(saved)) for planned, saved in history]
    assert m.still_a_plan(days) is plan


def test_taking_given_back_is_no_new_date_but_a_new_date_is():
    past = (True, D("2026-12-21"), D("2026-12-22"))
    given = (False, D("2026-12-28"), D("2026-12-28"))
    assert not m.still_a_plan([past, given])
    assert not m.still_a_plan([past, given, (True, D("2026-12-28"), D("2026-12-28"))])
    assert m.still_a_plan([past, given, (True, D("2027-01-05"), D("2026-12-28"))])
    # A real plan that was marked given by mistake is a plan again, like a typed one.
    ahead = (True, D("2026-12-30"), D("2026-12-22"))
    assert m.still_a_plan([ahead, given, (True, D("2026-12-28"), D("2026-12-29"))])


def test_a_vaccine_is_listed_from_exactly_fourteen_days_before():
    assert not m.vaccine_due(D("2027-01-06"), D("2026-12-22"))  # 15 days
    assert m.vaccine_due(D("2027-01-05"), D("2026-12-22"))  # 14 days
    assert m.vaccine_due(D("2026-12-01"), D("2026-12-22"))  # not given yet
