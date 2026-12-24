"""Spec 116: the answers relay is the only host-facing hop for answers and forwards nothing else.

Deterministic and synthetic only. The "host" is a loopback fixture; no installed model is contacted.
"""

import io
import json
import re
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from pydantic import ValidationError

from app import answer_model_relay, local_answer_transport
from app.config import Settings
from app.local_answer_transport import (
    ANSWER_RELAY_URL,
    INVOICE_RELAY_URL,
    answer_trial,
    chat_payload,
    reference,
)

pytestmark = pytest.mark.enable_socket
MODEL, DIGEST = "qwen4:synthetic-q4", "a" * 64
ENTRY = {"name": MODEL, "digest": DIGEST, "size": 1, "details": {"format": "gguf"}}
OTHER = {**ENTRY, "name": "qwen4:other", "digest": "b" * 64}
SOURCES = [
    {
        "source": 1,
        "document": "Facture synthétique",
        "start_line": 2,
        "end_line": 2,
        "text": "TOTAL 123.45 EUR",
    },
    {
        "source": 2,
        "document": "",
        "start_line": 9,
        "end_line": 10,
        "text": "Montant total : 87,60 EUR\nÉchéance",
    },
]
QUESTION = "What is the total of the invoice?"
SELECTION = {"status": "answer", "passages": [{"source": 1, "start_line": 2, "end_line": 2}]}
REPLY = {
    "model": MODEL,
    "done": True,
    "done_reason": "stop",
    "message": {"role": "assistant", "content": json.dumps(SELECTION)},
}
PASSWORD = "synthetic-password-with-enough-length"


@contextmanager
def running(server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@contextmanager
def relayed(models=(ENTRY, OTHER), trial=None, delay=0.0):
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def answer(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # the relay gave up first, which is what the deadline cases exercise

        def do_GET(self):
            seen.append(("GET", self.path, None))
            self.answer({"models": list(models)})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(("POST", self.path, json.loads(raw)))
            time.sleep(delay)
            self.answer(REPLY)

    with running(ThreadingHTTPServer(("127.0.0.1", 0), Upstream)) as upstream:
        relay = answer_model_relay.Relay(("127.0.0.1", 0), MODEL, DIGEST, upstream, trial)
        with running(relay) as url:
            yield url, relay, seen


def send(url, method, path, **options):
    with httpx.Client(trust_env=False) as client:
        return client.request(method, url + path, **options)


def allowed(trial=None, sources=SOURCES, language="en"):
    return chat_payload(MODEL, "answers", QUESTION, language, sources, trial)


def changed(**values):
    return {**allowed(), **values}


def content(**values):
    body = allowed()
    inner = {**json.loads(body["messages"][1]["content"]), **values}
    body["messages"][1]["content"] = json.dumps(inner, ensure_ascii=False)
    return body


# --- the permitted calls ------------------------------------------------------------------------


def test_the_real_transport_completes_through_the_relay_with_only_the_permitted_calls():
    with relayed() as (url, _, seen):
        outcome = local_answer_transport.select_passages(
            QUESTION, "en", SOURCES, url, MODEL, DIGEST, task="answers"
        )
    assert outcome == {"status": "selected", "invoked": True, "selection": SELECTION}
    assert [(method, path) for method, path, _ in seen] == [
        ("GET", "/api/tags"),
        ("GET", "/api/tags"),
        ("POST", "/api/chat"),
        ("GET", "/api/tags"),
    ]
    assert seen[2][2] == allowed(sources=[reference(item, "answers") for item in SOURCES])


@pytest.mark.parametrize("language", ["en", "fr", "es"])
def test_every_answer_language_is_forwarded_and_nothing_else_is_added(language):
    with relayed() as (url, _, seen):
        reply = send(url, "POST", "/api/chat", json=allowed(language=language))
    assert reply.status_code == 200 and reply.json() == REPLY
    assert seen[-1][2] == allowed(language=language)
    assert [method for method, _, _ in seen] == [
        "GET",
        "POST",
    ]  # one manifest check, one generation


def test_options_the_operator_set_are_sent_to_the_host_and_only_those():
    trial = (False, 0, 30)
    with relayed(trial=trial) as (url, relay, seen):
        assert relay.trial == trial
        assert send(url, "POST", "/api/chat", json=allowed(trial)).status_code == 200
        # An API that does not send the same options is refused, never adapted.
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 403
    sent = seen[-1][2]
    assert sent["think"] is False and sent["keep_alive"] == 0 and sent["stream"] is False
    assert sent["options"] == {"temperature": 0, "num_predict": 256, "num_ctx": 16384}
    assert len([entry for entry in seen if entry[0] == "POST"]) == 1


def test_a_request_without_options_is_refused_when_the_relay_has_them():
    with relayed(trial=(False, 0, 30)) as (url, _, seen):
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 403
    assert seen == []


def test_manifest_reply_describes_only_the_pinned_model():
    with relayed() as (url, _, _):
        assert send(url, "GET", "/api/tags").json() == {"models": [ENTRY]}


# --- everything else is refused before the host -------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/version"),
        ("GET", "/api/ps"),
        ("GET", "/api/tags?x=1"),
        ("GET", "/api/chat"),
        ("POST", "/api/pull"),
        ("POST", "/api/generate"),
        ("POST", "/api/embed"),
        ("POST", "/v1/chat/completions"),
        ("POST", "/api/tags"),
        ("DELETE", "/api/delete"),
        ("PUT", "/api/chat"),
    ],
)
def test_every_other_route_is_refused_before_the_host(method, path):
    with relayed() as (url, _, seen):
        assert send(url, method, path).status_code in (403, 501)
    assert seen == []


