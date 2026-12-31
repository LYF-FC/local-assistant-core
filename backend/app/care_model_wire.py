"""Spec 143: what the API and the childcare model relay say to each other. Standard library only.

The API never sends a prompt, a schema or an option. It sends the parent's text and the local time, and the relay builds
the request to the model. Both sides check what they get.
"""

import http.client
import json
import re
import time
from urllib.parse import urlsplit

RELAY_URL = "http://childcare-model-relay:11434"
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,127}:[A-Za-z0-9_.-]{1,64}")
DIGEST = re.compile(r"[a-f0-9]{64}")
ATTEMPT = re.compile(r"[a-f0-9]{32}")
LOCAL_TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
MAX_TEXT = 1000
MOST_MODELS = 64
MOST_EVENTS = 12
# A parent waits this long at most; then the rules answer. Trying a model may first have to load it.
READ_SECONDS = 25
TRY_SECONDS = 120

TYPES = [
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
TEXT_FIELDS = {"quote": 500, "name": 64}
CLOCK_FIELDS = ("time", "end_time")
CHOICES = {
    "type": TYPES,
    "happened": ["yes", "no", "unsure"],
    "kind": [
        "breast",
        "bottle",
        "solid",
        "wet",
        "dirty",
        "both",
        "dry",
        "bath",
        "nails",
        "skin_care",
        "teeth",
        "hair",
        "vitamin",
        "medicine",
        "other",
    ],
    "unit": ["ml", "mg", "g", "drops", "tablets", "sachets", "C", "F"],
    "meal": ["breakfast", "lunch", "snack", "dinner"],
    "part": ["night", "nap", "waking"],
    "phase": ["started", "ended", "slept"],
    "mood": ["calm", "happy", "fussy", "crying", "tired", "other"],
}


class Unavailable(Exception):
    """``reason`` is one of ``off``, ``none``, ``changed``, ``restored``, ``busy``, ``slow``, ``failed``."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def strict_json(raw: bytes):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("Duplicate field")
            value[key] = item
        return value

    def invalid(value):
        raise ValueError("Invalid number")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid)


def dumps(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def call(base: str, method: str, path: str, payload, limit: int, deadline: float):
    """One plain request to a fixed address: no proxy, no redirect, bounded in size and in time."""
    address = urlsplit(base)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    link = http.client.HTTPConnection(
        address.hostname, address.port or 80, timeout=min(remaining, 5)
    )
    try:
        link.connect()
        link.sock.settimeout(remaining)
        body = None if payload is None else dumps(payload)
        headers = {"Accept-Encoding": "identity", "Content-Type": "application/json"}
        link.request(method, path, body=body, headers=headers)
        response = link.getresponse()
        found = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            if link.sock is not None:
                link.sock.settimeout(remaining)
            part = response.read1(65536)
            if not part:
                break
            found += part
            if len(found) > limit:
                raise ValueError("Bounded response")
        return response.status, strict_json(bytes(found))
    except http.client.HTTPException as error:
        raise ValueError("Invalid response") from error
    finally:
        link.close()


def clean_events(value) -> list[dict]:
    """The model's answer in the one shape that is used further. Anything else is left out or refused."""
    if not isinstance(value, dict) or not isinstance(value.get("events"), list):
        raise TypeError("Invalid answer")
    events = []
    for item in value["events"][:MOST_EVENTS]:
        if not isinstance(item, dict) or item.get("type") not in TYPES:
            continue
        kept = {}
        for key, most in TEXT_FIELDS.items():
            found = item.get(key)
            if isinstance(found, str) and found.strip():
                kept[key] = found.strip()[:most]
        for key, allowed in CHOICES.items():
            if item.get(key) in allowed:
                kept[key] = item[key]
        for key in CLOCK_FIELDS:
            if isinstance(item.get(key), str) and re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d", item[key]
            ):
                kept[key] = item[key]
        if isinstance(item.get("day"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["day"]):
            kept["day"] = item["day"]
        amount = item.get("amount")
        if type(amount) in (int, float) and 0 < amount < 100000:
            kept["amount"] = amount
        minutes = item.get("duration_min")
        if type(minutes) is int and 1 <= minutes <= 1440:
            kept["duration_min"] = minutes
        foods = item.get("foods")
        if isinstance(foods, list):
            foods = [f.strip()[:64] for f in foods if isinstance(f, str) and f.strip()][:12]
            if foods:
                kept["foods"] = foods
        if "quote" in kept:
            events.append(kept)
    return events


# --- a question (spec 144) ---

WANTS = ("last", "first", "count", "total", "list", "usual", "ever")
PERIODS = ("today", "yesterday", "last_night", "7_days", "28_days", "all")


def clean_request(value) -> dict:
    """The model's reading of a question: one of the fixed requests, or ``{}`` when it fits none."""
    if not isinstance(value, dict):
        raise TypeError("Invalid answer")
    if value.get("want") not in WANTS or value.get("type") not in TYPES:
        return {}
    kept = {"want": value["want"], "type": value["type"]}
    if value.get("period") in PERIODS:
        kept["period"] = value["period"]
    if value.get("kind") in CHOICES["kind"] or value.get("kind") in ("night", "nap"):
        kept["kind"] = value["kind"]
    name = value.get("name")
    if isinstance(name, str) and name.strip():
        kept["name"] = name.strip()[:64]
    return kept
