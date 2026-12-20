"""Spec 113: opt-in invoice-only think/keep-alive/deadline options, aligned across every hop.

Deterministic and synthetic only. Nothing here contacts an installed model.
"""

import io
import json
import time

import httpx
import pytest
from pydantic import ValidationError
from test_invoice_model_relay import (
    DIGEST,
    ENTRY,
    MODEL,
    OTHER,
    REPLY,
    SELECTION,
    SOURCES,
    relayed,
    send,
)

from app import answer_adapter, invoice_draft, invoice_model_relay, local_answer_transport
from app.config import Settings, settings
from app.local_answer_transport import chat_payload, invoice_trial

pytestmark = pytest.mark.enable_socket
PASSWORD = "synthetic-password-with-enough-length"
TRIAL = (False, 1800, 45)
QUESTION = "What is the invoice total?"


def trial_payload(trial=TRIAL):
    return chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES, trial)


# --- defaults -----------------------------------------------------------------------------------


def test_unset_options_keep_the_spec_082_request_exactly():
    assert invoice_trial() == (None, 0, 12)
    payload = chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES)
    assert payload["keep_alive"] == 0 and "think" not in payload
    assert payload == chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES, (None, None, None))
    assert payload["options"] == {"temperature": 0, "num_predict": 256, "num_ctx": 16384}


def test_settings_default_to_unset_and_treat_blank_compose_values_as_unset():
    unset = Settings(postgres_password=PASSWORD)
    assert (
        unset.invoice_draft_think,
        unset.invoice_draft_keep_alive_seconds,
        unset.invoice_draft_deadline_seconds,
    ) == (None, None, None)
    blank = Settings(
        postgres_password=PASSWORD,
        invoice_draft_think="",
        invoice_draft_keep_alive_seconds="",
        invoice_draft_deadline_seconds=" ",
    )
    assert blank.invoice_draft_think is None and blank.invoice_draft_deadline_seconds is None


def test_adapter_configuration_defaults_to_the_shared_twelve_seconds(monkeypatch):
    assert answer_adapter.invoice_configuration()[4] == (None, 0, 12)
    monkeypatch.setattr(settings, "invoice_draft_think", False)
    monkeypatch.setattr(settings, "invoice_draft_keep_alive_seconds", 1800)
    monkeypatch.setattr(settings, "invoice_draft_deadline_seconds", 45)
    assert answer_adapter.invoice_configuration()[4] == TRIAL


# --- invalid configuration ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "trial",
    [
        (True, 0, 12),
        (0, 0, 12),
        ("false", 0, 12),
        (None, -1, 12),
        (None, 1801, 12),
        (None, True, 12),
        (None, "5", 12),
        (None, 1.5, 12),
        (None, 0, 11),
        (None, 0, 46),
        (None, 0, 0),
        (None, 0, True),
        (None, 0, 12.0),
    ],
)
def test_invalid_options_are_refused_everywhere(trial):
    with pytest.raises(ValueError):
        invoice_trial(*trial)
    with pytest.raises(ValueError):
        chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES, trial)
    with pytest.raises(ValueError):
        invoice_model_relay.Relay(("127.0.0.1", 0), MODEL, DIGEST, trial=trial)


@pytest.mark.parametrize(
    "values",
    [
        {"invoice_draft_think": "true"},
        {"invoice_draft_think": "maybe"},
        {"invoice_draft_keep_alive_seconds": 1801},
        {"invoice_draft_keep_alive_seconds": -1},
        {"invoice_draft_keep_alive_seconds": "forever"},
        {"invoice_draft_deadline_seconds": 46},
        {"invoice_draft_deadline_seconds": 11},
    ],
)
def test_settings_refuse_out_of_bounds_options(values):
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, **values)


