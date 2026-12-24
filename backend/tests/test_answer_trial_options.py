"""Spec 116: opt-in answers-only think/keep-alive/deadline options and the relay address.

Unset options must leave the spec 115 behaviour exactly as it was; set options must be validated,
aligned across every hop and bounded below the 60 second life of a prepared answer.
Deterministic and synthetic only. Nothing here contacts an installed model.
"""

import json

import httpx
import pytest
from pydantic import ValidationError

from app import answer_adapter, document_answers, local_answer_transport
from app.config import Settings, settings
from app.local_answer_transport import (
    ANSWER_RELAY_URL,
    answer_trial,
    chat_payload,
    reference,
)

PASSWORD = "synthetic-password-with-enough-length"
MODEL, DIGEST = "qwen4:synthetic-q4", "a" * 64
ENTRY = {"name": MODEL, "digest": DIGEST, "size": 1, "details": {"format": "gguf"}}
SOURCES = [{"source": 1, "start_line": 2, "end_line": 2, "text": "TOTAL 123.45 EUR"}]
SHOWN = [reference(item, "answers") for item in SOURCES]
SELECTION = {"status": "answer", "passages": [{"source": 1, "start_line": 2, "end_line": 2}]}
REPLY = {
    "model": MODEL,
    "done": True,
    "done_reason": "stop",
    "message": {"role": "assistant", "content": json.dumps(SELECTION)},
}
QUESTION = "What is the total?"
TRIAL = (False, 0, 30)


def profile(monkeypatch, **values):
    monkeypatch.setattr(settings, "document_answers_enabled", True)
    monkeypatch.setattr(settings, "document_answer_model", MODEL)
    monkeypatch.setattr(settings, "document_answer_digest", DIGEST)
    monkeypatch.setattr(settings, "ollama_url", "http://127.0.0.1:11435")
    for name in (
        "document_answer_url",
        "document_answer_think",
        "document_answer_keep_alive_seconds",
        "document_answer_deadline_seconds",
        "document_answer_context_tokens",
    ):
        monkeypatch.setattr(settings, name, values.get(name, "" if name.endswith("url") else None))


# --- defaults: spec 115 exactly -----------------------------------------------------------------


def test_unset_options_keep_the_spec_115_request_exactly():
    payload = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES)
    assert payload["keep_alive"] == 0 and "think" not in payload
    assert payload == chat_payload(MODEL, "answers", QUESTION, "en", SOURCES, (None, None, None))
    assert payload["options"] == {"temperature": 0, "num_predict": 256, "num_ctx": 16384}
    assert payload["stream"] is False and "tools" not in payload


def test_settings_default_to_unset_and_treat_blank_compose_values_as_unset():
    unset = Settings(postgres_password=PASSWORD)
    assert (
        unset.document_answer_url,
        unset.document_answer_think,
        unset.document_answer_keep_alive_seconds,
        unset.document_answer_deadline_seconds,
    ) == ("", None, None, None)
    blank = Settings(
        postgres_password=PASSWORD,
        document_answer_url="",
        document_answer_think="",
        document_answer_keep_alive_seconds="",
        document_answer_deadline_seconds=" ",
    )
    assert blank.document_answer_think is None and blank.document_answer_deadline_seconds is None


def test_the_adapter_configuration_is_unchanged_when_nothing_is_set(monkeypatch):
    profile(monkeypatch)
    assert answer_adapter.configuration() == (True, "http://127.0.0.1:11435", MODEL, DIGEST, None)


def test_the_relay_address_replaces_the_runtime_address_only_when_set(monkeypatch):
    profile(monkeypatch, document_answer_url=ANSWER_RELAY_URL)
    assert answer_adapter.configuration()[1] == ANSWER_RELAY_URL
    monkeypatch.setattr(settings, "document_answer_url", "")
    assert answer_adapter.configuration()[1] == "http://127.0.0.1:11435"


def test_any_one_option_turns_the_validated_trial_on(monkeypatch):
    profile(monkeypatch, document_answer_think=False)
    assert answer_adapter.configuration()[4] == (False, 0, 12)
    profile(monkeypatch, document_answer_deadline_seconds=30)
    assert answer_adapter.configuration()[4] == (None, 0, 30)
    profile(monkeypatch, document_answer_think=False, document_answer_keep_alive_seconds=600)
    assert answer_adapter.configuration()[4] == (False, 600, 12)


