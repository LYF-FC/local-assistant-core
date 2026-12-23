"""Spec 121 note import: turn the paragraphs of a note into dated, typed, identified lines. Pure code.

No database, clock, network or model. A paragraph that is only a date is a heading for the lines below
it. A line may start with a clock time. The event type and typed values come from the same local
proposer as typed capture; the proposer's own occurrence is ignored (it is relative to "now"), except
that a clock time it finds inside the line is taken as the line's time. Nothing is invented: a doubtful
date, an unrecognised line or an identical repeat becomes a ``review`` kind that only an explicit parent
choice can import.

A line key identifies a line independently of its position, so reordering or appending lines keeps the
keys of the others. See ``specs/121-childcare-journal-foundation/spec.md`` (clarification 3).
"""

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app import care_proposals
from app import care_types as t

MAX_LINES = 600
MAX_TEXT = 500

DAYS = {
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
    "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
}  # fmt: skip
MONTH_NAMES = (
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"),
    ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre"),
    ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"),
)  # fmt: skip
MONTHS = {name: number for names in MONTH_NAMES for number, name in enumerate(names, 1)}
ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$")
NUMERIC = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$")
DAY_FIRST = re.compile(
    r"^(\d{1,2})(?:st|nd|rd|th|er)?\s+(?:de\s+)?([a-z]+)\.?,?\s+(?:de\s+)?(\d{4})$"
)
MONTH_FIRST = re.compile(r"^([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
DATE_LIKE = re.compile(r"^[\d\s/.\-]{6,}$")
CLOCK = re.compile(r"^(\d{1,2})\s*[:h]\s*(\d{2})(?!\d)[\s:\-\u2013\u2014.)]*")


class NoteError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


Day = date  # the Heading field named ``date`` would shadow the type inside its own class body


@dataclass(frozen=True)
class Heading:
    kind: str  # clear | ambiguous | unreadable
    token: str
    date: Day | None = None
    readings: tuple[Day, Day] | None = None  # (day-first, month-first)


@dataclass
class Line:
    paragraph: int
    text: str
    heading: Heading | None
    time: str | None
    fragment: int
    type: str | None
    values: dict
    key: str = ""
    ordinal: int = 1
    review: str | None = None
    readings: dict[str, date] = field(default_factory=dict)
    observation_text: str = ""


def _real(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def read_heading(text: str) -> Heading | None:
    """Return a heading when the paragraph is only a date; ``None`` when it is an ordinary line."""
    folded = care_proposals.fold(text).strip(" ,.:;-")
    words = folded.split()
    if words and words[0].rstrip(",.") in DAYS:
        folded = " ".join(words[1:]).strip(" ,.:;-")
    if not folded:
        return None
    token_text = re.sub(r"\s+", " ", folded)
    match = ISO.fullmatch(token_text)
    if match:
        found = _real(int(match[1]), int(match[2]), int(match[3]))
        if found:
            return Heading("clear", found.isoformat(), found)
        return Heading("unreadable", "unreadable:" + token_text)
    match = NUMERIC.fullmatch(token_text)
    if match:
        first, second, year = int(match[1]), int(match[2]), int(match[3])
        day_first, month_first = _real(year, second, first), _real(year, first, second)
        if day_first and month_first and day_first != month_first:
            return Heading("ambiguous", "ambiguous:" + token_text, None, (day_first, month_first))
        found = day_first or month_first
        if found:
            return Heading("clear", found.isoformat(), found)
        return Heading("unreadable", "unreadable:" + token_text)
    for pattern, order in ((DAY_FIRST, "dmy"), (MONTH_FIRST, "mdy")):
        match = pattern.fullmatch(token_text)
        if not match:
            continue
        name = match[2] if order == "dmy" else match[1]
        day = match[1] if order == "dmy" else match[2]
        if name in MONTHS:
            found = _real(int(match[3]), MONTHS[name], int(day))
            if found:
                return Heading("clear", found.isoformat(), found)
            return Heading("unreadable", "unreadable:" + token_text)
    if DATE_LIKE.fullmatch(token_text):
        return Heading("unreadable", "unreadable:" + token_text)
    return None


def _clock(text: str):
    match = CLOCK.match(text)
    if not match:
        return None, text
    hour, minute = int(match[1]), int(match[2])
    if hour > 23 or minute > 59:
        return None, text
    return f"{hour:02d}:{minute:02d}", text[match.end() :].strip()


def _identity(journal_id: uuid.UUID, line: Line, folded_rest: str) -> str:
    token = line.heading.token if line.heading else "none"
    parts = ["v1", str(journal_id), token, line.time or "", folded_rest, str(line.fragment)]
    base = "\x1f".join(parts)
    return hashlib.sha256((base + "\x1f" + str(line.ordinal)).encode()).hexdigest()


def parse(
    paragraphs: list[str], journal_id: uuid.UUID, zone: ZoneInfo, now: datetime
) -> list[Line]:
    lines: list[Line] = []
    heading: Heading | None = None
    seen: dict[str, int] = {}
    for number, text in enumerate(paragraphs, start=1):
        found = read_heading(text)
        if found is not None:
            heading = found
            continue
        clock, rest = _clock(text)
        too_long = len(text) > MAX_TEXT
        proposals = [] if too_long or not rest else care_proposals.propose(rest, now, zone)
        if not proposals:
            proposals = [{"type": None, "values": {}, "source_text": rest[:MAX_TEXT]}]
        for index, proposal in enumerate(proposals, start=1):
            at = proposal.get("occurrence", {}).get("at")
            own = clock
            if own is None and at:
                local = datetime.fromisoformat(at).astimezone(zone)
                own = f"{local.hour:02d}:{local.minute:02d}"
            line = Line(
                paragraph=number,
                text=text[:MAX_TEXT],
                heading=heading,
                time=own,
                fragment=index,
                type=proposal["type"],
                values=proposal["values"] if proposal["type"] else {},
                observation_text=(proposal.get("source_text") or rest)[:MAX_TEXT],
            )
            folded = re.sub(r"\s+", " ", care_proposals.fold(proposal.get("source_text") or rest))
            group = "\x1f".join(
                [heading.token if heading else "none", own or "", folded, str(index)]
            )
            seen[group] = seen.get(group, 0) + 1
            line.ordinal = seen[group]
            line.key = _identity(journal_id, line, folded)
            line.review = _review_kind(line, too_long)
            if heading is not None and heading.readings:
                line.readings = {"dmy": heading.readings[0], "mdy": heading.readings[1]}
            lines.append(line)
            if len(lines) > MAX_LINES:
                raise NoteError("too_many_lines")
    if not lines:
        raise NoteError("no_text")
    return lines


def _review_kind(line: Line, too_long: bool) -> str | None:
    if too_long:
        return "too_long"
    if line.heading is None:
        return "no_date"
    if line.heading.kind == "unreadable":
        return "unreadable_date"
    if line.heading.kind == "ambiguous":
        return "ambiguous_date"
    if line.type is None:
        return "unrecognized"
    if line.ordinal > 1:
        return "repeated_line"
    return None


def effective_date(line: Line, reading: str | None) -> date | None:
    """The date a choice resolves to: the clear date, or the chosen reading of an ambiguous one."""
    if line.heading is None:
        return None
    if line.heading.kind == "clear":
        return line.heading.date
    if line.heading.kind == "ambiguous" and reading in line.readings:
        return line.readings[reading]
    return None


def occurrence_for(line: Line, day: date, zone: ZoneInfo) -> dict:
    if line.time is None:
        return {"precision": "date_only", "on": day.isoformat()}
    hour, minute = int(line.time[:2]), int(line.time[3:])
    at = datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(UTC)
    return {"precision": "exact", "at": at.isoformat().replace("+00:00", "Z")}


def in_future(line: Line, day: date, zone: ZoneInfo, now: datetime) -> bool:
    kind = line.type or "observation"
    occurrence = t.OccurrenceInput.model_validate(occurrence_for(line, day, zone))
    resolved = t.resolve_occurrence(occurrence, now)
    if occurrence.precision == "date_only":
        return kind != "appointment" and day > now.astimezone(zone).date()
    return t.future_problem(kind, resolved, now)


def too_old(day: date) -> bool:
    return day < t.EARLIEST.date()