# Forms pydantic's lax parsing would take but the documented contract (and the relay) refuse.
LAX_THINK = ("0", "no", "off", "False", "FALSE", "f", "n", 0, "true", True, "1")
LAX_SECONDS = ("12.0", "1e1", "+15", "1_5", "1 5", "0x10", "١٥", "15s", 15.0, True, 12345)


@pytest.mark.parametrize("value", LAX_THINK)
def test_api_and_relay_refuse_the_same_think_forms(value, monkeypatch):
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, invoice_draft_think=value)
    if isinstance(value, str):
        with pytest.raises(SystemExit):
            start_relay(monkeypatch, BUTLER_INVOICE_DRAFT_THINK=value)


@pytest.mark.parametrize("value", LAX_SECONDS)
@pytest.mark.parametrize("name", ["keep_alive_seconds", "deadline_seconds"])
def test_api_and_relay_refuse_the_same_seconds_forms(name, value, monkeypatch):
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, **{f"invoice_draft_{name}": value})
    if isinstance(value, str):
        with pytest.raises(SystemExit):
            start_relay(monkeypatch, **{f"BUTLER_INVOICE_DRAFT_{name.upper()}": value})


def test_api_and_relay_accept_the_same_padded_forms(monkeypatch):
    # Surrounding whitespace and leading zeros are tolerated identically by both.
    accepted = Settings(
        postgres_password=PASSWORD,
        invoice_draft_think=" false ",
        invoice_draft_keep_alive_seconds=" 0030 ",
        invoice_draft_deadline_seconds="012",
    )
    seen = start_relay(
        monkeypatch,
        BUTLER_INVOICE_DRAFT_THINK=" false ",
        BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS=" 0030 ",
        BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS="012",
    )
    assert (False, 30, 12) == seen[0]["trial"]
    assert (
        accepted.invoice_draft_think,
        accepted.invoice_draft_keep_alive_seconds,
        accepted.invoice_draft_deadline_seconds,
    ) == (False, 30, 12)


def test_settings_accept_the_bounded_trial_from_environment_strings():
    accepted = Settings(
        postgres_password=PASSWORD,
        invoice_draft_think="false",
        invoice_draft_keep_alive_seconds="1800",
        invoice_draft_deadline_seconds="45",
    )
    assert (
        accepted.invoice_draft_think,
        accepted.invoice_draft_keep_alive_seconds,
        accepted.invoice_draft_deadline_seconds,
    ) == TRIAL


def test_the_invoice_maxima_do_not_carry_over_to_document_answers():
    # Spec 116 gave answers their own options and their own bounds. They were 30 seconds for answers
    # and 45 for invoices; the follow-up for t_cc25169d raised the answers ceiling to 45 as an
    # opt-in, so the two tables now hold equal values. They remain separate entries: neither task
    # can exceed 45 and an unknown task has no options.
    assert local_answer_transport.TRIAL_BOUNDS["invoice"] == (1800, 45)
    assert local_answer_transport.TRIAL_BOUNDS["answers"] == (1800, 45)
    beyond = (False, 1800, 46)
    for task in ("invoice", "answers"):
        with pytest.raises(ValueError):
            chat_payload(MODEL, task, "q", "en", SOURCES, beyond)
    outcome = local_answer_transport.select_passages(
        "q", "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=beyond
    )
    assert outcome == {"status": "unavailable", "invoked": False, "selection": None}
    with pytest.raises(ValueError):
        local_answer_transport.task_trial("other", False, 0, 12)


# --- request shape ------------------------------------------------------------------------------


def test_trial_request_changes_only_the_three_options():
    default = chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES)
    payload = trial_payload()
    assert payload["think"] is False and payload["keep_alive"] == 1800
    assert {k: v for k, v in payload.items() if k not in ("think", "keep_alive")} == {
        k: v for k, v in default.items() if k not in ("think", "keep_alive")
    }
    assert payload["options"] == {"temperature": 0, "num_predict": 256, "num_ctx": 16384}
    assert payload["stream"] is False and "tools" not in payload


