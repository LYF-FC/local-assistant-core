"""Spec 143: the childcare journal's use of a local model, and the owner's choice of it.

Off unless ``BUTLER_CHILDCARE_MODEL_ENABLED`` is true. The relay is the only address used. A reading never holds a
database transaction: access is checked before the text leaves the API and again before a result is released. The text
and the model's answer are not stored and not logged; the audit names the model and nothing the parent wrote.
"""

import hashlib
import time
from datetime import UTC, datetime
from threading import BoundedSemaphore
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text as sql

from app import care_model_wire as wire
from app import care_reading, identity
from app.care_foods import food_identity
from app.config import settings
from app.manual_tasks import authority

# Two parents may each wait for one reading. More than that answers with the rules at once.
_slots = BoundedSemaphore(2)
REASONS = {"off", "none", "changed", "restored", "busy", "slow", "failed"}
LIST_BYTES = 262144
Name = Annotated[str, StringConstraints(pattern=rf"^{wire.MODEL.pattern}$")]
Digest = Annotated[str, StringConstraints(pattern=rf"^{wire.DIGEST.pattern}$")]


class Admin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["technical_admin"]


class Chosen(Admin):
    name: Name
    digest: Digest


class Choice(Admin):
    """Both, or neither for "rules only"."""

    name: Name | None
    digest: Digest | None


def ask(method, path, payload, limit, seconds):
    if not settings.childcare_model_enabled:
        raise wire.Unavailable("off")
    try:
        status, value = wire.call(
            wire.RELAY_URL, method, path, payload, limit, time.monotonic() + seconds
        )
    except TimeoutError:
        raise wire.Unavailable("slow") from None
    except (OSError, ValueError, RecursionError):
        raise wire.Unavailable("failed") from None
    if status != 200 or not isinstance(value, dict):
        reason = value.get("reason") if isinstance(value, dict) else None
        raise wire.Unavailable(reason if reason in REASONS else "failed")
    return value


# A dump carries none of these numbers: PostgreSQL gives new ones to a restored database and to each table it creates.
STAMP = """SELECT concat_ws(':', (SELECT system_identifier FROM pg_control_system()),
  (SELECT oid FROM pg_database WHERE datname = current_database()),
  'care_journals'::regclass::oid, pg_relation_filenode('care_journals'),
  'audit_events'::regclass::oid, pg_relation_filenode('audit_events'))"""


def database_stamp(db) -> str:
    """Which database this is. A model chosen with another one is not used until the owner chooses again."""
    postgres = db.get_bind().dialect.name == "postgresql"
    told = db.execute(sql(STAMP)).scalar_one() if postgres else "no-stamp"
    return hashlib.sha256(str(told).encode()).hexdigest()


def model_name(value) -> str:
    if not isinstance(value, str) or not wire.MODEL.fullmatch(value):
        raise wire.Unavailable("failed")
    return value


def read(text: str, now: datetime, zone: ZoneInfo, stamp: str, model: dict | None = None) -> dict:
    """``{"proposals", "reader"}``. The rules answer when no model does; ``reader`` says which and why."""
    if not _slots.acquire(blocking=False):
        raise wire.Unavailable("busy")
    try:
        seconds = (wire.TRY_SECONDS if model else wire.READ_SECONDS) + 2
        local = now.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        value = ask(
            "POST",
            "/read",
            {"now": local, "text": text, "model": model, "stamp": stamp},
            65536,
            seconds,
        )
    finally:
        _slots.release()
    try:
        events = wire.clean_events(value)
        taken = value.get("seconds")
        return {
            "proposals": care_reading.combine(text, events, now, zone),
            "reader": {
                "mode": "model",
                "model": model_name(value.get("model")),
                "reason": None,
                "seconds": taken if type(taken) in (int, float) and 0 <= taken < 1000 else None,
            },
        }
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, RecursionError):
        # Whatever a model wrote, the parent still gets the rules' reading.
        raise wire.Unavailable("failed") from None


def read_question(text: str, now: datetime, zone: ZoneInfo, stamp: str) -> dict:
    """Spec 144: the model's reading of a question. It gets the question and the local time, nothing recorded."""
    if not _slots.acquire(blocking=False):
        raise wire.Unavailable("busy")
    try:
        local = now.astimezone(zone).strftime("%Y-%m-%d %H:%M")
        body = {"now": local, "text": text, "model": None, "stamp": stamp}
        value = ask("POST", "/ask", body, 65536, wire.READ_SECONDS + 2)
    finally:
        _slots.release()
    try:
        taken = value.get("seconds")
        return {
            "request": wire.clean_request(value.get("request")),
            "reader": {
                "mode": "model",
                "model": model_name(value.get("model")),
                "reason": None,
                "seconds": taken if type(taken) in (int, float) and 0 <= taken < 1000 else None,
            },
        }
    except TypeError:
        raise wire.Unavailable("failed") from None


def rules_reader(reason: str | None) -> dict:
    return {"mode": "rules", "model": None, "reason": reason, "seconds": None}


# --- settings ---------------------------------------------------------------------------------


