"""Spec 141: night sleep from confirmed journal entries. Pure: no database, clock or stored state.

A night is built only from entries a parent marked as "night". It has an onset and a final wake; nothing missing is
guessed. Lengths and midpoints use instants, so a clock change is right. There is no score, target or advice.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from statistics import median, quantiles
from zoneinfo import ZoneInfo

SHORTEST = timedelta(hours=3)
LONGEST = timedelta(hours=16)
# A whole night and one of its ends written separately are the same fact when they agree this closely.
SAME = timedelta(minutes=5)
# Nights needed before a typical value is shown, for each period in days.
ENOUGH = {7: 4, 28: 8}
USUAL_ONSET_NIGHTS = 14


@dataclass(frozen=True)
class Sleep:
    """One live sleep entry. ``at`` is None when it has no exact time; ``on`` is then its date, if known."""

    entry_id: str
    at: datetime | None
    phase: str | None = None
    part: str | None = None
    minutes: int | None = None
    on: date | None = None
    imported: bool = False

    @property
    def end(self) -> datetime | None:
        return self.at + timedelta(minutes=self.minutes) if self.at and self.minutes else None


@dataclass
class Night:
    start: datetime
    end: datetime
    entry_ids: list[str]
    imported: bool = False
    wakings: list[str] = field(default_factory=list)
    repeats: list[str] = field(default_factory=list)  # the same wakings, told again
    awake: int | None = 0  # minutes, or None when a waking is unclear

    @property
    def minutes(self) -> int:
        return round((self.end - self.start).total_seconds() / 60)

    @property
    def middle(self) -> datetime:
        return self.start + (self.end - self.start) / 2


@dataclass(frozen=True)
class Problem:
    """Entries that name a night but do not make one. ``at`` places it in time."""

    reason: str
    at: datetime
    entry_ids: tuple[str, ...]


def fits(start: datetime, end: datetime) -> bool:
    return SHORTEST <= end - start <= LONGEST


def told_once(entries: list[Sleep]) -> tuple[list[Sleep], dict[str, tuple[str, ...]]]:
    """Both parents may tell the same thing. Entries of one kind that agree within five minutes, at the start and at the
    end, are one fact. Returns one entry for each fact, a typed one before an imported one, and the others by its id.

    Each entry is compared with the first of its group, so times that drift apart never join.
    """
    groups: list[list[Sleep]] = []
    for e in sorted(entries, key=lambda e: (e.at, e.entry_id)):
        for group in groups:
            first = group[0]
            alike = (first.phase in {"started", "ended"} and first.phase == e.phase) or (
                first.end is not None
                and e.end is not None
                and first.phase not in {"started", "ended"}
                and e.phase not in {"started", "ended"}
                and abs(first.end - e.end) <= SAME
            )
            if first.part == e.part and alike and e.at - first.at <= SAME:
                group.append(e)
                break
        else:
            groups.append([e])
    kept, repeats = [], {}
    for group in groups:
        chosen = next((e for e in group if not e.imported), group[0])
        kept.append(chosen)
        repeats[chosen.entry_id] = tuple(e.entry_id for e in group if e is not chosen)
    return sorted(kept, key=lambda e: (e.at, e.entry_id)), repeats


def build(entries: Iterable[Sleep], now: datetime):
    """Return ``(nights, problems, onset)``: ``onset`` is the start of a night that has not ended yet."""
    entries = list(entries)
    marked, repeats = told_once([e for e in entries if e.part == "night" and e.at is not None])
    wholes = [e for e in marked if e.phase in {"slept", None} and e.minutes]
    ends = [e for e in marked if e.phase in {"started", "ended"}]
    problems = [
        Problem("no_length", e.at, (e.entry_id,))
        for e in marked
        if e not in wholes and e not in ends
    ]

    # An onset or a wake that says the same as a whole night is part of it, not another night.
    covered: dict[str, list[str]] = {w.entry_id: [] for w in wholes}
    loose = []
    for e in ends:
        same = [w for w in wholes if abs((w.at if e.phase == "started" else w.end) - e.at) <= SAME]
        if len(same) == 1:
            covered[same[0].entry_id].append(e.entry_id)
        else:
            loose.append(e)

    # Onsets followed by wakes. Exactly one of each makes a night; more than one is for a parent to settle.
    groups: list[tuple[list[Sleep], list[Sleep]]] = []
    for e in loose:
        onsets, wakes = groups[-1] if groups else ([], [])
        first = (onsets or wakes or [e])[0].at
        fresh = not groups or e.at - first > LONGEST or (e.phase == "started" and wakes)
        if fresh:
            groups.append(([], []))
        groups[-1][0 if e.phase == "started" else 1].append(e)
    candidates, onset = [], None
    for number, (onsets, wakes) in enumerate(groups):
        ids = tuple(e.entry_id for e in (*onsets, *wakes))
        at = (wakes or onsets)[-1].at
        if len(onsets) == len(wakes) == 1:
            if fits(onsets[0].at, wakes[0].at):
                imported = onsets[0].imported or wakes[0].imported
                candidates.append(Night(onsets[0].at, wakes[0].at, list(ids), imported))
            else:
                problems.append(Problem("unusual_length", at, ids))
        elif len(onsets) == 1 and not wakes and number == len(groups) - 1 and now - at <= LONGEST:
            onset = onsets[0]
        elif not wakes:
            problems.append(Problem("no_wake" if len(onsets) == 1 else "two_starts", at, ids))
        elif not onsets:
            problems.append(Problem("no_start" if len(wakes) == 1 else "two_wakes", at, ids))
        else:
            problems.append(Problem("two_starts" if len(onsets) > 1 else "two_wakes", at, ids))
    for w in wholes:
        if fits(w.at, w.end):
            candidates.append(Night(w.at, w.end, [w.entry_id, *covered[w.entry_id]], w.imported))
        else:
            problems.append(Problem("unusual_length", w.end, (w.entry_id, *covered[w.entry_id])))

    candidates.sort(key=lambda n: (n.start, n.end))
    clashing = {
        i
        for a, first in enumerate(candidates)
        for b, second in enumerate(candidates)
        if a < b and second.start < first.end
        for i in (a, b)
    }
    # A loose onset or wake inside a night contradicts it as well, and so does one that would give the same night
    # another start or another end: "20:30 to 6:40" and "up for the day at 7:00".
    left = [(p.at, p.reason, p.entry_ids) for p in problems if p.reason != "no_length"]
    if onset is not None:
        left.append((onset.at, "no_wake", (onset.entry_id,)))

    def against_it(night: Night, at: datetime, reason: str) -> bool:
        first = night.end - LONGEST if reason == "no_wake" else night.start
        last = night.start + LONGEST if reason == "no_start" else night.end
        return first <= at <= last

    against: dict[int, tuple[str, ...]] = {}
    for index, night in enumerate(candidates):
        ids = tuple(i for at, reason, found in left if against_it(night, at, reason) for i in found)
        if ids:
            clashing.add(index)
            against[index] = ids
            if onset is not None and onset.entry_id in ids:
                onset = None
    for index in sorted(clashing):
        night = candidates[index]
        ids = (*night.entry_ids, *against.get(index, ()))
        problems.append(Problem("overlap", night.end, ids))
    nights = [n for i, n in enumerate(candidates) if i not in clashing]

    def all_of(ids: Iterable[str]) -> tuple[str, ...]:
        return tuple(i for known in ids for i in (known, *repeats.get(known, ())))

    for night in nights:
        night.entry_ids = list(all_of(night.entry_ids))
    problems = [Problem(p.reason, p.at, all_of(p.entry_ids)) for p in problems]
    return nights, sorted(problems, key=lambda p: (p.at, p.entry_ids)), onset


def typed_nights(entries: Iterable[Sleep], now: datetime) -> list[Night]:
    """The nights the typed entries make by themselves. An imported one can neither add a night nor spoil one."""
    return build([e for e in entries if not e.imported], now)[0]


def add_wakings(nights: list[Night], entries: Iterable[Sleep], zone: ZoneInfo) -> None:
    """Add the time awake to each night. A waking without a length, outside the night, or over another one makes it
    unclear, and so does a "woke up" or "fell asleep" inside the night that nobody named."""
    entries = list(entries)
    timed, repeats = told_once([e for e in entries if e.part == "waking" and e.at is not None])
    entries = [e for e in entries if e.part != "waking" or e.at is None] + timed
    for night in nights:
        inside: list[Sleep] = []
        unclear = False
        days = {night.start.astimezone(zone).date(), night.end.astimezone(zone).date()}
        for e in entries:
            if e.entry_id in night.entry_ids:
                continue
            if e.at is None:
                unclear |= e.part == "waking" and e.on in days
                continue
            end = e.end or e.at
            touches = e.at < night.end and end > night.start or night.start < e.at < night.end
            if not touches:
                continue
            if e.part == "waking":
                night.wakings.append(e.entry_id)
                night.repeats.extend(repeats[e.entry_id])
                if e.end is None or e.at < night.start or e.end > night.end:
                    unclear = True
                else:
                    inside.append(e)
            elif e.part is None and e.phase in {"started", "ended"}:
                unclear = True
        inside.sort(key=lambda e: (e.at, e.entry_id))
        unclear |= any(b.at < a.end for a, b in pairwise(inside))
        night.awake = None if unclear else sum(e.minutes for e in inside)


def from_noon(at: datetime, zone: ZoneInfo) -> int:
    """Minutes on the clock since the last noon, so that 23:50 and 00:10 are twenty minutes apart."""
    local = at.astimezone(zone)
    return ((local.hour - 12) % 24) * 60 + local.minute


def as_clock(minutes: float) -> str:
    total = (round(minutes) + 12 * 60) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def spread(values: list[int]) -> tuple[float, float, float]:
    """The median and the middle half."""
    low, _, high = quantiles(values, n=4, method="inclusive")
    return low, median(values), high


def trends(nights: Iterable[Night], today: date, zone: ZoneInfo) -> dict:
    """Typical values over the last 7 and 28 days, from complete nights a parent logged. Imported ones never count."""
    logged = [n for n in nights if not n.imported]  # see ``typed_nights``
    result: dict = {"periods": [], "usual_onset": None}
    for days, enough in ENOUGH.items():
        first = today - timedelta(days=days - 1)
        chosen = [n for n in logged if first <= n.end.astimezone(zone).date() <= today]
        period: dict = {"days": days, "nights": len(chosen), "needed": enough, "typical": None}
        if len(chosen) >= enough:
            low, middle, high = spread([n.minutes for n in chosen])
            typical = {"span": {"low": round(low), "middle": round(middle), "high": round(high)}}
            for name, instants in (
                ("onset", [n.start for n in chosen]),
                ("wake", [n.end for n in chosen]),
                ("midpoint", [n.middle for n in chosen]),
            ):
                # A wake is measured from midnight: around noon it would split in two.
                shift = 12 * 60 if name == "wake" else 0
                values = [(from_noon(i, zone) + shift) % (24 * 60) for i in instants]
                typical[name] = dict(
                    zip(
                        ("low", "middle", "high"),
                        (as_clock(v - shift) for v in spread(values)),
                        strict=True,
                    )
                )
            period["typical"] = typical
            if days == 28 and len(chosen) >= USUAL_ONSET_NIGHTS:
                result["usual_onset"] = {
                    "from": typical["onset"]["low"],
                    "to": typical["onset"]["high"],
                    "nights": len(chosen),
                }
        result["periods"].append(period)
    return result


def window(today: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """What has to be read for 28 wake dates: a day more, so that an onset the evening before the first is found."""
    first = today - timedelta(days=28)
    start = datetime.combine(first, time.min, tzinfo=zone)
    return start, datetime.combine(today + timedelta(days=1), time.min, tzinfo=zone)