# --- application, child adapter, transport ------------------------------------------------------


class Child:
    returncode = 0

    def __init__(self, record):
        self.record = record

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def kill(self):
        pass

    def communicate(self, input=None, timeout=None):
        self.record.update(body=json.loads(input), timeout=timeout)
        outcome = {"status": "unavailable", "invoked": False, "selection": None}
        return json.dumps(outcome).encode(), None


def run_adapter(monkeypatch, profile, task="invoice"):
    record = {}
    monkeypatch.setattr(answer_adapter.subprocess, "Popen", lambda *a, **k: Child(record))
    answer_adapter._select(profile, task, "q", "en", [{**SOURCES[0]}])
    return record


@pytest.mark.parametrize(
    ("trial", "limit"), [((None, 0, 12), 12), (TRIAL, 45), ((False, 30, 20), 20)]
)
def test_the_parent_kill_deadline_follows_the_validated_invoice_deadline(monkeypatch, trial, limit):
    profile = (True, "http://127.0.0.1:11435", MODEL, DIGEST, trial)
    record = run_adapter(monkeypatch, profile)
    assert record["timeout"] == limit and record["body"]["trial"] == list(trial)


def test_document_answers_never_carry_or_gain_the_invoice_options(monkeypatch):
    profile = (True, "http://127.0.0.1:11435", MODEL, DIGEST)
    record = run_adapter(monkeypatch, profile, "answers")
    assert record["timeout"] == 12 and "trial" not in record["body"]


def child_main(monkeypatch, **extra):
    calls = []

    def select(*arguments):
        calls.append(arguments)
        return {"status": "unavailable", "invoked": False, "selection": None}

    body = {
        "endpoint": local_answer_transport.INVOICE_RELAY_URL,
        "model": MODEL,
        "digest": DIGEST,
        "question": "q",
        "language": "en",
        "sources": SOURCES,
        "task": "invoice",
        **extra,
    }
    stdin = type("In", (), {"buffer": io.BytesIO(json.dumps(body).encode())})
    monkeypatch.setattr(local_answer_transport, "select_passages", select)
    monkeypatch.setattr(local_answer_transport.sys, "stdin", stdin)
    local_answer_transport.main()
    return calls


def test_the_child_passes_a_valid_trial_and_refuses_any_other(monkeypatch):
    assert child_main(monkeypatch, trial=[False, 1800, 45])[0][-1] == TRIAL
    assert child_main(monkeypatch)[0][-1] is None
    for trial in ([True, 0, 12], [False, 1801, 12], [False, 0, 46], [False, 0], "x", {}):
        assert child_main(monkeypatch, trial=trial) == []
    # The same trial under the answers task is judged by the answers bounds, never the invoice ones.
    answers = {"endpoint": "http://127.0.0.1:11434", "task": "answers"}
    assert child_main(monkeypatch, trial=[False, 0, 30], **answers)[0][-1] == (False, 0, 30)
    assert child_main(monkeypatch, trial=[False, 0, 45], **answers)[0][-1] == (False, 0, 45)
    assert child_main(monkeypatch, trial=[False, 0, 46], **answers) == []


def mock_runtime(monkeypatch, handler):
    real_client = httpx.Client
    monkeypatch.setattr(
        local_answer_transport.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def tags(request):
    return httpx.Response(200, json={"models": [ENTRY]})


def test_the_transport_sends_the_trial_request_with_the_longer_generation_limit(monkeypatch):
    seen = {}

    def handler(request):
        if request.url.path == "/api/tags":
            return tags(request)
        seen["payload"] = json.loads(request.content)
        seen["read"] = request.extensions["timeout"]["read"]
        return httpx.Response(200, json=REPLY)

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="invoice", trial=TRIAL
    )
    assert outcome["status"] == "selected"
    assert seen["payload"] == trial_payload()
    assert 12 < seen["read"] <= 45