def listed() -> dict:
    value = ask("GET", "/models", None, LIST_BYTES, 20)
    models = []
    for m in value.get("models") if isinstance(value.get("models"), list) else []:
        if (
            isinstance(m, dict)
            and isinstance(m.get("digest"), str)
            and wire.DIGEST.fullmatch(m["digest"])
            and type(m.get("size")) is int
        ):
            models.append(
                {
                    "name": model_name(m.get("name")),
                    "digest": m["digest"],
                    "size": m["size"],
                    "parameters": str(m.get("parameters") or "")[:32],
                    "quantization": str(m.get("quantization") or "")[:32],
                    "loaded": m.get("loaded") is True,
                    "always_thinks": m.get("always_thinks") is True,
                }
            )
    return {"models": models[: wire.MOST_MODELS], "selected": pair(value.get("selected"))}


def pair(value) -> dict | None:
    if (
        isinstance(value, dict)
        and isinstance(value.get("name"), str)
        and isinstance(value.get("digest"), str)
        and wire.MODEL.fullmatch(value["name"])
        and isinstance(value.get("stamp"), str)
        and wire.DIGEST.fullmatch(value["digest"])
    ):
        return {"name": value["name"], "digest": value["digest"], "stamp": value["stamp"]}
    return None


def settled(attempt: str, chosen: dict) -> str | None:
    """What became of a change, once nothing more can come of it. ``None`` when the relay cannot be asked.

    ``made``: this change was made. ``in_force``: the relay does not know this change as made, but the same choice is
    in use, for example by another administrator. ``not_made``: another choice is in use.

    Asking ends the change: if it was not made by now, the relay refuses it when it arrives later. A relay that was
    started again forgets the numbers, so a change it had made is then only ``in_force``.
    """
    try:
        value = ask("POST", "/settle", {"attempt": attempt}, 4096, 15)
    except wire.Unavailable:
        return None
    if type(value.get("made")) is not bool or "selected" not in value:
        return None
    if value["made"]:
        return "made"
    return "in_force" if pair(value["selected"]) == (chosen or None) else "not_made"


def settings_view(stamp: str) -> dict:
    """The list as Ollama has it now. ``state`` tells the owner whether the choice can be used."""
    try:
        value = listed()
    except wire.Unavailable as error:
        return {"state": error.reason, "models": [], "selected": None}
    chosen = value["selected"]
    made_with = chosen.pop("stamp") if chosen else None
    if chosen is None:
        state = "none"
    elif made_with != stamp:
        state = "restored"
    elif chosen in [{"name": m["name"], "digest": m["digest"]} for m in value["models"]]:
        state = "ready"
    else:
        state = "changed"
    return {"state": state, **value}


def admin(db, token, csrf):
    return authority(
        db,
        token,
        csrf,
        "technical_admin",
        event_prefix="childcare_model",
        scope_lock="installation",
    )


def record(db, user, event: str, outcome: str = "success", **metadata) -> None:
    identity.audit(
        db,
        f"childcare_model.{event}",
        outcome,
        user=user,
        scope="technical_admin",
        entity_type="local_model",
        entity="childcare",
        metadata=metadata,
    )


# Invented sentences with what each must become. They are what "Try" runs, at a fixed invented time.
SAMPLE_NOW = datetime(2026, 3, 4, 14, 30, tzinfo=UTC)
SAMPLES = (
    (
        "Carrots and chicken at lunch and a wet diaper at 10",
        [
            ("feeding", {"foods": ["carrots", "chicken"], "meal": "lunch"}, None),
            ("diaper", {"kind": "wet"}, "10:00"),
        ],
    ),
    (
        "biberon de 180 ml à 9h30 et sieste de 10h à 11h30",
        [
            ("feeding", {"kind": "bottle", "amount_ml": "180"}, "09:30"),
            ("sleep", {"duration_min": 90}, "10:00"),
        ],
    ),
    (
        "le di 2,5 ml de apiretal a las 8:15 y luego comió pera",
        [
            ("medicine", {"amount": "2.5", "unit": "ml"}, "08:15"),
            ("feeding", {"foods": ["pera"]}, None),
        ],
    ),
)


def alike(key: str, wanted, found) -> bool:
    if key == "foods" and isinstance(found, list):
        return [food_identity(f) for f in found] == [food_identity(f) for f in wanted]
    if isinstance(wanted, str) and isinstance(found, str):
        return found.casefold() == wanted.casefold()
    return found == wanted


def matches(expected, proposals) -> bool:
    """Every expected event is there with its values and time, and nothing else is."""
    if len(proposals) != len(expected):
        return False
    for (entry_type, values, clock), found in zip(expected, proposals, strict=True):
        at = found["occurrence"].get("at")
        if (
            found["type"] != entry_type
            or not all(alike(k, v, found["values"].get(k)) for k, v in values.items())
            or (at[11:16] if at else None) != clock
        ):
            return False
    return True


def try_model(name: str, digest: str, stamp: str) -> dict:
    """Run the invented sentences with one installed model, without choosing it."""
    results = []
    for sentence, expected in SAMPLES:
        try:
            chosen = {"name": name, "digest": digest}
            value = read(sentence, SAMPLE_NOW, ZoneInfo("UTC"), stamp, chosen)
        except wire.Unavailable as error:
            results.append(
                {"text": sentence, "right": False, "seconds": None, "reason": error.reason}
            )
            if error.reason != "failed":
                break  # not there, busy or too slow: the next sentence would only wait again
            continue
        results.append(
            {
                "text": sentence,
                "right": matches(expected, value["proposals"]),
                "seconds": value["reader"]["seconds"],
                "reason": None,
            }
        )
    return {"name": name, "digest": digest, "of": len(SAMPLES), "results": results}
