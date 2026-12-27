"""Opt-in spec 116 relay: the API's only route to the host model for document answers.

A sibling of the spec 082 invoice relay that shares nothing with it: its own network, listening
name, switch, pin, options and generation slot. The API stays on internal networks. This process
alone also joins a host-facing network, so it accepts just a manifest read and Butler's own answer
generation request for one pinned local Qwen4 model, rebuilds what it forwards, and never takes an
upstream address from a caller.
"""

import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore

import httpx

from app.local_answer_transport import (
    MAX_LABEL,
    answer_option,
    answer_trial,
    chat_payload,
    pinned_entry,
    strict_json,
)

LISTEN = ("answer-model-relay", 11434)  # resolves to the internal network address only
UPSTREAM = "http://host.docker.internal:11434"
REQUEST_LIMIT = 81920  # the nested JSON of a 32,768 byte transport input can be larger than it
RESPONSE_LIMIT = 32768
MANIFEST_LIMIT = 262144
# The API offers at most 16,384 bytes (metadata included); line numbers add to the text shown.
SOURCES_LIMIT = 32768
# The relay forwards for the one model family the owner pinned for answers, nothing else.
MODEL = r"qwen4:[A-Za-z0-9_.-]{1,30}"
LANGUAGES = frozenset({"en", "fr", "es"})


def permitted_chat(raw, model, trial=None):
    """Rebuild the one allowed generation request from its bounded content, or refuse it."""
    body = strict_json(raw.decode("utf-8", errors="strict"))
    content = strict_json(body["messages"][1]["content"])
    if not isinstance(content, dict) or set(content) != {"question", "language", "sources"}:
        raise ValueError("Unlisted content")
    question, sources = content["question"], content["sources"]
    if (
        not isinstance(question, str)
        or not 2 <= len(question) <= 500
        or content["language"] not in LANGUAGES
        or not isinstance(sources, list)
        or not 1 <= len(sources) <= 8
    ):
        raise ValueError("Unlisted content")
    for item in sources:
        if (
            not isinstance(item, dict)
            or set(item) != {"source", "document", "start_line", "end_line", "text"}
            or not isinstance(item["text"], str)
            or not isinstance(item["document"], str)
            or len(item["document"]) > MAX_LABEL
            or any(type(item[key]) is not int for key in ("source", "start_line", "end_line"))
        ):
            raise ValueError("Unlisted content")
    if len(json.dumps(sources, ensure_ascii=False).encode()) > SOURCES_LIMIT:
        raise ValueError("Unlisted content")
    expected = chat_payload(model, "answers", question, content["language"], sources, trial)
    if body != expected:
        raise ValueError("Unlisted request")
    return expected


