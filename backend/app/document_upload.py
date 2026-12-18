"""Bounded binary PDF upload (spec 112): header checks and the bounded body read.

The browser sends the PDF as the raw request body. Display metadata travels in one encoded header; no
path or directory name is ever read from the request. The body is consumed incrementally and refused as
soon as it exceeds the bound, so an oversized, endless or stalled body costs at most the bound in memory
and the read deadline in time. Nothing is written anywhere until the whole body has arrived and matched.
"""

import asyncio
import base64
import re

from pydantic import ValidationError
from starlette.requests import ClientDisconnect

from app import documents, upload_limits

LENGTH = re.compile(r"[0-9]{1,9}")
SHA256 = re.compile(r"[a-f0-9]{64}")
ENCODED = re.compile(r"[A-Za-z0-9_-]+={0,2}")


class Refused(Exception):
    """A fixed refusal: HTTP status and audit event name. Never carries input."""

    def __init__(self, status: int, event: str):
        super().__init__(event)
        self.status = status
        self.event = event


def metadata(value):
    if not value or len(value) > upload_limits.HEADER_CHARS or not ENCODED.fullmatch(value):
        raise Refused(422, "documents.upload_header")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        return documents.UploadMeta.model_validate_json(raw.decode("utf-8"))
    except (ValueError, UnicodeError, ValidationError):
        raise Refused(422, "documents.upload_header") from None


def inspect(request):
    """(declared length, metadata, expected SHA-256) from the headers alone; nothing is read."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/pdf":
        raise Refused(415, "documents.upload_type")
    length = request.headers.get("content-length", "")
    if not LENGTH.fullmatch(length):
        raise Refused(411, "documents.upload_length_required")
    declared = int(length)
    if declared == 0:
        raise Refused(422, "documents.upload_empty")
    if declared > upload_limits.MAX_PDF_BYTES:
        raise Refused(413, "documents.upload_too_large")
    digest = request.headers.get("x-butler-sha256", "")
    if not SHA256.fullmatch(digest):
        raise Refused(422, "documents.upload_header")
    return declared, metadata(request.headers.get("x-butler-upload")), digest


class Gate:
    """Bodies being read right now in this process. The event loop is single-threaded, so no lock."""

    active = 0

    @classmethod
    def enter(cls):
        if cls.active >= upload_limits.UPLOAD_CONCURRENCY:
            raise Refused(429, "documents.upload_busy")
        cls.active += 1

    @classmethod
    def leave(cls):
        cls.active -= 1


async def read(request, declared):
    """The whole body as bytes, exactly ``declared`` long, or Refused. Holds at most the bound."""
    Gate.enter()
    try:
        buffer = bytearray()
        try:
            async with asyncio.timeout(upload_limits.UPLOAD_SECONDS):
                async for chunk in request.stream():
                    buffer.extend(chunk)
                    if len(buffer) > min(declared, upload_limits.MAX_PDF_BYTES):
                        raise Refused(413, "documents.upload_too_large")
        except ClientDisconnect:
            raise Refused(400, "documents.upload_incomplete") from None
        except TimeoutError:
            raise Refused(408, "documents.upload_timeout") from None
        if len(buffer) != declared:
            raise Refused(400, "documents.upload_incomplete")
        return bytes(buffer)
    finally:
        Gate.leave()
