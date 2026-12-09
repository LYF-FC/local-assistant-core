"""Shared request fields and the readable Markdown rendering for history exports (spec 089).

Rendering happens only after the authorized, audited JSON page has been committed; it adds no data
and no authority.
"""

import json
from typing import Literal

from fastapi.responses import Response
from pydantic import BaseModel, field_validator


class Acknowledged(BaseModel):
    acknowledge_copy_limits: Literal[True]
    format: Literal["json", "markdown"] = "json"

    @field_validator("acknowledge_copy_limits", mode="before")
    @classmethod
    def explicit_boolean(cls, value):
        if value is not True:
            raise ValueError("Explicit acknowledgement required")
        return value


def fields(value, prefix=""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from fields(child, f"{prefix}.{key}" if prefix else key)
    else:
        yield prefix, value


def literal(value):
    """A stored value as one inert inline code span: it cannot add headings, links or HTML."""
    if value is None:
        return "not recorded"
    shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return "`" + " ".join(shown.replace("`", "'").splitlines()) + "`"


def markdown(title, payload):
    lines = [
        f"# {title} — unmanaged copy",
        "",
        "Recorded history, not execution authority. Butler cannot revoke or erase this copy.",
        "This is one bounded page; a recorded next cursor means more records exist.",
        "",
    ]
    lines += [f"- {key}: {literal(value)}" for key, value in payload.items() if key != "items"]
    for number, item in enumerate(payload["items"], 1):
        lines += ["", f"## Entry {number}", ""]
        lines += [f"- {key}: {literal(value)}" for key, value in fields(item)]
    if not payload["items"]:
        lines += ["", "No records on this page."]
    return "\n".join(lines) + "\n"


def download(response, format, name, title):
    """Attach the versioned filename to a successful export; denials pass through unchanged."""
    if response.status_code != 200:
        return response
    if format == "json":
        response.headers["Content-Disposition"] = f'attachment; filename="{name}.json"'
        return response
    return Response(
        markdown(title, json.loads(response.body)),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{name}.md"'},
    )
