"""The relay is the only host-facing hop: it must forward the pinned invoice calls and nothing else."""

import io
import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from pydantic import ValidationError

from app import invoice_model_relay, local_answer_transport
from app.config import Settings
from app.local_answer_transport import INVOICE_RELAY_URL, chat_payload

pytestmark = pytest.mark.enable_socket
MODEL, DIGEST = "synthetic:1b", "a" * 64
ENTRY = {"name": MODEL, "digest": DIGEST, "size": 1, "details": {"format": "gguf"}}
OTHER = {**ENTRY, "name": "other:1b", "digest": "b" * 64}
SOURCES = [{"source": 5, "start_line": 2, "end_line": 2, "text": "Total: 1.00"}]
SELECTION = {"status": "answer", "passages": [{"source": 5, "start_line": 2, "end_line": 2}]}
REPLY = {
    "model": MODEL,
    "done": True,
    "done_reason": "stop",
    "message": {"role": "assistant", "content": json.dumps(SELECTION)},
}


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
def relayed(models=(ENTRY, OTHER)):
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def answer(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(("GET", self.path, None))
            self.answer({"models": list(models)})

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(("POST", self.path, json.loads(raw)))
            self.answer(REPLY)

    with running(ThreadingHTTPServer(("127.0.0.1", 0), Upstream)) as upstream:
        relay = invoice_model_relay.Relay(("127.0.0.1", 0), MODEL, DIGEST, upstream)
        with running(relay) as url:
            yield url, relay, seen


def send(url, method, path, **options):
    with httpx.Client(trust_env=False) as client:
        return client.request(method, url + path, **options)


def allowed():
    return chat_payload(MODEL, "invoice", "What is the invoice total?", "en", SOURCES)


def test_the_real_transport_completes_through_the_relay_with_only_the_permitted_calls():
    with relayed() as (url, _, seen):
        outcome = local_answer_transport.select_passages(
            "What is the invoice total?", "en", SOURCES, url, MODEL, DIGEST, task="invoice"
        )
    assert outcome == {"status": "selected", "invoked": True, "selection": SELECTION}
    assert [(method, path) for method, path, _ in seen] == [
        ("GET", "/api/tags"),
        ("GET", "/api/tags"),
        ("POST", "/api/chat"),
        ("GET", "/api/tags"),
    ]
    assert seen[2][2] == allowed()


def test_manifest_reply_describes_only_the_pinned_model():
    with relayed() as (url, _, _):
        assert send(url, "GET", "/api/tags").json() == {"models": [ENTRY]}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/version"),
        ("GET", "/api/ps"),
        ("GET", "/api/tags?x=1"),
        ("GET", "/api/chat"),
        ("POST", "/api/pull"),
        ("POST", "/api/generate"),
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


def changed(**values):
    return {**allowed(), **values}


def content(**values):
    body = allowed()
    inner = {**json.loads(body["messages"][1]["content"]), **values}
    body["messages"][1]["content"] = json.dumps(inner)
    return body


@pytest.mark.parametrize(
    "body",
    [
        changed(model="other:1b"),
        changed(model="synthetic:cloud"),
        changed(stream=True),
        changed(keep_alive=-1),
        changed(tools=[]),
        changed(format="json"),
        changed(options={"num_predict": 100000}),
        changed(messages=allowed()["messages"] * 2),
        changed(messages=[{"role": "system", "content": "other"}, allowed()["messages"][1]]),
        changed(messages=[allowed()["messages"][0], {**allowed()["messages"][1], "images": []}]),
        content(sources=[]),
        content(sources=SOURCES * 7),
        content(sources=[{**SOURCES[0], "text": "x" * 257}]),
        content(question="x" * 513),
        content(language="de"),
        content(extra=1),
        chat_payload(MODEL, "answers", "q", "en", SOURCES),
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
        big = b"x" * (invoice_model_relay.REQUEST_LIMIT + 1)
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


def test_a_second_generation_is_refused_rather_than_queued():
    with relayed() as (url, relay, seen):
        assert relay.generation.acquire(blocking=False)
        assert send(url, "POST", "/api/chat", json=allowed()).status_code == 503
        relay.generation.release()
    assert seen == []


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"BUTLER_INVOICE_DRAFTS_ENABLED": "false"},
        {"BUTLER_INVOICE_DRAFT_DIGEST": ""},
        {"BUTLER_INVOICE_DRAFT_MODEL": ""},
    ],
)
def test_the_relay_will_not_start_without_enabled_pinned_drafting(monkeypatch, environment):
    full = {
        "BUTLER_INVOICE_DRAFTS_ENABLED": "true",
        "BUTLER_INVOICE_DRAFT_MODEL": MODEL,
        "BUTLER_INVOICE_DRAFT_DIGEST": DIGEST,
    }
    for name in full:
        monkeypatch.delenv(name, raising=False)
    for name, value in ({**full, **environment} if environment else {}).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(invoice_model_relay, "Relay", lambda *a, **k: pytest.fail("started"))
    with pytest.raises(SystemExit):
        invoice_model_relay.main()


def test_only_the_invoice_profile_accepts_the_relay_address():
    password = "synthetic-password-with-enough-length"
    accepted = Settings(postgres_password=password, invoice_draft_url=INVOICE_RELAY_URL)
    assert accepted.invoice_draft_url == INVOICE_RELAY_URL
    for values in (
        {"ollama_url": INVOICE_RELAY_URL},
        {"invoice_draft_url": "http://invoice-model-relay:80"},
        {"invoice_draft_url": "https://invoice-model-relay:11434"},
        {"invoice_draft_url": INVOICE_RELAY_URL + "/api"},
        {"invoice_draft_url": "http://example.invalid:11434"},
    ):
        with pytest.raises(ValidationError):
            Settings(postgres_password=password, **values)


@pytest.mark.parametrize(
    ("task", "endpoint", "reached"),
    [
        ("invoice", INVOICE_RELAY_URL, True),
        ("answers", INVOICE_RELAY_URL, False),
        ("invoice", "http://invoice-model-relay:80", False),
        ("invoice", "http://example.invalid:11434", False),
    ],
)
def test_only_the_invoice_transport_may_address_the_relay(monkeypatch, task, endpoint, reached):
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