@pytest.mark.parametrize("fault", ["timeout", "malformed", "refusal", "length", "tools"])
def test_failures_with_the_trial_leave_manual_review_and_no_suggestions(monkeypatch, fault):
    def handler(request):
        if request.url.path == "/api/tags":
            return tags(request)
        if fault == "timeout":
            raise httpx.ReadTimeout("Synthetic timeout")
        message = {"role": "assistant", "content": "not json"}
        reply = {**REPLY, "message": message}
        if fault == "refusal":
            reply = {**REPLY, "done_reason": "refusal"}
        if fault == "length":
            reply = {**REPLY, "done_reason": "length"}
        if fault == "tools":
            reply = {**REPLY, "message": {**REPLY["message"], "tool_calls": [{"name": "x"}]}}
        return httpx.Response(200, json=reply)

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="invoice", trial=TRIAL
    )
    assert outcome["status"] == "unavailable" and outcome["selection"] is None


@pytest.mark.parametrize("models", [[], [OTHER], [{**ENTRY, "digest": "c" * 64}]])
def test_a_non_pinned_or_unavailable_runtime_never_receives_the_trial_request(monkeypatch, models):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(200, json={"models": models})

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="invoice", trial=TRIAL
    )
    assert outcome["status"] == "unavailable" and outcome["invoked"] is False
    assert paths == ["/api/tags"]


def test_an_unavailable_runtime_is_a_refusal_not_an_error(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("Synthetic refusal")

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="invoice", trial=TRIAL
    )
    assert outcome == {"status": "unavailable", "invoked": False, "selection": None}


# --- relay --------------------------------------------------------------------------------------


def test_the_relay_forwards_exactly_its_own_validated_trial_request(monkeypatch):
    with relayed() as (url, relay, seen):
        relay.trial = invoice_trial(*TRIAL)
        outcome = local_answer_transport.select_passages(
            QUESTION, "en", SOURCES, url, MODEL, DIGEST, task="invoice", trial=TRIAL
        )
    assert outcome == {"status": "selected", "invoked": True, "selection": SELECTION}
    assert seen[2][2] == trial_payload()


@pytest.mark.parametrize(
    ("relay_trial", "sent"),
    [
        (TRIAL, None),  # relay opted in, caller sent the spec 082 default
        (None, TRIAL),  # relay not opted in, caller sent the trial
        (TRIAL, (False, 600, 45)),
        (TRIAL, (None, 1800, 45)),
        (TRIAL, (False, 1800, 30)),
    ],
)
def test_a_payload_that_differs_from_the_relays_own_options_is_refused(relay_trial, sent):
    with relayed() as (url, relay, seen):
        relay.trial = invoice_trial(*(relay_trial or ()))
        body = chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES, sent)
        assert send(url, "POST", "/api/chat", json=body).status_code == (
            200 if sent in (relay_trial, (False, 1800, 30)) else 403
        )
    # A different deadline is not part of the payload: only think and keep-alive travel upstream.
    assert [m for m, *_ in seen].count("POST") == (1 if sent == (False, 1800, 30) else 0)


@pytest.mark.parametrize(
    "extra", [{"think": True}, {"think": "false"}, {"keep_alive": "30m"}, {"keep_alive": 1801}]
)
def test_the_trial_relay_refuses_other_think_and_keep_alive_values(extra):
    with relayed() as (url, relay, seen):
        relay.trial = invoice_trial(*TRIAL)
        assert send(url, "POST", "/api/chat", json={**trial_payload(), **extra}).status_code == 403
    assert seen == []


def test_the_relay_deadline_follows_its_validated_option():
    with relayed() as (url, relay, _):
        relay.trial = invoice_trial(*TRIAL)
        deadlines = []
        original = relay.call

        def call(method, path, limit, deadline, payload=None):
            deadlines.append(deadline)
            return original(method, path, limit, deadline, payload)

        relay.call = call
        started = time.monotonic()
        assert send(url, "POST", "/api/chat", json=trial_payload()).status_code == 200
    assert deadlines and all(started + 44 < d <= started + 46 for d in deadlines)


