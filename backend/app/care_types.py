"""Spec 121: pure rules for the parent-only childcare journal. No database, no clock, no network.

Every value a parent confirms is validated here. Unknown fields, ``null``, blank text and half-given
amount/unit pairs are refused; an omitted value stays unknown. The canonical form is deterministic so
a retry can be told from a changed request: object keys sorted, UTF-8, compact separators, instants
as UTC ``YYYY-MM-DDTHH:MM:SS.ffffffZ``, decimals as plain minimal strings, list order preserved, absent
fields omitted (never ``null``). ``null`` appears only for the ``at``/``on`` of an occurrence.
"""

import hashlib
import json
import re
import unicodedata
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    ValidationError,
    model_validator,
)

LOCK_NAMESPACE = 1508311
MERGE_WINDOW_MINUTES = 30
MEDICINE_WINDOW_HOURS = (
    4  # owner decisions: same parent (C9, 24 December 2026), both parents (28 December 2026)
)
FUTURE_TOLERANCE_MINUTES = 5
EARLIEST = datetime(2000, 1, 1, tzinfo=UTC)
LATEST = datetime(2100, 12, 31, 23, 59, tzinfo=UTC)
EARLIEST_DAY = EARLIEST.date()
LATEST_DAY = LATEST.date()

ENTRY_TYPES = (
    "feeding",
    "diaper",
    "sleep",
    "hygiene",
    "medicine",
    "observation",
    "temperature",
    "symptom",
    "mood",
    "growth",
    "milestone",
    "vaccine",
    "appointment",
)
EntryType = Literal[
    "feeding",
    "diaper",
    "sleep",
    "hygiene",
    "medicine",
    "observation",
    "temperature",
    "symptom",
    "mood",
    "growth",
    "milestone",
    "vaccine",
    "appointment",
]


def lock_key(journal_id: uuid.UUID) -> int:
    """Second advisory-lock key: first four bytes of SHA-256 over the 16-byte UUID, signed big-endian.

    A collision only serialises two unrelated journals; it never grants access.
    """
    return int.from_bytes(hashlib.sha256(journal_id.bytes).digest()[:4], "big", signed=True)


# Spec 129: names that mean the same medicine, so that a second entry under another name still asks "same entry or
# separate dose?". It decides only whether to ask; it never says anything about amounts or intervals.
SAME_MEDICINE = {
    **dict.fromkeys(
        (
            "paracetamol",
            "acetaminophen",
            "doliprane",
            "efferalgan",
            "dafalgan",
            "calpol",
            "tylenol",
            "panadol",
            "apiretal",
        ),
        "paracetamol",
    ),
    **dict.fromkeys(
        (
            "ibuprofen",
            "ibuprofene",
            "ibuprofeno",
            "nurofen",
            "advil",
            "motrin",
            "dalsy",
            "junifen",
        ),
        "ibuprofen",
    ),
}
VITAMIN_NAME = re.compile(r"vitamin[ea]?\s*([a-e]\d?)")


def medicine_identity(name: object) -> str | None:
    """A comparable form of a medicine name, or None when it is missing or names two medicines."""
    if not isinstance(name, str) or not name.strip():
        return None
    folded = unicodedata.normalize("NFKD", name.casefold())
    folded = " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())
    known = {SAME_MEDICINE[word] for word in re.findall(r"[a-z]+", folded) if word in SAME_MEDICINE}
    if known:
        return known.pop() if len(known) == 1 else None
    vitamin = VITAMIN_NAME.fullmatch(folded)
    return f"vitamin {vitamin[1]}" if vitamin else folded


Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Medium = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Minutes = Annotated[int, Field(strict=True, ge=1, le=1440)]
Amount = Annotated[Decimal, Field(gt=0, lt=100000, max_digits=8, decimal_places=2)]


_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_HHMM = r"(?:[01]\d|2[0-3]):[0-5]\d"
PlanId = Annotated[str, StringConstraints(pattern=rf"^{_UUID}$")]
PlanSlot = Annotated[
    str, StringConstraints(pattern=rf"^(?:extra|\d{{4}}-\d{{2}}-\d{{2}} (?:day|{_HHMM}))$")
]
ClockTime = Annotated[str, StringConstraints(pattern=rf"^{_HHMM}$")]