@pytest.mark.parametrize(
    "body",
    [
        changed(model="qwen4:other"),
        changed(model="synthetic:cloud"),
        changed(stream=True),
        changed(keep_alive=-1),
        changed(keep_alive=1800),
        changed(think=True),
        changed(think=False),
        changed(tools=[]),
        changed(format="json"),
        changed(options={"num_predict": 100000}),
        changed(messages=allowed()["messages"] * 2),
        changed(messages=[{"role": "system", "content": "other"}, allowed()["messages"][1]]),
        changed(messages=[allowed()["messages"][0], {**allowed()["messages"][1], "images": []}]),
        content(sources=[]),
        content(sources=SOURCES * 5),
        content(sources=[{**SOURCES[0], "text": "x" * 32800}]),
        content(sources=[{**SOURCES[0], "document": "x" * 161}]),
        content(sources=[{**SOURCES[0], "document": None}]),
        content(sources=[{k: v for k, v in SOURCES[0].items() if k != "document"}]),
        content(sources=[{**SOURCES[0], "extra": 1}]),
        content(sources=[{**SOURCES[0], "source": "1"}]),
        content(sources=[{**SOURCES[0], "source": True}]),
        content(question="x" * 501),
        content(question="x"),
        content(language="de"),
        content(extra=1),
        chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES),
        {},
        [],
    ],
)
def test_any_other_generation_request_is_refused_before_the_host(body):
    with relayed() as (url, _, seen):
        assert send(url, "POST", "/api/chat", json=body).status_code == 403
    assert seen == []


def test_oversized_and_unsized_requests_are_refused():
    with relayed() as (url, _, seen):
        big = b"x" * (answer_model_relay.REQUEST_LIMIT + 1)
        for options in ({"content": big}, {"content": iter([b"{}"])}):
            try:
                assert send(url, "POST", "/api/chat", **options).status_code == 403
            except httpx.WriteError:
                pass  # refused and closed before the body was read
    assert seen == []


@pytest.mark.parametrize(
    "models",
    [
        (),
        (OTHER,),
        ({**ENTRY, "digest": "c" * 64},),
        ({**ENTRY, "remote_host": "https://example.invalid"},),
        ({**ENTRY, "remote_model": "x"},),
        (ENTRY, ENTRY),
    ],
)
def test_an_unpinned_or_remote_model_is_never_generated(models):
    with relayed(models) as (url, _, seen):
        assert send(url, "GET", "/api/tags").status_code == 502
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 502
    assert all(method == "GET" for method, _, _ in seen)


# --- one generation at a time, bounded time, honest failure -------------------------------------


def test_a_second_generation_is_refused_rather_than_queued():
    with relayed() as (url, relay, seen):
        assert relay.generation.acquire(blocking=False)
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 503
        relay.generation.release()
    assert seen == []


def test_a_generation_past_the_deadline_is_refused_and_frees_the_slot(monkeypatch):
    # A one second deadline is below the validated minimum, so the test shortens only the clock the
    # handler reads and leaves the request check as it is.
    real = answer_model_relay.permitted_chat
    with relayed(delay=2.0) as (url, relay, seen):
        monkeypatch.setattr(
            answer_model_relay, "permitted_chat", lambda raw, model, trial=None: real(raw, model)
        )
        relay.trial = (None, 0, 1)
        assert send(url, "POST", "/api/chat", json=allowed(), timeout=8).status_code == 502
        assert relay.generation.acquire(blocking=False), "the slot must not stay held"
        relay.generation.release()
    assert [entry[0] for entry in seen] == ["GET", "POST"]