# --- invalid configuration ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "values",
    [
        {"document_answer_think": "true"},
        {"document_answer_think": "maybe"},
        {"document_answer_think": "0"},
        {"document_answer_think": True},
        {"document_answer_keep_alive_seconds": 1801},
        {"document_answer_keep_alive_seconds": -1},
        {"document_answer_keep_alive_seconds": "forever"},
        {"document_answer_keep_alive_seconds": "1e1"},
        {"document_answer_deadline_seconds": 46},
        {"document_answer_deadline_seconds": 11},
        {"document_answer_deadline_seconds": "12.0"},
        {"document_answer_deadline_seconds": True},
    ],
)
def test_settings_refuse_out_of_bounds_or_lax_options(values):
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, **values)


def test_settings_accept_the_bounded_options_from_environment_strings():
    accepted = Settings(
        postgres_password=PASSWORD,
        document_answer_think=" false ",
        document_answer_keep_alive_seconds="1800",
        document_answer_deadline_seconds="030",
    )
    assert (
        accepted.document_answer_think,
        accepted.document_answer_keep_alive_seconds,
        accepted.document_answer_deadline_seconds,
    ) == (False, 1800, 30)


def test_answer_and_invoice_options_are_separate_settings():
    values = Settings(postgres_password=PASSWORD, invoice_draft_deadline_seconds=45)
    assert values.document_answer_deadline_seconds is None
    # Setting one task's options never sets the other's, and neither accepts more than 45.
    values = Settings(postgres_password=PASSWORD, document_answer_deadline_seconds=45)
    assert values.invoice_draft_deadline_seconds is None
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, document_answer_deadline_seconds=46)
    with pytest.raises(ValidationError):
        Settings(postgres_password=PASSWORD, invoice_draft_deadline_seconds=46)


# --- application, child adapter, transport ------------------------------------------------------


class Child:
    returncode = 0
    killed = False

    def __init__(self, record, expire=False):
        self.record, self.expire = record, expire

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def kill(self):
        self.killed = True

    def communicate(self, input=None, timeout=None):
        if input is not None:
            self.record.update(body=json.loads(input), timeout=timeout)
            if self.expire:
                raise answer_adapter.subprocess.TimeoutExpired("fixed transport", timeout)
        outcome = {"status": "unavailable", "invoked": False, "selection": None}
        return json.dumps(outcome).encode(), None


def run_adapter(monkeypatch, expire=False):
    record = {}
    child = Child(record, expire)
    monkeypatch.setattr(answer_adapter.subprocess, "Popen", lambda *a, **k: child)
    result = answer_adapter.select_passages(QUESTION, "en", [{**SOURCES[0]}])
    return record, child, result


def test_unset_options_send_nothing_new_to_the_child_and_keep_twelve_seconds(monkeypatch):
    profile(monkeypatch)
    record, _, _ = run_adapter(monkeypatch)
    assert record["timeout"] == 12 and "trial" not in record["body"]
    assert set(record["body"]) == {
        "endpoint",
        "model",
        "digest",
        "question",
        "language",
        "sources",
        "task",
    }


@pytest.mark.parametrize(
    ("values", "trial", "limit"),
    [
        ({"document_answer_think": False}, (False, 0, 12), 12),
        ({"document_answer_deadline_seconds": 30}, (None, 0, 30), 30),
        ({"document_answer_deadline_seconds": 45}, (None, 0, 45), 45),
        (
            {"document_answer_think": False, "document_answer_deadline_seconds": 20},
            (False, 0, 20),
            20,
        ),
    ],
)
def test_the_parent_kill_deadline_follows_the_validated_answer_deadline(
    monkeypatch, values, trial, limit
):
    profile(monkeypatch, document_answer_url=ANSWER_RELAY_URL, **values)
    record, _, _ = run_adapter(monkeypatch)
    assert record["timeout"] == limit and record["body"]["trial"] == list(trial)
    assert record["body"]["task"] == "answers" and record["body"]["endpoint"] == ANSWER_RELAY_URL


def test_a_timed_out_call_kills_the_child_and_frees_the_slot_for_the_next_question(monkeypatch):
    profile(monkeypatch, document_answer_think=False, document_answer_deadline_seconds=30)
    _, child, result = run_adapter(monkeypatch, expire=True)
    assert child.killed and result == {"status": "unavailable", "invoked": False, "selection": None}
    again, other, _ = run_adapter(monkeypatch)
    assert again["timeout"] == 30 and not other.killed  # the slot was released, not leaked


