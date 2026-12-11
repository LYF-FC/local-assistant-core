"""Finite explicit recurrence rules; no free-form rule/parser or provider access."""

from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.calendar_contracts import date_only, zone
from app.manual_tasks import Expected, Scoped


class Values(Scoped):
    title: str = Field(min_length=1, max_length=160)
    details: str = Field(default="", max_length=2000)
    source_reference: str = Field(min_length=1, max_length=512)
    timezone: str = Field(min_length=1, max_length=64)
    local_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    frequency: Literal["daily", "weekly", "monthly", "yearly", "ordinal"]
    interval: int = Field(strict=True, ge=1, le=4)
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    month_days: list[int] = Field(default_factory=list, max_length=31)
    months: list[int] = Field(default_factory=list, max_length=12)
    # Ordinal rules only: the nth ISO weekday of a month; 5 means the last one.
    nth: int | None = Field(default=None, strict=True, ge=1, le=5)
    weekday: int | None = Field(default=None, strict=True, ge=1, le=7)
    exceptions: list[date] = Field(default_factory=list, max_length=366)
    starts_on: date
    ends_on: date
    remind: bool = Field(strict=True)
    _zone = field_validator("timezone")(zone)
    _dates = field_validator("starts_on", "ends_on", mode="before")(date_only)

    @field_validator("title", "source_reference")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Nonblank text required")
        return value.strip()

    @field_validator("weekdays", mode="before")
    @classmethod
    def days(cls, value):
        if (
            not isinstance(value, list)
            or any(type(x) is not int or not 1 <= x <= 7 for x in value)
            or len(set(value)) != len(value)
        ):
            raise ValueError("Distinct ISO weekdays required")
        return sorted(value)

    @field_validator("month_days", mode="before")
    @classmethod
    def days_of_month(cls, value):
        if (
            not isinstance(value, list)
            or any(type(x) is not int or not 1 <= x <= 31 for x in value)
            or len(set(value)) != len(value)
        ):
            raise ValueError("Distinct days of month required")
        return sorted(value)

    @field_validator("months", mode="before")
    @classmethod
    def months_of_year(cls, value):
        if (
            not isinstance(value, list)
            or any(type(x) is not int or not 1 <= x <= 12 for x in value)
            or len(set(value)) != len(value)
        ):
            raise ValueError("Distinct months of the year required")
        return sorted(value)

    @field_validator("exceptions", mode="before")
    @classmethod
    def excluded(cls, value):
        if not isinstance(value, list) or len(value) > 366:
            raise ValueError("Bounded exception date list required")
        return [date_only(x) for x in value]

    @field_validator("exceptions")
    @classmethod
    def distinct_excluded(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Distinct exception dates required")
        return sorted(value)

    @model_validator(mode="after")
    def valid_rule(self):
        if not 0 <= (self.ends_on - self.starts_on).days <= 365:
            raise ValueError("Finite rule of at most 366 days required")
        if (self.frequency == "weekly") != bool(self.weekdays):
            raise ValueError("Weekdays are required only for weekly rules")
        if (self.frequency in {"monthly", "yearly"}) != bool(self.month_days):
            raise ValueError("Month days are required only for monthly and yearly rules")
        if (self.frequency in {"yearly", "ordinal"}) != bool(self.months):
            raise ValueError("Months are required only for yearly and ordinal rules")
        ordinal = self.frequency == "ordinal"
        if (self.nth is not None) != ordinal or (self.weekday is not None) != ordinal:
            raise ValueError("Nth and weekday are required only for ordinal rules")
        if any(not self.starts_on <= day <= self.ends_on for day in self.exceptions):
            raise ValueError("Exception dates must fall within the rule dates")
        return self


class Save(Values):
    authorize_future_tasks: Literal[True]

    @field_validator("authorize_future_tasks", mode="before")
    @classmethod
    def authorize(cls, value):
        if value is not True:
            raise ValueError("Explicit scheduling authorization required")
        return value


class Correct(Save):
    expected_revision: int = Field(strict=True, ge=1)


class Action(Expected):
    action: Literal["pause", "resume", "forget"]


class Query(Scoped):
    after: UUID | None = None
    search: str = Field(default="", max_length=160, pattern=r"^[^\x00]*$")


class History(Scoped):
    after: int = Field(default=0, strict=True, ge=0)


class Occurrences(Scoped):
    after_date: date | None = None


class Export(History):
    after_date: date | None = None
    acknowledge_copy_limits: Literal[True]

    @field_validator("acknowledge_copy_limits", mode="before")
    @classmethod
    def acknowledge(cls, value):
        if value is not True:
            raise ValueError("Explicit copy acknowledgement required")
        return value


def local_instant(day, clock, timezone):
    """Round-trip both folds; a gap has no instant, a fold chooses the earlier one."""
    naive = datetime.combine(day, time.fromisoformat(clock))
    z = ZoneInfo(timezone)
    valid = []
    for fold in (0, 1):
        instant = naive.replace(tzinfo=z, fold=fold).astimezone(UTC)
        if instant.astimezone(z).replace(tzinfo=None) == naive:
            valid.append(instant)
    return min(valid) if valid else None


def eligible(values, day):
    """Match one local date; a month or year without a selected day has no substitute."""
    if day in values.exceptions:
        return False
    start = values.starts_on
    if values.frequency == "daily":
        return (day - start).days % values.interval == 0
    if values.frequency == "weekly":
        monday = start - timedelta(days=start.weekday())
        weeks = (day - monday).days // 7
        return weeks % values.interval == 0 and day.isoweekday() in values.weekdays
    if values.frequency == "yearly":
        # A date that does not exist (29 February) has no occurrence; it is never clamped.
        years = day.year - start.year
        return (
            years % values.interval == 0
            and day.month in values.months
            and day.day in values.month_days
        )
    months = (day.year - start.year) * 12 + day.month - start.month
    if values.frequency == "ordinal":
        if months % values.interval or day.month not in values.months:
            return False
        if day.isoweekday() != values.weekday:
            return False
        if values.nth == 5:  # Last: no later same weekday in this month.
            return day.day + 7 > monthrange(day.year, day.month)[1]
        return (day.day - 1) // 7 + 1 == values.nth
    return months % values.interval == 0 and day.day in values.month_days


def resolve(values, now, *, resumed=False):
    z = ZoneInfo(values.timezone)
    today = now.astimezone(z).date()
    if values.starts_on < today and not resumed:
        raise ValueError("Start date must be today or later")
    plan = []
    for offset in range((values.ends_on - values.starts_on).days + 1):
        day = values.starts_on + timedelta(days=offset)
        if day < today or not eligible(values, day):
            continue
        instant = local_instant(day, values.local_time, values.timezone)
        if instant is not None and instant <= now:
            continue
        plan.append({"day": day.isoformat(), "due_at": instant.isoformat() if instant else None})
    if not any(item["due_at"] for item in plan):
        raise ValueError("At least one future real occurrence is required")
    # Other frequencies keep the stored shape they had before ordinal rules existed.
    stored = set(Values.model_fields)
    if values.frequency != "ordinal":
        stored -= {"nth", "weekday"}
    return {
        "values": values.model_dump(mode="json", include=stored),
        "plan": plan,
    }


def next_at(data, position=0):
    return next(
        (datetime.fromisoformat(p["due_at"]) for p in data["plan"][position:] if p["due_at"]), None
    )