class _Values(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def only_provided(cls, data):
        if isinstance(data, dict) and any(v is None or isinstance(v, bool) for v in data.values()):
            raise ValueError("Omit unknown values instead of sending null or booleans")
        return data


class Feeding(_Values):
    kind: Literal["breast", "bottle", "solid", "other"] | None = None
    amount_ml: Amount | None = None
    duration_min: Minutes | None = None
    foods: Annotated[list[Short], Field(min_length=1, max_length=12)] | None = None
    meal: Literal["breakfast", "lunch", "snack", "dinner"] | None = None


class Diaper(_Values):
    kind: Literal["wet", "dirty", "both", "dry"] | None = None


class Sleep(_Values):
    phase: Literal["started", "ended", "slept"] | None = None
    duration_min: Minutes | None = None
    # Spec 141. Only a sleep a parent marked as "night" enters a night; "waking" is time awake in it.
    part: Literal["night", "nap", "waking"] | None = None


class Hygiene(_Values):
    kind: Literal["bath", "nails", "skin_care", "teeth", "hair", "other"] | None = None
    product: Short | None = None


class Medicine(_Values):
    kind: Literal["vitamin", "medicine"] | None = None
    name: Short | None = None
    amount: Amount | None = None
    unit: Literal["ml", "mg", "g", "drops", "tablets", "sachets"] | None = None
    # Which reminder this dose answers (spec 140): "2026-12-29 08:00", "2026-12-29 day", or "extra" for none.
    plan: PlanId | None = None
    slot: PlanSlot | None = None

    @model_validator(mode="after")
    def pair(self):
        if (self.amount is None) != (self.unit is None):
            raise ValueError("An amount needs its unit and a unit needs its amount")
        if (self.plan is None) != (self.slot is None):
            raise ValueError("A plan needs its reminder and a reminder needs its plan")
        return self


class Observation(_Values):
    text: Long


class Temperature(_Values):
    value: Annotated[Decimal, Field(gt=0, lt=200, max_digits=5, decimal_places=1)] | None = None
    unit: Literal["C", "F"] | None = None

    @model_validator(mode="after")
    def plausible(self):
        if (self.value is None) != (self.unit is None):
            raise ValueError("A temperature needs its unit and a unit needs its value")
        if self.value is not None:
            low, high = (
                (Decimal(30), Decimal(45)) if self.unit == "C" else (Decimal(86), Decimal(113))
            )
            if not low <= self.value <= high:
                raise ValueError("Temperature outside the plausible range for its unit")
        return self


class Symptom(_Values):
    name: Short | None = None
    details: Long | None = None


def _only_emoji(value: str) -> str:
    """Pictures only: a letter, digit or markup sign would make it a hidden note."""
    if any(c.isalnum() or c.isspace() or c in "<>&_" for c in value) or not any(
        unicodedata.category(c) == "So" for c in value
    ):
        raise ValueError("Only an emoji")
    return value


Emoji = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=16),
    AfterValidator(_only_emoji),
]


class Mood(_Values):
    """``day_emoji`` is the one emoji the parents put beside a date (spec 139); it says nothing about the mood."""

    mood: Literal["calm", "happy", "fussy", "crying", "tired", "other"] | None = None
    day_emoji: Emoji | None = None


class Growth(_Values):
    weight_g: Annotated[Decimal, Field(gt=0, lt=50000, max_digits=7, decimal_places=1)] | None = (
        None
    )
    length_cm: Annotated[Decimal, Field(gt=0, lt=250, max_digits=5, decimal_places=1)] | None = None
    head_cm: Annotated[Decimal, Field(gt=0, lt=100, max_digits=5, decimal_places=1)] | None = None


class Milestone(_Values):
    text: Long


class Vaccine(_Values):
    """``planned`` is a date the parents were given, never a schedule Butler worked out (spec 138). Without a status
    the vaccine was given, as in every entry saved before."""

    name: Short | None = None
    status: Literal["given", "planned"] | None = None
    doctor: Medium | None = None
    address: Medium | None = None
    phone: Annotated[str, StringConstraints(pattern=r"^[0-9+(). /-]{3,32}$")] | None = None
    lot: Short | None = None


class Appointment(_Values):
    title: Medium | None = None
    details: Long | None = None


