"""Spec 121 note import: dates, times, line identity and review kinds. Pure code."""

import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from app import care_note as n

ZONE = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
JOURNAL = uuid.UUID("00000000-0000-4000-8000-000000000001")


def parse(paragraphs, journal=JOURNAL):
    return n.parse(paragraphs, journal, ZONE, NOW)


def test_a_dataclass_field_named_date_does_not_shadow_the_date_type_in_its_annotation():
    # CPython 3.12 binds the default (None) to the name `date` before it evaluates the annotation `date | None`,
    # so the module failed to import there; 3.14 defers annotations and hides it. Check the source instead of
    # relying on the interpreter that runs the suite: no annotation inside a class may use a name that the same
    # class has already bound as a field.
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(n))
    for cls in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)):
        bound = set()
        for statement in cls.body:
            if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                used = {x.id for x in ast.walk(statement.annotation) if isinstance(x, ast.Name)}
                assert not used & bound, (cls.name, used & bound)
                if statement.value is not None:
                    bound.add(statement.target.id)
        # the field itself must not be named like a type its own annotation uses
        for statement in cls.body:
            if isinstance(statement, ast.AnnAssign) and statement.value is not None:
                used = {x.id for x in ast.walk(statement.annotation) if isinstance(x, ast.Name)}
                assert statement.target.id not in used, (cls.name, statement.target.id)
    assert n.Heading("clear", "2026-03-14", date(2026, 3, 14)).date == date(2026, 3, 14)


@pytest.mark.parametrize(
    "text",
    [
        "2026-03-14",
        "Saturday 2026-03-14",
        "14/03/2026",
        "03/14/2026",
        "14 March 2026",
        "March 14, 2026",
        "14 mars 2026",
        "sabado 14 de marzo de 2026",
        "14.03.2026",
        "05/05/2026",
    ],
)
def test_clear_dates_in_several_layouts(text):
    heading = n.read_heading(text)
    assert heading is not None and heading.kind == "clear"
    assert heading.date in {date(2026, 3, 14), date(2026, 5, 5)}


def test_both_readings_valid_is_ambiguous_and_neither_is_chosen():
    heading = n.read_heading("05/06/2026")
    assert heading.kind == "ambiguous" and heading.date is None
    assert heading.readings == (date(2026, 6, 5), date(2026, 5, 6))
    line = parse(["05/06/2026", "bottle"])[0]
    assert n.effective_date(line, None) is None
    assert n.effective_date(line, "dmy") == date(2026, 6, 5)
    assert n.effective_date(line, "mdy") == date(2026, 5, 6)


@pytest.mark.parametrize("text", ["31/02/2026", "5/6/26", "2026-13-01", "32 March 2026", "12/2026"])
def test_a_date_that_cannot_be_read_is_unreadable_not_guessed(text):
    heading = n.read_heading(text)
    assert heading is not None and heading.kind == "unreadable"


@pytest.mark.parametrize("text", ["08:30 bottle 120 ml", "Wet diaper", "Note about 2026", "Day 14"])
def test_ordinary_lines_are_not_headings(text):
    assert n.read_heading(text) is None


def test_lines_get_the_heading_date_a_time_and_typed_values():
    lines = parse(
        ["2026-03-14", "08:30 bottle 120 ml", "wet diaper", "12:15 ate carrot and chicken"]
    )
    assert [(x.time, x.type) for x in lines] == [
        ("08:30", "feeding"),
        (None, "diaper"),
        ("12:15", "feeding"),
    ]
    assert lines[0].values == {"kind": "bottle", "amount_ml": "120"}
    assert lines[2].values == {"kind": "solid", "foods": ["carrot", "chicken"]}
    assert all(x.review is None for x in lines)
    day = date(2026, 3, 14)
    assert n.occurrence_for(lines[0], day, ZONE) == {
        "precision": "exact",
        "at": "2026-03-14T07:30:00Z",  # 08:30 in Paris (UTC+1 before the end of March)
    }
    assert n.occurrence_for(lines[1], day, ZONE) == {"precision": "date_only", "on": "2026-03-14"}


def test_a_clock_time_inside_the_line_is_the_lines_time():
    line = parse(["2026-03-14", "bottle at 14:30"])[0]
    assert line.time == "14:30"


def test_review_kinds():
    lines = parse(
        [
            "before any heading",
            "2026-03-14",
            "went to the market",
            "bottle",
            "bottle",
            "x" * 501,
            "5/6/26",
            "bottle",
            "2026-06-05",
            "05/06/2026",
            "bottle",
        ]
    )
    kinds = [(x.paragraph, x.review) for x in lines]
    assert kinds == [
        (1, "no_date"),
        (3, "unrecognized"),
        (4, None),
        (5, "repeated_line"),
        (6, "too_long"),
        (8, "unreadable_date"),
        (11, "ambiguous_date"),
    ]


def test_keys_ignore_position_but_not_content_time_date_or_journal():
    base = parse(["2026-03-14", "08:30 bottle 120 ml", "09:10 wet diaper"])
    reordered = parse(["2026-03-14", "09:10 wet diaper", "08:30 bottle 120 ml"])
    appended = parse(["2026-03-14", "08:30 bottle 120 ml", "09:10 wet diaper", "10:00 nap"])
    assert {x.key for x in base} == {x.key for x in reordered}
    assert {x.key for x in base} <= {x.key for x in appended}
    other_layout = parse(["14 March 2026", "08:30 bottle 120 ml", "09:10 wet diaper"])
    assert {x.key for x in other_layout} == {x.key for x in base}
    edited = parse(["2026-03-14", "08:30 bottle 150 ml", "09:10 wet diaper"])
    assert edited[0].key not in {x.key for x in base} and edited[1].key == base[1].key
    moved = parse(["2026-03-14", "08:45 bottle 120 ml"])
    assert moved[0].key != base[0].key
    next_day = parse(["2026-03-15", "08:30 bottle 120 ml"])
    assert next_day[0].key != base[0].key
    elsewhere = parse(["2026-03-14", "08:30 bottle 120 ml"], uuid.uuid4())
    assert elsewhere[0].key != base[0].key


def test_identical_lines_get_distinct_keys_and_only_the_repeat_needs_a_choice():
    first, second = parse(["2026-03-14", "08:30 bottle 120 ml", "08:30 bottle 120 ml"])
    assert first.key != second.key and (first.ordinal, second.ordinal) == (1, 2)
    assert first.review is None and second.review == "repeated_line"


def test_the_future_is_detected_with_the_chosen_date_and_appointments_are_exempt():
    soon = parse(["2027-01-10", "08:30 bottle", "dentist appointment 09:00"])
    assert n.in_future(soon[0], date(2027, 1, 10), ZONE, NOW) is True
    assert soon[1].type == "appointment"
    assert n.in_future(soon[1], date(2027, 1, 10), ZONE, NOW) is False
    assert n.in_future(soon[0], date(2026, 3, 14), ZONE, NOW) is False
    assert n.too_old(date(1999, 12, 31)) is True


def test_a_note_with_nothing_but_dates_or_too_many_lines_is_refused():
    with pytest.raises(n.NoteError) as raised:
        parse(["2026-03-14", "2026-03-15"])
    assert raised.value.code == "no_text"
    with pytest.raises(n.NoteError) as raised:
        parse(
            ["2026-03-14", *[f"{h:02d}:{m:02d} wet diaper" for h in range(24) for m in range(60)]]
        )
    assert raised.value.code == "too_many_lines"
