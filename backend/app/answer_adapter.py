"""Default-disabled local selector with a hard process deadline and no inherited secrets."""

import json
import subprocess  # nosec B404
import sys
from pathlib import Path
from threading import BoundedSemaphore

from app.config import settings
from app.local_answer_transport import (
    DEFAULT_DEADLINE,
    MAX_INPUT,
    answer_trial,
    invoice_trial,
    strict_json,
)

_slots = BoundedSemaphore(1)


def answer_options():
    """The validated spec 116 answer options, or None when the operator set none of them.

    None keeps the answers task exactly as it was: nothing is added to the request or to what the
    child receives, and every call keeps its 4 second limit.
    """
    values = (
        settings.document_answer_think,
        settings.document_answer_keep_alive_seconds,
        settings.document_answer_deadline_seconds,
        settings.document_answer_context_tokens,
    )
    return None if all(value is None for value in values) else answer_trial(*values)


def configuration():
    """Enabled, endpoint, model, digest and the validated answer options (None when unset)."""
    return (
        settings.document_answers_enabled,
        settings.document_answer_url or settings.ollama_url,
        settings.document_answer_model,
        settings.document_answer_digest,
        answer_options(),
    )


def invoice_configuration():
    """Enabled, endpoint, model, digest and the validated spec 113 options (think, keep-alive, deadline)."""
    return (
        settings.invoice_drafts_enabled,
        settings.invoice_draft_url,
        settings.invoice_draft_model,
        settings.invoice_draft_digest,
        invoice_trial(
            settings.invoice_draft_think,
            settings.invoice_draft_keep_alive_seconds,
            settings.invoice_draft_deadline_seconds,
        ),
    )


def select_passages(question, language, sources):
    return _select(configuration(), "answers", question, language, sources)


def select_invoice_lines(question, sources):
    return _select(invoice_configuration(), "invoice", question, "en", sources)


def label(item):
    document = item.get("document")
    return str(document.get("title") or "") if isinstance(document, dict) else ""


def _select(profile, task, question, language, sources):
    """Both profiles share one slot: at most one local transport per API process, never queued."""
    outcome = {"status": "unavailable", "invoked": False, "selection": None}
    enabled, endpoint, model, digest, *rest = profile
    trial = rest[0] if rest else None
    seconds = trial[2] if trial else DEFAULT_DEADLINE
    if not enabled or not model or not digest or not _slots.acquire(blocking=False):
        return outcome
    try:
        references = [
            {
                **{key: item[key] for key in ("source", "start_line", "end_line", "text")},
                # Only an answer names the document each part comes from (its title, as data).
                **({"document": label(item)} if task == "answers" else {}),
            }
            for item in sources
        ]
        body = json.dumps(
            {
                "endpoint": endpoint,
                "model": model,
                "digest": digest,
                "question": question,
                "language": language,
                "sources": references,
                "task": task,
                **({"trial": list(trial)} if trial else {}),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        if len(body) > MAX_INPUT:
            return outcome
        # Fixed interpreter/module; question and evidence travel only on stdin.
        with subprocess.Popen(  # nosec B603
            [sys.executable, "-m", "app.local_answer_transport"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
            cwd=Path(__file__).resolve().parents[1],
            env={"PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"},
        ) as child:
            timed_out = False
            try:
                output, _ = child.communicate(input=body, timeout=seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                child.kill()
                output, _ = child.communicate()
            invoked = output.startswith(b"D\n")
            outcome["invoked"] = invoked
            if timed_out or child.returncode or len(output) > 65539:
                return outcome
            value = strict_json(output[2:] if invoked else output)
            if (
                not isinstance(value, dict)
                or set(value) != {"status", "invoked", "selection"}
                or value["invoked"] is not invoked
                or value["status"] not in {"selected", "unavailable"}
            ):
                return outcome
            return value
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        return outcome
    finally:
        _slots.release()