VALUE_MODELS: dict[str, type[_Values]] = {
    "feeding": Feeding,
    "diaper": Diaper,
    "sleep": Sleep,
    "hygiene": Hygiene,
    "medicine": Medicine,
    "observation": Observation,
    "temperature": Temperature,
    "symptom": Symptom,
    "mood": Mood,
    "growth": Growth,
    "milestone": Milestone,
    "vaccine": Vaccine,
    "appointment": Appointment,
}
if set(VALUE_MODELS) != set(ENTRY_TYPES):
    raise RuntimeError("VALUE_MODELS must cover exactly ENTRY_TYPES")


def canonical_decimal(value: Decimal) -> str:
    return format(value.normalize(), "f")


def canonical_instant(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical_values(entry_type: str, raw: object) -> dict:
    """Validate typed values and return their canonical, JSON-ready form (provided fields only)."""
    if entry_type not in VALUE_MODELS or not isinstance(raw, dict):
        raise ValueError("Invalid values")
    model = VALUE_MODELS[entry_type].model_validate(raw)
    result: dict = {}
    for key, value in model.model_dump(exclude_unset=True).items():
        result[key] = canonical_decimal(value) if isinstance(value, Decimal) else value
    return result


def value_problem(entry_type: str, raw: object) -> bool:
    try:
        canonical_values(entry_type, raw)
    except (ValueError, ValidationError):
        return True
    return False


def field_names(entry_type: str) -> frozenset[str]:
    return frozenset(VALUE_MODELS[entry_type].model_fields)


class OccurrenceInput(BaseModel):
    """What a parent supplies. No ``at`` and exact precision means "when I save this"."""

    model_config = ConfigDict(extra="forbid")
    precision: Literal["exact", "date_only", "unknown"] = "exact"
    at: AwareDatetime | None = None
    on: date | None = None

    @model_validator(mode="after")
    def consistent(self):
        if self.precision == "exact" and self.on is not None:
            raise ValueError("An exact occurrence has no date-only value")
        if self.precision == "date_only" and (self.on is None or self.at is not None):
            raise ValueError("A date-only occurrence needs exactly a date")
        if self.precision == "unknown" and (self.at is not None or self.on is not None):
            raise ValueError("An unknown occurrence carries no time")
        if self.at is not None and (self.at < EARLIEST or self.at > LATEST):
            raise ValueError("Occurrence is outside the supported range")
        if self.on is not None and not EARLIEST_DAY <= self.on <= LATEST_DAY:
            raise ValueError("Occurrence is outside the supported range")
        return self

    @property
    def explicit(self) -> bool:
        return not (self.precision == "exact" and self.at is None)

    def canonical(self) -> dict:
        return {
            "precision": self.precision,
            "at": canonical_instant(self.at) if self.at is not None else None,
            "on": self.on.isoformat() if self.on is not None else None,
        }


class Resolved:
    """An occurrence after the server filled in the entry time where the parent gave none."""

    __slots__ = ("at", "on", "precision", "source")

    def __init__(self, precision, at, on, source):
        self.precision, self.at, self.on, self.source = precision, at, on, source

    def as_view(self) -> dict:
        return {
            "precision": self.precision,
            "at": self.at.astimezone(UTC).isoformat().replace("+00:00", "Z") if self.at else None,
            "on": self.on.isoformat() if self.on else None,
            "source": self.source,
        }


def resolve_occurrence(
    value: OccurrenceInput, entered_at: datetime, *, correction=False
) -> Resolved:
    if value.precision == "exact" and value.at is None:
        if correction:
            raise ValueError("A corrected exact time must be given")
        return Resolved("exact", entered_at, None, "entry_time")
    return Resolved(
        value.precision,
        value.at.astimezone(UTC) if value.at else None,
        value.on,
        "correction" if correction else "explicit",
    )


# Spec 145: what may be saved without a tap, by the owner's decision of 31 December 2026. Never health or medicine.
AT_ONCE_TYPES = frozenset({"feeding", "diaper", "sleep", "hygiene"})
AT_ONCE_HOURS = 24
AT_ONCE_SECONDS = 60  # from the reading to the save


def fits_at_once(entry_type: str, resolved: Resolved, now: datetime) -> bool:
    """An everyday entry with a known time in the last day."""
    return (
        entry_type in AT_ONCE_TYPES
        and resolved.precision == "exact"
        and resolved.at is not None
        and -FUTURE_TOLERANCE_MINUTES * 60
        <= (now - resolved.at).total_seconds()
        <= AT_ONCE_HOURS * 3600
    )


def is_planned(entry_type: str, values: dict) -> bool:
    return entry_type == "vaccine" and values.get("status") == "planned"


def future_problem(
    entry_type: str, resolved: Resolved, now: datetime, today: date, values: dict | None = None
) -> bool:
    """Only appointments and planned vaccines may lie ahead. ``today`` is the date in the journal's timezone."""
    if entry_type == "appointment" or is_planned(entry_type, values or {}):
        return False
    if resolved.on is not None:
        return resolved.on > today
    if resolved.at is None:
        return False
    return (resolved.at - now).total_seconds() > FUTURE_TOLERANCE_MINUTES * 60


# Spec 145: the key of a save without a tap is made by the server and carries its end, in seconds since 1970. The end
# is part of the key, so nobody can ask about one end and save with another: another end is another key.
ONCE_KEY = re.compile(r"once-([0-9]{10})-[a-f0-9]{32}")


def once_key(now: datetime) -> str:
    return f"once-{int(now.timestamp()) + AT_ONCE_SECONDS}-{uuid.uuid4().hex}"


def seconds_left(key: str, now: datetime) -> float:
    return int(ONCE_KEY.fullmatch(key)[1]) - now.timestamp()


def ordinary(key: str) -> str:
    if key.startswith("once-"):
        raise ValueError("This key belongs to a save at once")
    return key


AnyKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,64}$")]
SubmissionKey = Annotated[AnyKey, AfterValidator(ordinary)]
OnceKey = Annotated[str, StringConstraints(pattern=rf"^{ONCE_KEY.pattern}$")]
FIELD_NAME = re.compile(r"^[a-z_]{1,24}$")


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["same", "different"]
    candidate_id: uuid.UUID
    candidate_revision: int = Field(strict=True, ge=1)
    resolutions: dict[str, Literal["keep_existing", "use_incoming"]] = Field(
        default_factory=dict, max_length=24
    )

    @model_validator(mode="after")
    def resolutions_only_for_same(self):
        if self.resolutions and self.decision != "same":
            raise ValueError("Resolutions apply only to a same-event decision")
        if any(not FIELD_NAME.fullmatch(key) for key in self.resolutions):
            raise ValueError("Invalid resolution field")
        return self

    def canonical(self) -> dict:
        return {
            "decision": self.decision,
            "candidate_id": str(self.candidate_id),
            "candidate_revision": self.candidate_revision,
            "resolutions": dict(sorted(self.resolutions.items())),
        }


class ConfirmItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: Annotated[str, StringConstraints(max_length=32)] | None = None
    type: EntryType
    occurrence: OccurrenceInput = Field(default_factory=OccurrenceInput)
    values: dict = Field(default_factory=dict)
    note: Long | None = None
    duplicate_decision: Decision | None = None

    @model_validator(mode="after")
    def typed(self):
        self.values = canonical_values(self.type, self.values)
        return self

    def canonical(self) -> dict:
        item = {
            "type": self.type,
            "occurrence": self.occurrence.canonical(),
            "values": self.values,
        }
        if self.note is not None:
            item["note"] = self.note
        if self.duplicate_decision is not None:
            item["duplicate_decision"] = self.duplicate_decision.canonical()
        return item


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journal_id: uuid.UUID
    submission_key: AnyKey
    items: list[ConfirmItem] = Field(min_length=1, max_length=20)
    # Spec 145: saved without a tap on Save. Only everyday entries qualify; the server decides again.
    at_once: StrictBool = False

    @model_validator(mode="after")
    def with_its_own_key(self):
        if self.at_once != (ONCE_KEY.fullmatch(self.submission_key) is not None):
            raise ValueError("Only a save at once has a key with an end")
        if not self.at_once:
            ordinary(self.submission_key)
        return self


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journal_id: uuid.UUID
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    language: Literal["en", "fr", "es"]
    # Spec 143: "rules" skips the local model, when the parent does not want to wait for it.
    reader: Literal["model", "rules"] = "model"
    # Spec 146: the parent said that the text is an entry and no correction.
    as_entry: StrictBool = False
    # Spec 148 step B: the text waited in the list, and is read as of the moment it was said.
    note_id: uuid.UUID | None = None


class JournalOnly(BaseModel):
    model_config = ConfigDict(extra="forbid")
    journal_id: uuid.UUID


