"""Spec 140: medicine and vitamin plans, the shared reminders of a day and the next possible time.

Pure: no database, clock or stored state. Everything shown is worked out from what the parents wrote, so a corrected
or voided dose changes it at once. Nothing here proposes a medicine, an amount or an interval, or says that a dose is
allowed: it repeats what a parent entered.
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.care_types import medicine_identity

DAY = "day"
EXTRA = "extra"
VACCINE_LEAD_DAYS = 14
# An entry without a link clears a reminder by itself only this close to exactly one of them.
NEAR = timedelta(minutes=90)
PREVIEW = 6


@dataclass(frozen=True)
class Version:
    """One version of a plan. ``content`` is ``care_types.PlanContent`` in its canonical form."""

    revision: int
    active: bool
    content: dict
    parent_id: object
    written_at: datetime


@dataclass
class Plan:
    plan_id: str
    versions: list[Version]

    @property
    def now(self) -> Version:
        return self.versions[-1]

    @property
    def identity(self) -> str | None:
        return medicine_identity(self.now.content["name"])

    def before(self, instant: datetime) -> Version | None:
        """The version in force at ``instant``: a change made today does not rewrite yesterday."""
        found = [v for v in self.versions if v.written_at <= instant]
        return found[-1] if found else None

    def spans(self) -> list[tuple[Version, datetime, datetime | None]]:
        """Each version with the time it was in force, from when it was written until the next one was."""
        ends = [*(v.written_at for v in self.versions[1:]), None]
        return [
            (v, v.written_at, end)
            for v, end in zip(self.versions, ends, strict=True)
            if end is None or end > v.written_at
        ]

    def checked(self) -> Version | None:
        """The version in which a parent checked the instruction as it is now. A new schedule is no new check."""
        if self.now.content.get("instruction") is None:
            return None
        found = self.now
        for version in reversed(self.versions[:-1]):
            if needs_check(version.content, found.content):
                break
            found = version
        return found


# What an instruction is about. When and how long a plan runs is not part of it.
PRODUCT = ("kind", "name", "amount", "unit", "instruction")


def needs_check(before: dict | None, after: dict) -> bool:
    """Whether a parent has to say that the instruction was checked: it is new, or it or its product changed."""
    if after.get("instruction") is None:
        return False
    return before is None or any(before.get(key) != after.get(key) for key in PRODUCT)


@dataclass(frozen=True)
class Dose:
    """One live medicine entry. ``at`` for an exact time, ``on`` for a date alone, neither when it is unknown."""

    entry_id: str
    at: datetime | None
    on: date | None
    saved_at: datetime
    name: str | None
    kind: str | None = None
    plan: str | None = None
    slot: str | None = None
    linked_at: datetime | None = None  # when a parent gave it this link
    imported: bool = False  # from a note, not told to Butler

    @property
    def identity(self) -> str | None:
        return medicine_identity(self.name)


@dataclass
class Slot:
    """One reminder. ``version`` is the plan as it was when the reminder was due, or as it was for the dose that
    answered it. ``versions`` are all that carried it that day. A reminder that a later change took away is not
    ``current``: it is shown only if it was answered."""

    plan: Plan
    version: Version
    day: date
    label: str  # "HH:MM", or "day" for once a day at any time
    due_at: datetime
    versions: tuple[Version, ...] = ()
    current: bool = True
    doses: list[str] = field(default_factory=list)
    due_version: Version = field(init=False)

    def __post_init__(self) -> None:
        self.due_version = self.version

    def named(self, dose: Dose) -> list[Version]:
        """The versions of that day that name the same medicine as the dose, whenever they were written."""
        if dose.identity is None:
            return []
        return [v for v in self.versions if medicine_identity(v.content["name"]) == dose.identity]

    def fits(self, dose: Dose) -> list[Version]:
        """The versions that name the dose's medicine and were in force at a time that matters.

        That is when the reminder was due, when the dose was given, or when a parent linked the two. A product the
        plan took on later never answers for an earlier dose. A dose before the first version counts for that one.
        Without an exact time, a dose nobody linked fits only if the plan named one medicine all day.
        """
        named = self.named(dose)
        linked = dose.plan is not None
        if dose.at is None and not linked:
            return named if len(named) == len(self.versions) else []
        times = [dose.at, (dose.linked_at or dose.saved_at) if linked else None]
        in_force = [self.plan.before(t) or self.plan.versions[0] for t in times if t is not None]
        if self.label != DAY and (dose.at is None or self.due_version.written_at <= dose.at):
            in_force.append(self.due_version)
        return [v for v in named if v in in_force]

    def answer(self, dose: Dose) -> None:
        self.doses.append(dose.entry_id)
        if self.version not in (fitting := self.fits(dose)):
            self.version = fitting[-1]

    @property
    def key(self) -> str:
        return f"{self.day.isoformat()} {self.label}"


def local(day: date, label: str, zone: ZoneInfo) -> datetime:
    clock = time.min if label == DAY else time.fromisoformat(label)
    return datetime.combine(day, clock, tzinfo=zone)


def runs_on(content: dict, day: date) -> bool:
    ends = content.get("ends_on")
    return date.fromisoformat(content["starts_on"]) <= day and (
        ends is None or day <= date.fromisoformat(ends)
    )


def labels_of(version: Version, day: date) -> list[str]:
    content = version.content
    if not version.active or not runs_on(content, day):
        return []
    return {"times": content.get("times", []), "daily": [DAY]}.get(content["when"], [])


def slots_of(plan: Plan, day: date, zone: ZoneInfo) -> list[Slot]:
    """The reminders of one day, each with the version in force when it was due.

    A time that had passed when a version was written is no reminder of that version. After a change of product or
    amount, a reminder that was already due keeps what the plan said then.
    """
    begins, ends = local(day, DAY, zone), local(day + timedelta(days=1), DAY, zone)
    spans = [s for s in plan.spans() if s[1] < ends and (s[2] is None or s[2] > begins)]
    if not spans:
        return []
    last = labels_of(spans[-1][0], day)
    slots = []
    for label in sorted({label for version, _, _ in spans for label in labels_of(version, day)}):
        due = local(day, label, zone)
        carrying = [version for version, _, _ in spans if label in labels_of(version, day)]
        if label == DAY:
            effective = carrying[-1]
        else:
            in_force = plan.before(due)
            if in_force is None or in_force not in carrying:
                continue
            effective = in_force
        slots.append(Slot(plan, effective, day, label, due, tuple(carrying), label in last))
    return slots


def spelling(name: str | None) -> str | None:
    """The name as written, without capitals and accents. "Vitamine D" and "vitamin D" are one spelling."""
    known = medicine_identity(name)
    if known is None or known.startswith("vitamin "):
        return known
    folded = unicodedata.normalize("NFKD", name.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


def link_doses(slots: list[Slot], doses: Iterable[Dose], zone: ZoneInfo) -> list[tuple[Dose, list]]:
    """Give each dose to its reminder. Returns the doses that could belong to more than one, or to none that is
    near, with the reminders a parent can choose from.

    Another name of the same substance is asked too, never assumed to be the planned product.
    A dose with a link counts only while it still names the same medicine: a corrected name breaks the link.
    So is a dose of a medicine the plan names only at another time of that day.
    """
    by_key = {(s.plan.plan_id, s.key): s for s in slots}
    unclear = []
    for dose in doses:
        if dose.imported:
            continue  # history: it answers no reminder and asks nothing
        same = [s for s in slots if s.named(dose)]
        if dose.plan and dose.slot:
            linked = by_key.get((dose.plan, dose.slot))
            if linked is not None and linked.fits(dose):
                linked.answer(dose)
            continue
        day = dose.on or (dose.at.astimezone(zone).date() if dose.at else None)
        near = [
            s
            for s in same
            if (s.label == DAY and s.day == day)
            or (s.label != DAY and dose.at is not None and abs(s.due_at - dose.at) <= NEAR)
        ]
        same_name = all(
            spelling(dose.name) in {spelling(v.content["name"]) for v in s.fits(dose)} for s in near
        )
        if len(near) == 1 and same_name and len({s.plan.plan_id for s in same}) == 1:
            near[0].answer(dose)
        elif day is not None and (choices := [s for s in same if s.day == day]):
            unclear.append((dose, choices))
    return unclear


def next_time(plan: Plan, doses: Iterable[Dose], now: datetime, zone: ZoneInfo) -> dict | None:
    """When the time a parent entered between two doses is over, or None when nobody entered one.

    Doses under another name of the same substance count too: they can only move the time later, never earlier.
    The instruction itself is never used for another plan. If a recent entry leaves room for doubt, no time is given.
    """
    instruction = plan.now.content.get("instruction") or {}
    interval, most = instruction.get("min_interval_min"), instruction.get("max_per_day")
    if interval is None:
        return None  # a schedule, or a daily maximum alone, does not say how long to wait
    window = max(timedelta(minutes=interval), timedelta(days=1) if most else timedelta())
    since = now - window
    first_day = since.astimezone(zone).date()
    unclear, given = [], []
    for dose in doses:
        nameless = dose.identity is None
        if not nameless and dose.identity != plan.identity:
            continue
        if nameless and dose.kind == "vitamin" and plan.now.content["kind"] == "medicine":
            continue
        if dose.at is not None:
            recent = dose.at > since
        elif dose.on is not None:
            recent = dose.on >= first_day
        else:
            recent = dose.saved_at > since
        if recent and (nameless or dose.at is None):
            unclear.append(dose.entry_id)
        elif dose.at is not None and not nameless:
            given.append(dose)
    if unclear:
        return {"state": "unclear", "entry_ids": sorted(unclear)}
    if not given:
        return {"state": "no_dose"}
    given.sort(key=lambda d: (d.at, d.entry_id))
    at = given[-1].at + timedelta(minutes=interval)
    if most and len(given) >= most:
        at = max(at, given[-most].at + timedelta(days=1))
    return {
        "state": "waiting" if at > now else "over",
        "at": at,
        "last_at": given[-1].at,
        "last_entry_id": given[-1].entry_id,
        "last_name": given[-1].name,
    }


def course(content: dict, today: date, active: bool = True) -> dict:
    """First and last reminder, how many there are, and the days left, as arithmetic on what was entered."""
    starts = date.fromisoformat(content["starts_on"])
    ends = date.fromisoformat(content["ends_on"]) if content.get("ends_on") else None
    labels = content.get("times", []) if content["when"] == "times" else [DAY]
    if content["when"] == "needed":
        labels = []
    if not active:
        state = "stopped"
    elif today < starts:
        state = "ahead"
    elif ends is not None and today > ends:
        state = "finished"
    else:
        state = "running"
    result = {"state": state}
    if ends is not None:
        result["days_left"] = (ends - today).days if state in {"running", "ahead"} else None
        if labels:
            days = (ends - starts).days + 1
            result["total"] = days * len(labels)
            if result["total"] <= PREVIEW:
                shown = [
                    f"{starts + timedelta(days=d)} {label}" for d in range(days) for label in labels
                ]
            else:
                shown = [f"{starts} {labels[0]}", f"{ends} {labels[-1]}"]
            result["reminders"] = shown
    return result


def vaccine_due(day: date, today: date) -> bool:
    return today >= day - timedelta(days=VACCINE_LEAD_DAYS)


def still_a_plan(history: Iterable[tuple[bool, date | None, date]]) -> bool:
    """Whether an imported planned vaccine is a plan, from its revisions as (planned, day, day it was saved).

    A plan that lay behind when it was imported is history. Only a revision that changes the date, to the day it is
    saved or later, makes it a plan again. A move from one past date to another does not, nor does an edited note.
    A "given" revision never makes a plan. Its day is the one a later change is compared with, so taking "given" back
    is no new date.
    """
    plan, before = False, None
    for planned, day, saved_on in history:
        if planned and day != before and day is not None and day >= saved_on:
            plan = True
        before = day
    return plan


def newer_weight(
    content: dict, checked_on: date, weights: Iterable[tuple[date, str]]
) -> dict | None:
    """The latest weight in the journal, when it is newer than the check and not the one the instruction names."""
    named = (content.get("instruction") or {}).get("weight_kg")
    if named is None:
        return None
    later = [(day, grams) for day, grams in weights if day > checked_on]
    if not later:
        return None
    day, grams = max(later)
    return None if Decimal(grams) == Decimal(named) * 1000 else {"weight_g": grams, "on": day}
