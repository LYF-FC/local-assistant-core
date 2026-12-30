"""Spec 121 note import: one size bound, kept consistent across proxy, server and client."""

import re
from pathlib import Path

from app import care_docx, care_types

ROOT = Path(__file__).resolve().parents[2]
CAP = 512 * 1024
PROXY_BYTES = 1024 * 1024
CHOICE_LIMIT = 600


def base64_chars(raw: int) -> int:
    return -(-raw // 3) * 4


def caddy_block(name: str) -> str:
    text = (ROOT / "infra/core/Caddyfile").read_text()
    return re.search(name + r" \{([^}]*)\}", text).group(1)


def test_the_proxy_bound_is_scoped_to_exactly_the_import_routes_and_the_general_bound_is_kept():
    text = (ROOT / "infra/core/Caddyfile").read_text()
    block = caddy_block("@care_note_import")
    assert "method POST" in block and "*" not in block
    assert block.split("path")[1].split() == [
        "/api/v1/care/import/preview",
        "/api/v1/care/import/confirm",
        "/api/v1/care/import/reviewed/preview",
        "/api/v1/care/import/reviewed/confirm",
    ]
    # Declared before the general handler, whose 64KB bound is unchanged and still the last of its kind.
    assert text.index("@care_note_import {") < text.index("handle {\n            request_body")
    assert text.count("max_size 64KB") == 1


def test_server_schema_and_proxy_bounds_agree():
    assert care_docx.MAX_FILE_BYTES == CAP
    assert base64_chars(CAP) == 699_052 <= care_types.MAX_BASE64 < base64_chars(CAP) + 4096
    # The file as base64, the envelope and a generous choice budget all fit in the proxy bound.
    envelope = 512
    choices_budget = PROXY_BYTES - base64_chars(CAP) - envelope
    assert (
        choices_budget // CHOICE_LIMIT >= 500
    )  # bytes per choice before the client says "too many"


def test_the_client_bounds_match_the_server_and_the_proxy():
    source = (ROOT / "frontend/src/care-api.ts").read_text()
    note = re.search(r"MAX_NOTE_BYTES = (\d+) \* 1024;", source)
    request = re.search(r"MAX_REQUEST_CHARS = ([\d_]+);", source)
    assert int(note.group(1)) * 1024 == care_docx.MAX_FILE_BYTES
    chars = int(request.group(1).replace("_", ""))
    assert base64_chars(care_docx.MAX_FILE_BYTES) < chars < PROXY_BYTES - 512