class ReceiptRequest(JournalOnly):
    """Spec 145: was the save with this key done? Asked after the answer to it was lost."""

    submission_key: OnceKey


class NoteRequest(BaseModel):
    """Spec 148 step B: what a phone sends with its key. Nothing else can be named, not even the journal."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class NewKeyRequest(JournalOnly):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class EndKeyRequest(JournalOnly):
    key_id: uuid.UUID


class CloseNoteRequest(JournalOnly):
    note_id: uuid.UUID
    how: Literal["saved", "discarded"]


class AskRequest(JournalOnly):
    """Spec 144. "rules" skips the local model, as for a draft."""

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    reader: Literal["model", "rules"] = "model"


class HandoverRequest(JournalOnly):
    since: AwareDatetime


class DoctorRequest(JournalOnly):
    days: Annotated[int, Field(strict=True, ge=1, le=90)]
    parts: Annotated[
        list[
            Literal[
                "symptoms",
                "temperatures",
                "medicines",
                "growth",
                "vaccines",
                "notes",
                "moods",
                "feeding",
                "sleep",
            ]
        ],
        Field(min_length=1, max_length=9),
    ]


class TimelineRequest(JournalOnly):
    day: date | None = Field(default=None, ge=EARLIEST_DAY, le=LATEST_DAY)


class CorrectRequest(JournalOnly):
    """``clear_values`` and ``clear_note`` are the only way to remove something; omitted stays as is."""

    expected_revision: int = Field(strict=True, ge=1)
    occurrence: OccurrenceInput | None = None
    values: dict | None = None
    note: Long | None = None
    clear_values: Annotated[list[Short], Field(min_length=1, max_length=12)] | None = None
    clear_note: Literal[True] | None = None

    @model_validator(mode="after")
    def something(self):
        if (
            self.occurrence is None
            and not self.values
            and self.note is None
            and self.clear_values is None
            and self.clear_note is None
        ):
            raise ValueError("Nothing to correct")
        if self.clear_note is not None and self.note is not None:
            raise ValueError("A note cannot be both set and cleared")
        if self.clear_values is not None:
            if len(set(self.clear_values)) != len(self.clear_values):
                raise ValueError("A value is cleared once")
            if set(self.clear_values) & set(self.values or {}):
                raise ValueError("A value cannot be both set and cleared")
        if (
            self.occurrence is not None
            and self.occurrence.precision == "exact"
            and self.occurrence.at is None
        ):
            raise ValueError("A corrected exact time must be given")
        return self


class VoidRequest(JournalOnly):
    expected_revision: int = Field(strict=True, ge=1)
    reason: Medium


MAX_BASE64 = 700_000  # base64 of the 512 KiB file cap (699,052 characters), with a little slack
LineRef = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class ImportPreviewRequest(BaseModel):
    """A synthetic ``.docx`` file as base64. The file name is deliberately not accepted."""

    model_config = ConfigDict(extra="forbid")
    journal_id: uuid.UUID
    content_base64: Annotated[str, StringConstraints(min_length=4, max_length=MAX_BASE64)]


class ImportChoice(BaseModel):
    """The parent's decision for one line of the file. The server re-derives everything else."""

    model_config = ConfigDict(extra="forbid")
    ref: LineRef
    reading: Literal["dmy", "mdy"] | None = None
    as_observation: StrictBool = False
    allow_repeat: StrictBool = False
    duplicate_decision: Decision | None = None


class ImportConfirmRequest(ImportPreviewRequest):
    submission_key: SubmissionKey
    choices: list[ImportChoice] = Field(min_length=1, max_length=600)


REVIEWED_BATCH = 200


class ReviewedItem(ConfirmItem):
    """One entry of a reviewed file (spec 136, slice B): already typed, dated and checked by a parent."""

    ref: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,32}$")]
    line: int | None = Field(default=None, strict=True, ge=1, le=100_000)

    @model_validator(mode="after")
    def dated(self):
        if self.occurrence.precision == "unknown" or not self.occurrence.explicit:
            raise ValueError("A reviewed entry states its own time or date")
        return self


class ReviewedPreviewRequest(JournalOnly):
    source_sha256: LineRef
    items: list[ReviewedItem] = Field(min_length=1, max_length=REVIEWED_BATCH)

    @model_validator(mode="after")
    def distinct(self):
        if len({item.ref for item in self.items}) != len(self.items):
            raise ValueError("Each entry has its own reference")
        return self