def mock_runtime(monkeypatch, handler):
    real_client = httpx.Client
    monkeypatch.setattr(
        local_answer_transport.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def recording_runtime(monkeypatch):
    seen = {"reads": {}}

    def handler(request):
        seen["reads"][request.url.path] = request.extensions["timeout"]["read"]
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [ENTRY]})
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json=REPLY)

    mock_runtime(monkeypatch, handler)
    return seen


def test_an_answer_without_options_keeps_the_four_second_limit_on_every_call(monkeypatch):
    seen = recording_runtime(monkeypatch)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers"
    )
    assert outcome["status"] == "selected"
    assert seen["reads"]["/api/tags"] <= 4 and seen["reads"]["/api/chat"] <= 4
    assert "think" not in seen["payload"] and seen["payload"]["keep_alive"] == 0


def test_an_answer_with_options_may_use_the_deadline_for_its_one_generation_only(monkeypatch):
    seen = recording_runtime(monkeypatch)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=TRIAL
    )
    assert outcome["status"] == "selected"
    assert seen["reads"]["/api/tags"] <= 4, "manifest reads keep their short limit"
    assert 4 < seen["reads"]["/api/chat"] <= 30
    assert seen["payload"] == chat_payload(MODEL, "answers", QUESTION, "en", SHOWN, TRIAL)
    assert seen["payload"]["think"] is False and seen["payload"]["keep_alive"] == 0


def test_the_forty_five_second_ceiling_lets_the_one_generation_wait_up_to_it_and_no_longer(
    monkeypatch,
):
    seen = recording_runtime(monkeypatch)
    ceiling = (False, 0, 45)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=ceiling
    )
    assert outcome["status"] == "selected"
    assert seen["reads"]["/api/tags"] <= 4, "manifest reads keep their short limit"
    assert 30 < seen["reads"]["/api/chat"] <= 45
    assert seen["payload"] == chat_payload(MODEL, "answers", QUESTION, "en", SHOWN, ceiling)


def test_the_ceiling_leaves_room_in_the_life_of_a_prepared_answer():
    # Validation, two session re-checks and the release audit must fit after the one model call.
    assert local_answer_transport.MAX_ANSWER_DEADLINE == 45
    assert document_answers.PREPARATION_SECONDS == 60
    assert local_answer_transport.MAX_ANSWER_DEADLINE + 10 <= document_answers.PREPARATION_SECONDS
    # The invoice bounds are the invoice task's own and did not move; the default stays 12.
    assert local_answer_transport.TRIAL_BOUNDS["invoice"] == (1800, 45)
    assert answer_trial() == (None, 0, 12)
    assert Settings(postgres_password=PASSWORD).document_answer_deadline_seconds is None


def test_a_slow_generation_is_unavailable_not_an_answer(monkeypatch):
    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [ENTRY]})
        raise httpx.ReadTimeout("generation exceeded its bound", request=request)

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=TRIAL
    )
    assert outcome == {"status": "unavailable", "invoked": True, "selection": None}


@pytest.mark.parametrize("trial", [(True, 0, 12), (None, 1801, 12), (None, 0, 46), (None, 0, 11)])
def test_invalid_answer_options_never_reach_a_model(monkeypatch, trial):
    seen = recording_runtime(monkeypatch)
    with pytest.raises(ValueError):
        chat_payload(MODEL, "answers", QUESTION, "en", SOURCES, trial)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=trial
    )
    assert outcome == {"status": "unavailable", "invoked": False, "selection": None}
    assert seen["reads"] == {}


def test_the_trial_request_changes_only_the_two_options():
    default = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES)
    payload = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES, (False, 1800, 30))
    assert payload["think"] is False and payload["keep_alive"] == 1800
    assert {k: v for k, v in payload.items() if k not in ("think", "keep_alive")} == {
        k: v for k, v in default.items() if k not in ("think", "keep_alive")
    }
    assert answer_trial(False, 1800, 45) == (False, 1800, 45)


# --- the route: options never loosen the fences around it ---------------------------------------


def route_profile(monkeypatch, **values):
    profile(monkeypatch, **values)
    monkeypatch.setattr(settings, "document_answer_model", "qwen4:synthetic-q4")


