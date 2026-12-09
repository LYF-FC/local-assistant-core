from types import SimpleNamespace

import httpx
import pytest

from app import local_answer_transport
from app.invoice_draft import candidate_references, ground_selection
from app.invoice_fields import prepare


def offered_candidates():
    source = SimpleNamespace(
        revision=1,
        sha256="a" * 64,
        extraction_json=None,
        content_text="Issuer: Synthetic Vendor\nTotal: 12.34\nTotal: 55.00\nDue date: unknown",
    )
    return candidate_references(prepare(source)["candidates"])


def test_draft_does_not_offer_conflicting_or_unsupported_fields():
    references, offered = offered_candidates()
    assert references == [
        {"source": 1, "start_line": 1, "end_line": 1, "text": "Issuer: Synthetic Vendor"}
    ]
    reply = {"status": "answer", "passages": [{"source": 1, "start_line": 1, "end_line": 1}]}
    assert ground_selection(reply, offered) == {
        "issuer": {"value": "Synthetic Vendor", "line": 1, "quote": "Issuer: Synthetic Vendor"}
    }
    assert ground_selection({"status": "insufficient", "passages": []}, offered) == {}


@pytest.mark.parametrize(
    "passages",
    [
        [{"source": 5, "start_line": 2, "end_line": 2}],
        [{"source": 1, "start_line": 1, "end_line": 2}],
        [{"source": True, "start_line": 1, "end_line": 1}],
        [{"source": 1, "start_line": 1, "end_line": 1, "value": "Invented"}],
        [{"source": 1, "start_line": 1, "end_line": 1}] * 2,
    ],
)
def test_draft_rejects_references_outside_authoritative_candidates(passages):
    _, offered = offered_candidates()
    assert ground_selection({"status": "answer", "passages": passages}, offered) is None


@pytest.mark.parametrize(("task", "lowest", "highest"), [("invoice", 10, 12), ("answers", 3.9, 4)])
def test_only_invoice_generation_may_use_the_remaining_deadline(monkeypatch, task, lowest, highest):
    seen = {}
    digest = "a" * 64
    entry = {"name": "synthetic:1b", "digest": digest, "size": 1, "details": {"format": "gguf"}}

    def handle(request):
        seen.setdefault(request.url.path, []).append(request.extensions["timeout"]["read"])
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [entry]})
        content = '{"status":"insufficient","passages":[]}'
        return httpx.Response(
            200,
            json={
                "model": "synthetic:1b",
                "done": True,
                "done_reason": "stop",
                "message": {"role": "assistant", "content": content},
            },
        )

    client = httpx.Client
    monkeypatch.setattr(
        local_answer_transport.httpx,
        "Client",
        lambda **options: client(transport=httpx.MockTransport(handle), **options),
    )
    outcome = local_answer_transport.select_passages(
        "synthetic", "en", [], "http://127.0.0.1:1", "synthetic:1b", digest, task=task
    )
    assert outcome["status"] == "selected"
    assert lowest < seen["/api/chat"][0] <= highest
    assert all(value <= 4 for value in seen["/api/tags"])