def slot_at_reply(monkeypatch, relay):
    """Record, for each chat reply, whether the slot was already free when the caller was answered."""
    free, real_reply = [], answer_model_relay.Handler.reply

    def reply(self, route, status, *args, **kwargs):
        if route == "chat":
            got = relay.generation.acquire(blocking=False)
            if got:
                relay.generation.release()
            free.append((status, got))
        return real_reply(self, route, status, *args, **kwargs)

    monkeypatch.setattr(answer_model_relay.Handler, "reply", reply)
    return free


def test_the_slot_is_free_before_the_caller_is_answered_on_success_and_timeout(monkeypatch):
    # Ordering rule: the slot is released once, after the upstream call has ended and before any
    # reply, so a caller that has seen the answer or the 502 can always ask again at once.
    real = answer_model_relay.permitted_chat
    monkeypatch.setattr(
        answer_model_relay, "permitted_chat", lambda raw, model, trial=None: real(raw, model)
    )
    with relayed(delay=1.5) as (url, relay, seen):
        free = slot_at_reply(monkeypatch, relay)
        relay.trial = (None, 0, 1)
        assert send(url, "POST", "/api/chat", json=allowed(), timeout=8).status_code == 502
        relay.trial = (None, 0, 5)
        # Next request after the timeout is served, not refused with 503.
        assert send(url, "POST", "/api/chat", json=allowed(), timeout=8).status_code == 200
        assert relay.generation.acquire(blocking=False)
        relay.generation.release()
    assert free == [(502, True), (200, True)]
    assert [entry[0] for entry in seen] == ["GET", "POST", "GET", "POST"]


def test_the_slot_stays_held_while_the_host_is_still_generating(monkeypatch):
    with relayed(delay=1.0) as (url, relay, seen):
        free = slot_at_reply(monkeypatch, relay)
        first = []
        caller = Thread(
            target=lambda: first.append(send(url, "POST", "/api/chat", json=allowed(), timeout=8))
        )
        caller.start()
        deadline = time.monotonic() + 5
        while not any(entry[0] == "POST" for entry in seen) and time.monotonic() < deadline:
            time.sleep(0.01)
        # The host holds the request: a second generation is refused, and the slot is not released.
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 503
        caller.join()
        assert first[0].status_code == 200
    assert free == [(503, False), (200, True)]


def test_an_abandoned_caller_still_releases_the_slot_exactly_once(monkeypatch):
    real_reply = answer_model_relay.Handler.reply

    def gone(self, route, status, *args, **kwargs):
        self.wfile = io.BytesIO()
        self.wfile.write = lambda body: (_ for _ in ()).throw(BrokenPipeError(32, "Broken pipe"))
        return real_reply(self, route, status, *args, **kwargs)

    with relayed() as (url, relay, _):
        monkeypatch.setattr(answer_model_relay.Handler, "reply", gone)
        try:
            send(url, "POST", "/api/chat", json=allowed(), timeout=5)
        except httpx.HTTPError:
            pass  # the caller saw a dropped connection, which is the abandoned case
        monkeypatch.undo()
        assert relay.generation.acquire(blocking=False), "the slot must be free"
        # A second release would raise ValueError on a bounded semaphore: it was released once.
        relay.generation.release()
        with pytest.raises(ValueError):
            relay.generation.release()


def test_a_host_that_does_not_answer_in_time_is_logged_as_a_timeout_with_its_elapsed_time(
    monkeypatch, capsys
):
    real = answer_model_relay.permitted_chat
    with relayed(delay=2.0) as (url, relay, _):
        monkeypatch.setattr(
            answer_model_relay, "permitted_chat", lambda raw, model, trial=None: real(raw, model)
        )
        relay.trial = (None, 0, 1)
        assert send(url, "POST", "/api/chat", json=allowed(), timeout=8).status_code == 502
    lines = [line for line in capsys.readouterr().out.splitlines() if "chat" in line]
    assert len(lines) == 1 and re.fullmatch(
        r"answer-relay chat 502 timeout ReadTimeout [01]\.\ds", lines[0]
    ), lines
    assert QUESTION not in lines[0] and "123.45" not in lines[0]