def test_changed_options_between_preparation_and_dispatch_stop_the_model(auth_client, monkeypatch):
    from test_approvals import signin
    from test_document_answers import ask, reviewed

    from app import document_answers

    h = signin(auth_client)
    reviewed(auth_client, h)
    route_profile(monkeypatch, document_answer_think=False)
    original = document_answers.prepare

    def mutate(*args):
        outcome, plan = original(*args)
        monkeypatch.setattr(settings, "document_answer_deadline_seconds", 30)
        return outcome, plan

    monkeypatch.setattr(document_answers, "prepare", mutate)
    monkeypatch.setattr(
        answer_adapter, "select_passages", lambda *args: pytest.fail("Changed options dispatched")
    )
    assert ask(auth_client, h).status_code == 409


@pytest.mark.parametrize("fault", ["answered", "deadline", "abstained", "malformed"])
def test_answers_with_options_stay_exact_grounded_and_honest(auth_client, monkeypatch, fault):
    from test_approvals import signin
    from test_document_answers import ask, reviewed

    h = signin(auth_client)
    row = reviewed(auth_client, h)
    route_profile(
        monkeypatch,
        document_answer_url=ANSWER_RELAY_URL,
        document_answer_think=False,
        document_answer_deadline_seconds=30,
    )
    one = {"source": 1, "start_line": 2, "end_line": 2}
    reply = {
        "answered": {"status": "answer", "passages": [one]},
        "abstained": {"status": "insufficient", "passages": []},
        "malformed": {"status": "answer", "passages": [{**one, "end_line": 99}]},
    }.get(fault)
    record = {}

    class Fake(Child):
        def communicate(self, input=None, timeout=None):
            record.update(body=json.loads(input), timeout=timeout)
            if fault == "deadline":
                raise answer_adapter.subprocess.TimeoutExpired("fixed transport", timeout)
            outcome = {"status": "selected", "invoked": True, "selection": reply}
            return b"D\n" + json.dumps(outcome).encode(), None

    monkeypatch.setattr(answer_adapter.subprocess, "Popen", lambda *a, **k: Fake({}))
    value = ask(auth_client, h).json()
    assert record["timeout"] == 30 and record["body"]["trial"] == [False, 0, 30]
    assert [item["source"] for item in record["body"]["sources"]] == [1]
    expected = {
        "answered": "answered",
        "deadline": "unavailable",
        "abstained": "insufficient",
        "malformed": "invalid_answer",
    }[fault]
    assert value["status"] == expected and value["execution_allowed"] is False
    if fault == "answered":
        assert value["passages"][0]["text"] == "TOTAL 123.45"
        assert value["passages"][0]["document"]["id"] == row["id"]
    else:
        assert value["passages"] == []


# --- spec 116 t_98880518: an explicit, bounded answer context --------------------------------------


def test_the_context_is_unset_by_default_and_a_blank_compose_value_is_unset():
    assert Settings(postgres_password=PASSWORD).document_answer_context_tokens is None
    blank = Settings(postgres_password=PASSWORD, document_answer_context_tokens="")
    assert blank.document_answer_context_tokens is None
    assert (
        Settings(
            postgres_password=PASSWORD, document_answer_context_tokens="65536"
        ).document_answer_context_tokens
        == 65536
    )


@pytest.mark.parametrize(
    "value",
    [
        0,
        1,
        8192,
        32768,
        65535,
        65537,
        131072,
        "032768",
        "6553",
        "655360",
        "65536.0",
        "6.5e4",
        "+65536",
        "-65536",
        " 65537",
        "65_536",
        True,
        False,
        65536.0,
        "sixty-five-thousand",
    ],
)
def test_no_context_but_the_two_known_ones_is_accepted(value):
    with pytest.raises(ValueError):
        Settings(postgres_password=PASSWORD, document_answer_context_tokens=value)
    with pytest.raises(ValueError):
        answer_trial(None, None, None, value)


def test_the_context_changes_only_num_ctx_and_unset_stays_16384():
    default = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES)
    wide = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES, (None, 0, 12, 65536))
    narrow = chat_payload(MODEL, "answers", QUESTION, "en", SOURCES, (None, 0, 12, 16384))
    assert wide["options"] == {"temperature": 0, "num_predict": 256, "num_ctx": 65536}
    assert narrow["options"]["num_ctx"] == 16384 and narrow == default
    assert {k: v for k, v in wide.items() if k != "options"} == {
        k: v for k, v in default.items() if k != "options"
    }
    # Output and input caps are not part of the option.
    assert wide["options"]["num_predict"] == 256