class ReviewedConfirmRequest(ReviewedPreviewRequest):
    submission_key: SubmissionKey


FOOD_ACTIONS = ("paused", "resumed", "excluded", "brought_back")


class FoodDecisionRequest(JournalOnly):
    """``expected_decision`` and ``symptom_id`` are what the parent saw: the food's latest decision (0: none) and the
    symptom the question was about (null: no question)."""

    food: Short
    action: Literal["paused", "resumed", "excluded", "brought_back"]
    expected_decision: int = Field(strict=True, ge=0, le=2**31 - 1)
    symptom_id: uuid.UUID | None


class PlanInstruction(BaseModel):
    """What a parent read on the prescription or the leaflet and entered. Every number is theirs."""

    model_config = ConfigDict(extra="forbid")
    source: Literal["prescription", "leaflet", "doctor", "other"]
    min_interval_min: int | None = Field(default=None, strict=True, ge=30, le=2880)
    max_per_day: int | None = Field(default=None, strict=True, ge=1, le=24)
    weight_kg: Amount | None = None
    text: Medium | None = None

    @model_validator(mode="after")
    def something(self):
        if self.min_interval_min is None and self.max_per_day is None and self.text is None:
            raise ValueError("An instruction says something")
        return self


class PlanContent(BaseModel):
    """One medicine or vitamin: what, how much in the parent's own unit, and when."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["medicine", "vitamin"]
    name: Short
    amount: Amount | None = None
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)] | (
        None
    ) = None
    when: Literal["times", "daily", "needed"]
    times: Annotated[list[ClockTime], Field(min_length=1, max_length=8)] | None = None
    starts_on: date = Field(ge=EARLIEST_DAY, le=LATEST_DAY)
    ends_on: date | None = Field(default=None, ge=EARLIEST_DAY, le=LATEST_DAY)
    instruction: PlanInstruction | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.amount is None) != (self.unit is None):
            raise ValueError("An amount needs its unit and a unit needs its amount")
        if (self.when == "times") != (self.times is not None):
            raise ValueError("Only a plan at fixed times has times")
        if self.times is not None:
            if len(set(self.times)) != len(self.times):
                raise ValueError("A time is written once")
            self.times = sorted(self.times)
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("A plan ends on or after the day it starts")
        if medicine_identity(self.name) is None:
            raise ValueError("A plan is for one medicine")
        return self

    def canonical(self) -> dict:
        def plain(value):
            if isinstance(value, Decimal):
                return canonical_decimal(value)
            if isinstance(value, date):
                return value.isoformat()
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items() if v is not None}
            return value

        return plain(self.model_dump())


class PlanRequest(JournalOnly):
    """A new plan or its next version. The page makes the id, so that sending it twice makes one plan.

    ``instruction_checked`` is the parent's own statement, asked again for a new or changed instruction or product."""

    plan_id: uuid.UUID
    expected_revision: int = Field(strict=True, ge=0, le=100_000)
    active: bool = Field(strict=True)
    content: PlanContent
    instruction_checked: bool = Field(default=False, strict=True)


class PlanHistoryRequest(JournalOnly):
    plan_id: uuid.UUID


class ReminderMarkRequest(JournalOnly):
    """Hide a reminder for both parents, or show it again. Never a dose. ``expected_revision`` is the plan's version
    or the vaccine entry's revision that the parent saw."""

    subject: Literal["plan", "vaccine"]
    subject_id: uuid.UUID
    day: date = Field(ge=EARLIEST_DAY, le=LATEST_DAY)
    slot: Annotated[str, StringConstraints(pattern=rf"^(?:day|{_HHMM})$")]
    action: Literal["cleared", "restored"]
    expected_revision: int = Field(strict=True, ge=1, le=100_000)


class DoseHistoryRequest(JournalOnly):
    first: date = Field(ge=EARLIEST_DAY, le=LATEST_DAY)
    last: date = Field(ge=EARLIEST_DAY, le=LATEST_DAY)
    plan_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def ordered(self):
        if not 0 <= (self.last - self.first).days <= 366:
            raise ValueError("At most one year, from the first day to the last")
        return self


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def payload_digest(journal_id: uuid.UUID, items: list[dict]) -> str:
    return hashlib.sha256(
        canonical_json({"v": 1, "journal_id": str(journal_id), "items": items})
    ).hexdigest()