def test_the_relay_keeps_one_generation_slot_with_the_trial():
    with relayed() as (url, relay, seen):
        relay.trial = invoice_trial(*TRIAL)
        assert relay.generation.acquire(blocking=False)
        assert send(url, "POST", "/api/chat", json=trial_payload()).status_code == 503
        relay.generation.release()
    assert seen == []


FULL = {
    "BUTLER_INVOICE_DRAFTS_ENABLED": "true",
    "BUTLER_INVOICE_DRAFT_MODEL": MODEL,
    "BUTLER_INVOICE_DRAFT_DIGEST": DIGEST,
}
OPTIONS = (
    "BUTLER_INVOICE_DRAFT_THINK",
    "BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS",
    "BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS",
)


def start_relay(monkeypatch, **environment):
    for name in (*FULL, *OPTIONS):
        monkeypatch.delenv(name, raising=False)
    for name, value in {**FULL, **environment}.items():
        monkeypatch.setenv(name, value)
    started = []

    class Fake:
        def __init__(self, *args, **kwargs):
            started.append(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def serve_forever(self):
            pass

    monkeypatch.setattr(invoice_model_relay, "Relay", Fake)
    invoice_model_relay.main()
    return started


def test_the_relay_reads_its_options_from_the_environment(monkeypatch):
    assert start_relay(monkeypatch) == [{"trial": (None, 0, 12)}]
    blank = dict.fromkeys(OPTIONS, "")
    assert start_relay(monkeypatch, **blank) == [{"trial": (None, 0, 12)}]
    values = dict(zip(OPTIONS, ("false", "1800", "45"), strict=True))
    assert start_relay(monkeypatch, **values) == [{"trial": TRIAL}]


@pytest.mark.parametrize(
    "environment",
    [
        {"BUTLER_INVOICE_DRAFT_THINK": "true"},
        {"BUTLER_INVOICE_DRAFT_THINK": "0"},
        {"BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS": "1801"},
        {"BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS": "-1"},
        {"BUTLER_INVOICE_DRAFT_KEEP_ALIVE_SECONDS": "30m"},
        {"BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS": "46"},
        {"BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS": "5"},
    ],
)
def test_the_relay_will_not_start_with_invalid_options(monkeypatch, environment):
    with pytest.raises(SystemExit):
        start_relay(monkeypatch, **environment)


# --- grounding and manual fallback --------------------------------------------------------------


def offered():
    return {1: ("total", {"value": "1.00", "line": 2, "quote": "Total: 1.00"})}


@pytest.mark.parametrize(
    "selection",
    [
        {"status": "answer", "passages": [{"source": 9, "start_line": 2, "end_line": 2}]},
        {"status": "answer", "passages": [{"source": 1, "start_line": 3, "end_line": 3}]},
        {"status": "answer", "passages": [{"source": 1, "start_line": 2, "end_line": 3}]},
        {"status": "answer", "passages": [{"source": 1, "start_line": 2, "end_line": 2, "x": 1}]},
        {"status": "answer", "passages": []},
        {"status": "answer", "passages": [], "extra": 1},
        {"status": "insufficient", "passages": [{"source": 1, "start_line": 2, "end_line": 2}]},
        {"status": "other", "passages": []},
    ],
)
def test_a_selection_outside_the_saved_candidates_yields_no_suggestions(selection):
    assert invoice_draft.ground_selection(selection, offered()) is None


def test_a_grounded_selection_returns_only_the_saved_candidate():
    selection = {"status": "answer", "passages": [{"source": 1, "start_line": 2, "end_line": 2}]}
    assert invoice_draft.ground_selection(selection, offered()) == {
        "total": {"value": "1.00", "line": 2, "quote": "Total: 1.00"}
    }