def test_the_unset_trial_keeps_three_elements_and_the_set_one_appends_the_context():
    assert answer_trial() == (None, 0, 12)
    assert answer_trial(False, 600, 45) == (False, 600, 45)
    assert answer_trial(None, None, None, 65536) == (None, 0, 12, 65536)
    assert answer_trial(False, 1800, 45, 65536) == (False, 1800, 45, 65536)
    # The 45 second maximum and every other bound are unchanged with a context.
    for bad in [(None, 0, 46, 65536), (True, 0, 12, 65536), (None, 1801, 12, 65536)]:
        with pytest.raises(ValueError):
            answer_trial(*bad)


def test_the_invoice_task_refuses_any_context():
    with pytest.raises(TypeError):  # the invoice function has no such parameter at all
        local_answer_transport.invoice_trial(None, None, None, 65536)
    with pytest.raises(ValueError):
        local_answer_transport.task_trial("invoice", None, None, None, 65536)
    with pytest.raises(ValueError):
        chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES, (None, 0, 12, 65536))
    assert chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES)["options"]["num_ctx"] == 16384


def test_the_context_alone_turns_the_validated_trial_on_and_reaches_the_child(monkeypatch):
    profile(monkeypatch, document_answer_context_tokens=65536)
    assert answer_adapter.configuration()[4] == (None, 0, 12, 65536)
    record, _, _ = run_adapter(monkeypatch)
    assert record["timeout"] == 12 and record["body"]["trial"] == [None, 0, 12, 65536]
    profile(monkeypatch, document_answer_context_tokens=65536, document_answer_deadline_seconds=45)
    record, _, _ = run_adapter(monkeypatch)
    assert record["timeout"] == 45 and record["body"]["trial"] == [None, 0, 45, 65536]
    # Without it nothing new is sent, exactly as before.
    profile(monkeypatch)
    record, _, _ = run_adapter(monkeypatch)
    assert "trial" not in record["body"]


def test_the_transport_sends_the_selected_context_to_the_relay_and_refuses_another(monkeypatch):
    trial = (False, 0, 45, 65536)
    seen = recording_runtime(monkeypatch)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=trial
    )
    assert outcome["status"] == "selected"
    assert seen["payload"]["options"]["num_ctx"] == 65536
    assert seen["payload"] == chat_payload(MODEL, "answers", QUESTION, "en", SHOWN, trial)
    for bad in [(False, 0, 45, 32768), (False, 0, 45, 65536, 1)]:
        unreached = recording_runtime(monkeypatch)
        refused = local_answer_transport.select_passages(
            QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers", trial=bad
        )
        assert refused == {"status": "unavailable", "invoked": False, "selection": None}
        assert unreached["reads"] == {}


@pytest.mark.parametrize("used,status", [(16127, "selected"), (16128, "unavailable")])
def test_a_prompt_that_filled_the_context_is_not_trusted(monkeypatch, used, status):
    """The runtime cuts the start of a prompt that does not fit; such a selection is withheld."""

    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [ENTRY]})
        return httpx.Response(200, json={**REPLY, "prompt_eval_count": used})

    mock_runtime(monkeypatch, handler)
    outcome = local_answer_transport.select_passages(
        QUESTION, "en", SOURCES, "http://127.0.0.1:1", MODEL, DIGEST, task="answers"
    )
    assert outcome["status"] == status


def test_an_answer_numbers_its_lines_and_names_its_document_and_an_invoice_does_not():
    item = {"source": 1, "document": "Bail", "start_line": 7, "end_line": 8, "text": "un\ndeux"}
    assert reference(item, "answers") == {**item, "text": "7: un\n8: deux"}
    assert "document" not in reference(item, "invoice")
    assert reference(item, "invoice")["text"] == "un\ndeux"
    answers = chat_payload(MODEL, "answers", QUESTION, "en", SHOWN)["messages"][0]["content"]
    invoice = chat_payload(MODEL, "invoice", QUESTION, "en", SOURCES)["messages"][0]["content"]
    assert answers != invoice and invoice == local_answer_transport.SYSTEM