def test_a_caller_that_already_gave_up_is_logged_as_abandoned_and_raises_nothing(capsys):
    class Gone:
        def write(self, body):
            raise BrokenPipeError(32, "Broken pipe")

    handler = object.__new__(answer_model_relay.Handler)
    handler.wfile, handler.close_connection = Gone(), False
    handler.send_response = handler.send_header = lambda *args: None
    handler.end_headers = lambda: None
    handler.reply("chat", 502, note=" timeout 30.0s")
    assert handler.close_connection is True
    assert capsys.readouterr().out.splitlines() == [
        "answer-relay chat 502 timeout 30.0s",
        "answer-relay chat abandoned timeout 30.0s",
    ]


def test_the_relay_has_no_slot_or_state_in_common_with_the_invoice_relay():
    from app import invoice_model_relay

    with relayed() as (_, answer, _):
        invoice = invoice_model_relay.Relay(("127.0.0.1", 0), MODEL, DIGEST)
        try:
            assert answer.generation is not invoice.generation
            assert answer_model_relay.LISTEN != invoice_model_relay.LISTEN
            assert (
                answer_model_relay.Handler.server_version
                != invoice_model_relay.Handler.server_version
            )
        finally:
            invoice.server_close()


# --- the relay will not start unpinned ----------------------------------------------------------

FULL = {
    "BUTLER_DOCUMENT_ANSWERS_ENABLED": "true",
    "BUTLER_DOCUMENT_ANSWER_MODEL": MODEL,
    "BUTLER_DOCUMENT_ANSWER_DIGEST": DIGEST,
}
NAMES = (
    *FULL,
    "BUTLER_DOCUMENT_ANSWER_THINK",
    "BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS",
    "BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS",
    "BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS",
)