class Relay(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, model, digest, upstream=UPSTREAM, trial=None):
        self.model, self.digest, self.upstream = model, digest, upstream
        # Only the relay's own validated options are ever forwarded, never a caller's.
        self.trial = answer_trial(*(trial or ()))
        self.generation = BoundedSemaphore(1)
        super().__init__(address, Handler)

    def call(self, method, path, limit, deadline, payload=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("Deadline")
        with (
            httpx.Client(
                trust_env=False, follow_redirects=False, headers={"Accept-Encoding": "identity"}
            ) as client,
            client.stream(
                method, self.upstream + path, json=payload, timeout=remaining
            ) as response,
        ):
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise ValueError("Local service unavailable")
            body = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() >= deadline or len(body) + len(chunk) > limit:
                    raise ValueError("Bounded response")
                body.extend(chunk)
            return bytes(body)

    def pinned(self, deadline):
        raw = self.call("GET", "/api/tags", MANIFEST_LIMIT, deadline)
        receipt = strict_json(raw.decode("utf-8", errors="strict"))
        # The host may hold many models; only the pinned one is ever described to the API.
        models = receipt["models"]
        if not isinstance(models, list):
            raise TypeError("Manifest unavailable")
        named = [m for m in models if isinstance(m, dict) and m.get("name") == self.model]
        return pinned_entry({"models": named}, self.model, self.digest)


class Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "butler-answer-relay"
    sys_version = ""

    def log_message(self, format, *args):
        """Nothing a caller sent is ever logged."""

    def reply(self, route, status, body=b"{}", note=""):
        """Answer the caller. One that already gave up is an abandoned call, not a failure here."""
        print(f"answer-relay {route} {status}{note}", flush=True)
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            print(f"answer-relay {route} abandoned{note}", flush=True)
            self.close_connection = True

    def do_GET(self):
        if self.path != "/api/tags":
            return self.reply("refused", 403)
        try:
            entry = self.server.pinned(time.monotonic() + 4)
        except (httpx.HTTPError, UnicodeError, ValueError, TypeError, KeyError, RecursionError):
            return self.reply("tags", 502)
        self.reply("tags", 200, json_bytes({"models": [entry]}))

    def do_POST(self):
        if self.path != "/api/chat":
            return self.reply("refused", 403)
        try:
            length = self.headers.get("Content-Length", "")
            if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,5}", length):
                raise ValueError("Length required")
            if not 1 <= int(length) <= REQUEST_LIMIT:
                raise ValueError("Request limit")
            payload = permitted_chat(
                self.rfile.read(int(length)), self.server.model, self.server.trial
            )
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, IndexError, RecursionError):
            return self.reply("refused", 403)
        if not self.server.generation.acquire(blocking=False):
            return self.reply("chat", 503)
        started = time.monotonic()
        try:
            # Matches the API transport's overall deadline, so an abandoned call is not left running.
            deadline = started + self.server.trial[2]
            self.server.pinned(deadline)
            body = self.server.call("POST", "/api/chat", RESPONSE_LIMIT, deadline, payload)
        except (
            httpx.HTTPError,
            UnicodeError,
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
        ) as e:
            # The kind of failure and the elapsed time, never anything the caller sent: this is what
            # tells a host that did not answer in time from a refusal.
            # A timeout also names its phase: a connect timeout is a host that did not accept the
            # request, a read timeout one that accepted it and did not answer.
            kind = (
                f"timeout {type(e).__name__}"
                if isinstance(e, httpx.TimeoutException)
                else type(e).__name__
            )
            failure = f" {kind} {time.monotonic() - started:.1f}s"
        else:
            failure = None
        finally:
            # Released once, after the upstream call has ended (its client is closed by now) and
            # before any reply, so a caller that sees the answer or the 502 can ask again at once.
            self.server.generation.release()
        if failure is not None:
            return self.reply("chat", 502, note=failure)
        self.reply("chat", 200, body, f" {time.monotonic() - started:.1f}s")


def json_bytes(value):
    return json.dumps(value, separators=(",", ":")).encode()


OPTIONS = (
    ("BUTLER_DOCUMENT_ANSWER_THINK", "think"),
    ("BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS", "seconds"),
    ("BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS", "seconds"),
    ("BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS", "context"),
)


def option(name, kind):
    """One optional environment value: blank is unset; anything not exact is refused."""
    return answer_option(kind, os.environ.get(name))


def main():
    enabled = os.environ.get("BUTLER_DOCUMENT_ANSWERS_ENABLED", "")
    model = os.environ.get("BUTLER_DOCUMENT_ANSWER_MODEL", "")
    digest = os.environ.get("BUTLER_DOCUMENT_ANSWER_DIGEST", "")
    if (
        enabled != "true"
        or not re.fullmatch(MODEL, model)
        or not re.fullmatch(r"[a-f0-9]{64}", digest)
    ):
        sys.exit("The answer model relay requires enabled answers and an exact Qwen4 pin")
    try:
        trial = answer_trial(*(option(name, kind) for name, kind in OPTIONS))
    except ValueError:
        sys.exit("The answer model relay options are invalid")
    with Relay(LISTEN, model, digest, trial=trial) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
