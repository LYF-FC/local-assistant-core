"""Spec 141: nights, wakings and typical values as pure functions (synthetic values)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import care_nights as n

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 9, tzinfo=UTC)  # 10:00 in Paris
TODAY = date(2026, 12, 22)


def paris(text):
    return datetime.fromisoformat(text).replace(tzinfo=PARIS).astimezone(UTC)


def start(when, entry_id="a", **extra):
    return n.Sleep(entry_id, paris(when), "started", "night", **extra)


def wake(when, entry_id="b", **extra):
    return n.Sleep(entry_id, paris(when), "ended", "night", **extra)


def whole(when, minutes, entry_id="w", **extra):
    return n.Sleep(entry_id, paris(when), "slept", "night", minutes, **extra)


def waking(when, minutes, entry_id="k", **extra):
    return n.Sleep(entry_id, paris(when) if when else None, None, "waking", minutes, **extra)


def built(*entries, now=NOW):
    nights, problems, onset = n.build(entries, now)
    n.add_wakings(nights, entries, PARIS)
    return nights, [(p.reason, sorted(p.entry_ids)) for p in problems], onset


def night(*entries):
    (found,), problems, _ = built(*entries)
    assert problems == []
    return found


def clock(at):
    return at.astimezone(PARIS).strftime("%H:%M")


LAST = (start("2026-12-21T20:30"), wake("2026-12-22T07:00"))


def test_the_example_of_the_specification():
    found = night(*LAST)
    assert (found.minutes, clock(found.middle)) == (630, "01:45")
    assert night(whole("2026-12-21T20:30", 630)).minutes == 630


@pytest.mark.parametrize("onset", ["2026-12-21T23:50", "2026-12-22T00:10"])
def test_an_onset_on_either_side_of_midnight_belongs_to_the_same_morning(onset):
    found = night(start(onset), wake("2026-12-22T07:00"))
    assert found.end.astimezone(PARIS).date() == TODAY


@pytest.mark.parametrize(
    "evening, morning, minutes, middle",
    [
        ("2026-03-28T20:30", "2026-03-29T07:00", 570, "01:15"),  # an hour less
        ("2026-10-24T20:30", "2026-10-25T07:00", 690, "02:15"),  # an hour more
    ],
)
def test_the_length_is_right_when_the_clock_changes(evening, morning, minutes, middle):
    found = night(start(evening), wake(morning))
    assert (found.minutes, clock(found.middle)) == (minutes, middle)


def test_unmarked_sleep_and_naps_never_make_a_night():
    plain = [
        n.Sleep("a", paris("2026-12-21T20:30"), "started"),
        n.Sleep("b", paris("2026-12-22T07:00"), "ended"),
        n.Sleep("c", paris("2026-12-21T20:30"), "slept", "nap", 630),
        n.Sleep("d", paris("2026-12-21T20:30"), None, None, 630),
    ]
    assert built(*plain) == ([], [], None)


def test_an_onset_without_a_wake_is_a_night_under_way_and_later_one_to_check():
    onset = start("2026-12-21T20:30")
    assert built(onset, now=paris("2026-12-21T23:00"))[2] == onset
    assert built(onset, now=paris("2026-12-22T14:00")) == ([], [("no_wake", ["a"])], None)


@pytest.mark.parametrize(
    "entries, reason",
    [
        ([wake("2026-12-22T07:00")], "no_start"),
        ([start("2026-12-21T20:00", "x"), *LAST], "two_starts"),
        ([*LAST, wake("2026-12-22T07:40", "x")], "two_wakes"),
        ([start("2026-12-22T05:00"), wake("2026-12-22T07:00")], "unusual_length"),
        ([whole("2026-12-21T14:00", 17 * 60)], "unusual_length"),
        ([n.Sleep("w", paris("2026-12-21T20:30"), "slept", "night")], "no_length"),
    ],
)
def test_what_does_not_make_one_night_is_shown_and_never_completed(entries, reason):
    nights, problems, _ = built(*entries)
    assert nights == [] and [p[0] for p in problems] == [reason]


def test_two_evenings_with_a_missing_wake_do_not_join():
    first = start("2026-12-20T20:30", "old")
    nights, problems, _ = built(first, *LAST)
    assert len(nights) == 1 and problems == [("no_wake", ["old"])]


def test_a_whole_night_and_its_own_ends_count_once():
    found = night(whole("2026-12-21T20:30", 630), *LAST)
    assert found.minutes == 630 and sorted(found.entry_ids) == ["a", "b", "w"]


def test_a_whole_night_that_contradicts_an_end_or_another_night_is_not_counted():
    other = whole("2026-12-21T20:00", 690)
    nights, problems, _ = built(other, *LAST)
    assert nights == [] and [p[0] for p in problems] == ["overlap", "overlap"]
    nights, problems, _ = built(other, start("2026-12-21T20:30"))
    assert nights == [] and ("overlap", ["a", "w"]) in problems


def test_the_same_fact_told_twice_within_five_minutes_counts_once():
    found = night(start("2026-12-21T20:34", "x"), *LAST, wake("2026-12-22T07:05", "y"))
    assert found.minutes == 630 and sorted(found.entry_ids) == ["a", "b", "x", "y"]
    found = night(whole("2026-12-21T20:30", 630), whole("2026-12-21T20:33", 630, "v"), *LAST)
    assert found.minutes == 630 and sorted(found.entry_ids) == ["a", "b", "v", "w"]


@pytest.mark.parametrize(
    "extra, reason",
    [
        ([start("2026-12-21T20:36", "x")], "two_starts"),
        ([wake("2026-12-22T07:06", "x")], "two_wakes"),
        # Each is close to the next, but the last is not the first any more.
        ([start("2026-12-21T20:34", "x"), start("2026-12-21T20:38", "y")], "two_starts"),
        ([whole("2026-12-21T20:30", 610, "x")], "overlap"),  # same start, another end
    ],
)
def test_entries_that_really_differ_stay_a_question(extra, reason):
    nights, problems, _ = built(*LAST, *extra)
    assert nights == [] and reason in {p[0] for p in problems}
    named = {i for _, ids in problems for i in ids}
    assert named == {"a", "b", *(e.entry_id for e in extra)}


def test_two_whole_nights_that_end_apart_are_a_question():
    nights, problems, _ = built(whole("2026-12-21T20:30", 630), whole("2026-12-21T20:30", 640, "v"))
    assert nights == [] and [p[0] for p in problems] == ["overlap", "overlap"]


def test_a_typed_entry_speaks_for_an_imported_one_that_says_the_same():
    found = night(start("2026-12-21T20:28", "old", imported=True), *LAST)
    assert found.imported is False and clock(found.start) == "20:30"
    alone = night(start("2026-12-21T20:30", imported=True), wake("2026-12-22T07:00"))
    assert alone.imported is True


@pytest.mark.parametrize(
    "old",
    [
        [whole("2026-12-21T22:00", 600, "old", imported=True)],
        [start("2026-12-21T20:00", "old", imported=True)],
        [wake("2026-12-22T08:00", "old", imported=True)],
    ],
)
def test_an_imported_conflict_is_shown_but_does_not_spoil_a_typed_night(old):
    entries = [*LAST, *old]
    nights, problems, _ = built(*entries)
    assert nights == [] and "old" in {i for _, ids in problems for i in ids}
    typed = n.typed_nights(entries, NOW)
    assert [t.minutes for t in typed] == [630]
    assert n.trends(typed, TODAY, PARIS)["periods"][0]["nights"] == 1


def test_an_imported_end_never_completes_a_typed_start():
    entries = [start("2026-12-21T20:30"), wake("2026-12-22T07:00", imported=True)]
    assert len(built(*entries)[0]) == 1 and n.typed_nights(entries, NOW) == []


# --- wakings ----------------------------------------------------------------------------------


def test_wakings_inside_the_night_are_added_up():
    found = night(*LAST, waking("2026-12-22T02:00", 40), waking("2026-12-22T04:00", 10, "m"))
    assert found.awake == 50 and found.wakings == ["k", "m"]


@pytest.mark.parametrize(
    "extra",
    [
        [waking("2026-12-22T02:00", None)],  # no length
        [waking("2026-12-22T06:50", 30)],  # past the final wake
        [waking("2026-12-21T20:20", 30)],  # begins before the onset
        [waking("2026-12-22T02:00", 40), waking("2026-12-22T02:30", 20, "m")],  # overlap
        [waking(None, 40, on=TODAY)],  # a date without a time
        [n.Sleep("u", paris("2026-12-22T02:00"), "ended")],  # "woke up", not named
    ],
)
def test_an_unclear_waking_leaves_the_length_and_no_sleep_time(extra):
    found = night(*LAST, *extra)
    assert found.minutes == 630 and found.awake is None


def test_a_waking_told_by_both_parents_counts_once():
    found = night(*LAST, waking("2026-12-22T02:00", 40), waking("2026-12-22T02:03", 40, "m"))
    assert (found.awake, found.wakings, found.repeats) == (40, ["k"], ["m"])
    longer = night(*LAST, waking("2026-12-22T02:00", 40), waking("2026-12-22T02:00", 50, "m"))
    assert longer.awake is None and longer.wakings == ["k", "m"]


def test_a_waking_of_another_night_and_a_nap_change_nothing():
    found = night(
        *LAST, waking("2026-12-20T02:00", 40), waking(None, 40, "m", on=date(2026, 12, 19))
    )
    assert found.awake == 0 and found.wakings == []


# --- typical values ---------------------------------------------------------------------------


def nights_of(count, onset="20:30", minutes=630, imported=False):
    result = []
    for back in range(count):
        evening = TODAY - timedelta(days=back + 1)
        at = paris(f"{evening}T{onset}")
        result.append(n.Night(at, at + timedelta(minutes=minutes), [str(back)], imported))
    return result


@pytest.mark.parametrize(
    "count, week, month", [(3, False, False), (4, True, False), (8, True, True)]
)
def test_a_typical_night_needs_enough_nights(count, week, month):
    seven, four_weeks = n.trends(nights_of(count), TODAY, PARIS)["periods"]
    assert (seven["typical"] is not None, four_weeks["typical"] is not None) == (week, month)
    assert (seven["nights"], four_weeks["nights"]) == (min(count, 7), count)


def test_typical_values_and_the_usual_onset_from_fourteen_nights():
    result = n.trends(nights_of(14), TODAY, PARIS)
    typical = result["periods"][1]["typical"]
    assert typical["span"]["middle"] == 630
    assert [typical[k]["middle"] for k in ("onset", "wake", "midpoint")] == [
        "20:30",
        "07:00",
        "01:45",
    ]
    assert result["usual_onset"] == {"from": "20:30", "to": "20:30", "nights": 14}
    assert n.trends(nights_of(13), TODAY, PARIS)["usual_onset"] is None


def test_times_around_midnight_are_averaged_as_neighbours():
    late = [
        n.Night(at, at + timedelta(hours=8), [str(i)])
        for i, at in enumerate(
            paris(t)
            for t in (
                "2026-12-18T23:40",
                "2026-12-19T23:50",
                "2026-12-21T00:10",
                "2026-12-22T00:20",
            )
        )
    ]
    typical = n.trends(late, TODAY, PARIS)["periods"][0]["typical"]
    assert typical["onset"]["middle"] == "00:00" and typical["wake"]["middle"] == "08:00"


def test_imported_nights_and_older_ones_never_count():
    assert n.trends(nights_of(20, imported=True), TODAY, PARIS)["periods"][1]["nights"] == 0
    assert n.trends(nights_of(40), TODAY, PARIS)["periods"][1]["nights"] == 28


def test_the_window_reaches_the_evening_before_the_first_wake_date():
    first, last = n.window(TODAY, PARIS)
    assert first <= paris("2026-11-24T20:30") and last == paris("2026-12-23T00:00")