def start(monkeypatch, **environment):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    seen = []

    class Stub:
        def __init__(self, address, model, digest, trial=None):
            seen.append({"address": address, "model": model, "digest": digest, "trial": trial})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def serve_forever(self):
            pass

    monkeypatch.setattr(answer_model_relay, "Relay", Stub)
    answer_model_relay.main()
    return seen


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"BUTLER_DOCUMENT_ANSWERS_ENABLED": "false"},
        {"BUTLER_DOCUMENT_ANSWERS_ENABLED": "TRUE"},
        {"BUTLER_DOCUMENT_ANSWER_DIGEST": ""},
        {"BUTLER_DOCUMENT_ANSWER_DIGEST": "A" * 64},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": ""},
        # Only the owner's Qwen4 family may ever be generated through this relay.
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "synthetic:1b"},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "llama3:8b"},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "qwen3:8b"},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "evil/qwen4:1b"},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "qwen4:"},
        {"BUTLER_DOCUMENT_ANSWER_MODEL": "qwen4:1b-cloud\n"},
        {"BUTLER_DOCUMENT_ANSWER_THINK": "true"},
        {"BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS": "1801"},
        {"BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS": "46"},
        {"BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS": "11"},
        {"BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS": "1e1"},
        {"BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "32768"},
        {"BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "131072"},
        {"BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "6553"},
        {"BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "65536.0"},
        {"BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS": "+65536"},
    ],
)
def test_the_relay_will_not_start_without_enabled_pinned_qwen4_answers(monkeypatch, environment):
    values = {**FULL, **environment} if environment else {}
    with pytest.raises(SystemExit):
        start(monkeypatch, **values)


def test_the_relay_starts_on_the_internal_name_with_the_exact_pin_and_options(monkeypatch):
    seen = start(
        monkeypatch,
        **FULL,
        BUTLER_DOCUMENT_ANSWER_THINK="false",
        BUTLER_DOCUMENT_ANSWER_KEEP_ALIVE_SECONDS="0",
        BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS="30",
    )
    assert seen == [
        {
            "address": ("answer-model-relay", 11434),
            "model": MODEL,
            "digest": DIGEST,
            "trial": (False, 0, 30),
        }
    ]
    assert start(monkeypatch, **FULL)[0]["trial"] == (None, 0, 12)
    assert start(monkeypatch, **FULL, BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS="45")[0]["trial"] == (
        None,
        0,
        45,
    )


# --- who may address the relay ------------------------------------------------------------------


def test_only_the_answers_profile_accepts_the_relay_address():
    accepted = Settings(postgres_password=PASSWORD, document_answer_url=ANSWER_RELAY_URL)
    assert accepted.document_answer_url == ANSWER_RELAY_URL
    assert Settings(postgres_password=PASSWORD).document_answer_url == ""
    for values in (
        {"ollama_url": ANSWER_RELAY_URL},
        {"invoice_draft_url": ANSWER_RELAY_URL},
        {"document_answer_url": INVOICE_RELAY_URL},
        {"document_answer_url": "http://answer-model-relay:80"},
        {"document_answer_url": "https://answer-model-relay:11434"},
        {"document_answer_url": ANSWER_RELAY_URL + "/api"},
        {"document_answer_url": "http://user@answer-model-relay:11434"},
        {"document_answer_url": "http://example.invalid:11434"},
    ):
        with pytest.raises(ValidationError):
            Settings(postgres_password=PASSWORD, **values)


@pytest.mark.parametrize(
    ("task", "endpoint", "reached"),
    [
        ("answers", ANSWER_RELAY_URL, True),
        ("invoice", ANSWER_RELAY_URL, False),
        ("answers", INVOICE_RELAY_URL, False),
        ("invoice", INVOICE_RELAY_URL, True),
        ("answers", "http://answer-model-relay:80", False),
        ("answers", "http://example.invalid:11434", False),
        ("other", ANSWER_RELAY_URL, False),
    ],
)
def test_each_relay_is_addressable_by_its_own_task_only(monkeypatch, task, endpoint, reached):
    calls = []

    def select(*arguments):
        calls.append(arguments)
        return {"status": "unavailable", "invoked": False, "selection": None}

    body = {
        "endpoint": endpoint,
        "model": MODEL,
        "digest": DIGEST,
        "question": "q",
        "language": "en",
        "sources": SOURCES,
        "task": task,
    }
    stdin = type("In", (), {"buffer": io.BytesIO(json.dumps(body).encode())})
    monkeypatch.setattr(local_answer_transport, "select_passages", select)
    monkeypatch.setattr(local_answer_transport.sys, "stdin", stdin)
    local_answer_transport.main()
    assert bool(calls) is reached


def test_the_answer_options_have_their_own_bounds():
    assert answer_trial() == (None, 0, 12)
    assert answer_trial(False, 1800, 45) == (False, 1800, 45)
    for trial in ((True, 0, 12), (None, 1801, 12), (None, 0, 46), (None, 0, 11), (0, 0, 12)):
        with pytest.raises(ValueError):
            answer_trial(*trial)
        with pytest.raises(ValueError):
            answer_model_relay.Relay(("127.0.0.1", 0), MODEL, DIGEST, trial=trial)


# --- spec 116 t_98880518: the explicit, bounded context --------------------------------------------


def test_the_relay_starts_with_the_exact_context_and_without_it_keeps_the_default(monkeypatch):
    seen = start(monkeypatch, **FULL, BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS="65536")
    assert seen[0]["trial"] == (None, 0, 12, 65536)
    seen = start(
        monkeypatch,
        **FULL,
        BUTLER_DOCUMENT_ANSWER_THINK="false",
        BUTLER_DOCUMENT_ANSWER_DEADLINE_SECONDS="45",
        BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS="16384",
    )
    assert seen[0]["trial"] == (False, 0, 45, 16384)
    # Blank (an unset Compose variable) is unset: three elements, 16384.
    assert start(monkeypatch, **FULL, BUTLER_DOCUMENT_ANSWER_CONTEXT_TOKENS="")[0]["trial"] == (
        None,
        0,
        12,
    )


def test_the_relay_forwards_the_selected_context_and_refuses_every_other():
    trial = (False, 0, 45, 65536)
    with relayed(trial=trial) as (url, relay, seen):
        assert relay.trial == trial
        assert send(url, "POST", "/api/chat", json=allowed(trial)).status_code == 200
        # A request at the default context, at another size, or with extra options is refused.
        assert send(url, "POST", "/api/chat", json=allowed((False, 0, 45))).status_code == 403
        wrong = allowed(trial)
        wrong["options"] = {**wrong["options"], "num_ctx": 32768}
        assert send(url, "POST", "/api/chat", json=wrong).status_code == 403
        wrong["options"] = {**allowed(trial)["options"], "num_predict": 4096}
        assert send(url, "POST", "/api/chat", json=wrong).status_code == 403
    posts = [entry for entry in seen if entry[0] == "POST"]
    assert len(posts) == 1 and posts[0][2]["options"] == {
        "temperature": 0,
        "num_predict": 256,
        "num_ctx": 65536,
    }
    assert posts[0][2]["model"] == MODEL


def test_a_relay_at_the_default_refuses_a_wider_context_request():
    with relayed(trial=(False, 0, 45)) as (url, _, seen):
        assert (
            send(url, "POST", "/api/chat", json=allowed((False, 0, 45, 65536))).status_code == 403
        )
    assert seen == []
