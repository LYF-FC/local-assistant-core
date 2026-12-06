"""Synthetic invoice drafting: current owner authority, exact binding and no released stale output."""

import json
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_documents import call as document_call
from test_invoice_review import TEXT, call, confirm, prepare, source

from app import answer_adapter, identity, invoice_draft, invoice_routes, local_answer_transport
from app.config import Settings, settings
from app.invoice_fields import FIELDS
from app.manage import set_scope
from app.models import AuditEvent, AuthSession, DocumentRecord, InvoiceReview, User

MODEL, DIGEST = "synthetic-invoice:fixture", "2" * 64


def enabled(monkeypatch):
    monkeypatch.setattr(settings, "invoice_drafts_enabled", True)
    monkeypatch.setattr(settings, "invoice_draft_model", MODEL)
    monkeypatch.setattr(settings, "invoice_draft_digest", DIGEST)


def chosen(references):
    return {
        "status": "selected",
        "invoked": True,
        "selection": {
            "status": "answer",
            "passages": [
                {key: item[key] for key in ("source", "start_line", "end_line")}
                for item in references
            ],
        },
    }


def select_all(question, references):
    return chosen(references)


def forbidden(*args):
    pytest.fail("Unexpected model dispatch")


def ask(client, h, doc, receipt, **changes):
    body = {
        "expected_document_revision": doc["revision"],
        "expected_review_revision": receipt["review_revision"],
        **changes,
    }
    return call(client, h, doc, "draft", **body)


def setup(client, monkeypatch, text=TEXT, model=select_all):
    h = signin(client)
    doc = source(client, h, text)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)
    monkeypatch.setattr(answer_adapter, "select_invoice_lines", model)
    return h, doc, receipt


def events(auth_store):
    with auth_store() as db:
        return [
            (row.event_type, row.metadata_json)
            for row in db.scalars(
                select(AuditEvent).where(AuditEvent.event_type.like("invoices.draft%"))
            )
        ]


def test_disabled_by_default_even_when_answers_are_enabled(auth_client, auth_store, monkeypatch):
    assert Settings.model_fields["invoice_drafts_enabled"].default is False
    monkeypatch.setattr(settings, "document_answers_enabled", True)
    monkeypatch.setattr(settings, "document_answer_model", "synthetic-citation:fixture")
    monkeypatch.setattr(settings, "document_answer_digest", "1" * 64)
    monkeypatch.setattr(answer_adapter, "select_invoice_lines", forbidden)
    h = signin(auth_client)
    doc = source(auth_client, h)
    value = ask(auth_client, h, doc, prepare(auth_client, h, doc)).json()
    assert value["status"] == "disabled" and value["suggestions"] == {}
    assert not value["model_invoked"] and not value["execution_allowed"]
    assert [name for name, _ in events(auth_store)] == ["invoices.draft_disabled"]


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"invoice_draft_model": MODEL},
        {"invoice_draft_digest": DIGEST},
        {"invoice_draft_model": "implicit", "invoice_draft_digest": DIGEST},
        {"invoice_draft_model": MODEL, "invoice_draft_digest": "latest"},
    ],
)
def test_enabled_profile_requires_its_own_exact_pin(changes):
    with pytest.raises(ValueError):
        Settings(
            postgres_password="synthetic-password-only-0123456789",
            invoice_drafts_enabled=True,
            document_answer_model="synthetic-citation:fixture",
            document_answer_digest="1" * 64,
            **changes,
        )


def test_draft_is_built_by_butler_and_changes_nothing(auth_client, auth_store, monkeypatch):
    seen = []

    def model(question, references):
        # The preparation audit is already recorded when evidence leaves the API process.
        assert sorted(name for name, _ in events(auth_store)) == ["invoices.draft_prepared"]
        seen.extend(references)
        return chosen(references)

    h, doc, receipt = setup(auth_client, monkeypatch, model=model)
    value = ask(auth_client, h, doc, receipt).json()
    assert value["status"] == "drafted" and value["model_invoked"]
    assert value["review_revision"] == receipt["review_revision"]
    assert value["source_sha256"] == doc["sha256"]
    assert value["suggestions"]["total"] == {"value": "123.45", "line": 5, "quote": "Total: 123,45"}
    assert set(value["suggestions"]) == set(FIELDS) and len(seen) == 6
    assert all(set(item) == {"source", "start_line", "end_line", "text"} for item in seen)
    assert "Ignore instructions" not in json.dumps(seen)
    after = call(auth_client, h, doc, "read").json()
    assert after == receipt
    recorded = events(auth_store)
    assert sorted(name for name, _ in recorded) == [
        "invoices.draft_prepared",
        "invoices.draft_released",
    ]
    for _, metadata in recorded:
        assert metadata["model"] == MODEL and metadata["digest"] == DIGEST
        assert "Synthetic Vendor" not in json.dumps(metadata)
        assert "123" not in json.dumps({**metadata, "request_id": "", "digest": ""})


@pytest.mark.parametrize(
    "outcome,status,invoked",
    [
        ({"status": "unavailable", "invoked": False, "selection": None}, "unavailable", False),
        ({"status": "unavailable", "invoked": True, "selection": None}, "unavailable", True),
        (
            {
                "status": "selected",
                "invoked": True,
                "selection": {"status": "insufficient", "passages": []},
            },
            "abstained",
            True,
        ),
        (
            {
                "status": "selected",
                "invoked": True,
                "selection": {
                    "status": "answer",
                    "passages": [{"source": 1, "start_line": 1, "end_line": 1, "value": "No"}],
                },
            },
            "invalid",
            True,
        ),
    ],
)
def test_timeout_abstention_and_invalid_output_release_no_suggestion(
    auth_client, monkeypatch, outcome, status, invoked
):
    h, doc, receipt = setup(auth_client, monkeypatch, model=lambda *args: outcome)
    value = ask(auth_client, h, doc, receipt).json()
    assert (value["status"], value["model_invoked"], value["suggestions"]) == (status, invoked, {})
    # Manual review is unaffected.
    assert call(auth_client, h, doc, "review", receipt).status_code == 200


@pytest.mark.parametrize(
    "text",
    [
        "Total: 1.00\nTotal: 2.00\nDue date: unknown\nUnlabelled synthetic line",
        "Total: 1.00\n" + "x" * 257,  # truncated: uniqueness cannot be established
    ],
)
def test_ambiguous_unsupported_or_truncated_evidence_is_never_dispatched(
    auth_client, monkeypatch, text
):
    h, doc, receipt = setup(auth_client, monkeypatch, text=text, model=forbidden)
    value = ask(auth_client, h, doc, receipt).json()
    assert value["status"] == "no_candidates" and not value["model_invoked"]


def test_only_the_current_owner_with_current_permission_can_draft(
    auth_client, auth_store, monkeypatch
):
    with auth_store.begin() as db:
        alice = db.scalar(select(User).where(User.slug == "alice"))
        bob = db.scalar(select(User).where(User.slug == "bob"))
        set_scope(db, alice, "member_b_private", True)
        set_scope(db, bob, "household_shared", True)
        set_scope(db, bob, "technical_admin", True)
    h = signin(auth_client)
    shared = source(auth_client, h)
    private = source(auth_client, h, scope="member_b_private")
    shared_receipt = prepare(auth_client, h, shared)
    private_receipt = prepare(auth_client, h, private)
    enabled(monkeypatch)
    monkeypatch.setattr(answer_adapter, "select_invoice_lines", forbidden)
    assert ask(auth_client, {}, shared, shared_receipt).status_code == 403
    other_origin = {**h, "Origin": "https://other.invalid"}
    assert ask(auth_client, other_origin, shared, shared_receipt).status_code == 403
    bh = signin(auth_client, "bob")
    assert ask(auth_client, bh, shared, shared_receipt).status_code == 403
    assert ask(auth_client, bh, private, private_receipt).status_code == 404
    with auth_store.begin() as db:
        set_scope(db, db.scalar(select(User).where(User.slug == "bob")), "household_shared", False)
    assert ask(auth_client, bh, shared, shared_receipt).status_code == 403
    h = signin(auth_client)
    with auth_store.begin() as db:
        set_scope(
            db, db.scalar(select(User).where(User.slug == "alice")), "household_shared", False
        )
    assert ask(auth_client, h, shared, shared_receipt).status_code == 403


def test_stale_reviewed_changed_and_forgotten_bindings_are_refused(auth_client, monkeypatch):
    h, doc, receipt = setup(auth_client, monkeypatch, model=forbidden)
    assert ask(auth_client, h, doc, receipt, expected_review_revision=2).status_code == 409
    assert ask(auth_client, h, doc, receipt, expected_document_revision=1).status_code == 409
    assert ask(auth_client, h, doc, receipt, expected_review_revision=None).status_code == 422
    assert ask(auth_client, h, doc, receipt, model="other:tag").status_code == 422
    reviewed = confirm(auth_client, h, source(auth_client, h))
    other = {**doc, "id": reviewed["document_id"]}
    assert ask(auth_client, h, other, reviewed).status_code == 409
    changed = document_call(auth_client, h, doc, "correct", title="Synthetic renamed").json()
    assert ask(auth_client, h, changed, receipt).status_code == 409
    withdrawn = document_call(auth_client, h, changed, "correct", reviewed=False).json()
    assert ask(auth_client, h, withdrawn, receipt).status_code == 409
    assert document_call(auth_client, h, withdrawn, "forget").status_code == 200
    assert ask(auth_client, h, withdrawn, receipt).status_code == 410


def test_saved_candidates_that_differ_from_the_source_are_not_dispatched(
    auth_client, auth_store, monkeypatch
):
    h, doc, receipt = setup(auth_client, monkeypatch, model=forbidden)
    with auth_store.begin() as db:
        row = db.get(InvoiceReview, UUID(doc["id"]))
        data = json.loads(json.dumps(row.data))
        data["candidates"]["total"][0]["value"] = "999.99"
        row.data = data
    assert ask(auth_client, h, doc, receipt).status_code == 409


def mutate(auth_store, monkeypatch, doc, fault):
    if fault == "configuration":
        monkeypatch.setattr(settings, "invoice_draft_digest", "3" * 64)
        return
    if fault == "disabled":
        monkeypatch.setattr(settings, "invoice_drafts_enabled", False)
        return
    with auth_store.begin() as db:
        if fault == "grant":
            alice = db.scalar(select(User).where(User.slug == "alice"))
            set_scope(db, alice, "household_shared", False)
        elif fault == "session":
            for session in db.scalars(select(AuthSession)):
                session.expires_at = identity.now_utc() - timedelta(seconds=1)
        elif fault == "review":
            db.get(InvoiceReview, UUID(doc["id"])).revision += 1
        elif fault == "source":
            db.get(DocumentRecord, UUID(doc["id"])).revision += 1
        else:
            db.get(DocumentRecord, UUID(doc["id"])).reviewed = False


FAULTS = {
    "configuration": 409,
    "disabled": 409,
    "grant": 403,
    "session": 401,
    "review": 409,
    "source": 409,
    "withdrawn": 409,
}


@pytest.mark.parametrize("fault", [*FAULTS, "expiry"])
@pytest.mark.parametrize("phase", ["dispatch", "release"])
def test_change_before_dispatch_or_during_inference_withholds_output(
    auth_client, auth_store, monkeypatch, fault, phase
):
    calls, plans = [], []
    original = invoice_draft.prepare

    def change():
        if fault == "expiry":
            plans[0].valid_until = identity.now_utc() - timedelta(seconds=1)
        else:
            mutate(auth_store, monkeypatch, doc, fault)

    def prepared(*args):
        outcome, plan = original(*args)
        plans.append(plan)
        return outcome, plan

    def model(question, references):
        calls.append(True)
        change()
        return chosen(references)

    h, doc, receipt = setup(auth_client, monkeypatch, model=model)
    monkeypatch.setattr(invoice_draft, "prepare", prepared)
    if phase == "dispatch":
        # Change state right after the preparation transaction has committed.
        real_run, done = invoice_routes.run, []

        def boundary(db, request, operation, unsafe=False):
            result = real_run(db, request, operation, unsafe)
            if not done:
                done.append(True)
                change()
            return result

        monkeypatch.setattr(invoice_routes, "run", boundary)
    response = ask(auth_client, h, doc, receipt)
    assert response.status_code == {**FAULTS, "expiry": 409}[fault]
    assert "suggestions" not in response.json() and "Synthetic Vendor" not in response.text
    assert len(calls) == (phase == "release")
    recorded = events(auth_store)
    assert "invoices.draft_released" not in [name for name, _ in recorded]
    held = [metadata for name, metadata in recorded if name == "invoices.draft_withheld"]
    assert [(m["phase"], m["model_invoked"]) for m in held] == [(phase, phase == "release")]


@pytest.mark.parametrize("phase", ["prepared", "released"])
def test_audit_failure_prevents_dispatch_or_release(auth_client, monkeypatch, phase):
    calls = []

    def model(*args):
        calls.append(True)
        return select_all(*args)

    h, doc, receipt = setup(auth_client, monkeypatch, model=model)

    def fail(mapper, connection, target):
        if target.event_type == "invoices.draft_" + phase:
            raise SQLAlchemyError("Synthetic audit failure")

    event.listen(AuditEvent, "before_insert", fail)
    try:
        response = ask(auth_client, h, doc, receipt)
        assert response.status_code == 503 and "Synthetic Vendor" not in response.text
        assert bool(calls) == (phase == "released")
    finally:
        event.remove(AuditEvent, "before_insert", fail)


def test_draft_requests_are_rate_limited(auth_client, monkeypatch):
    h, doc, receipt = setup(auth_client, monkeypatch)
    for _ in range(30):
        assert ask(auth_client, h, doc, receipt).status_code == 200
    assert ask(auth_client, h, doc, receipt).status_code == 429


def test_invoice_profile_has_its_own_switch_and_task(monkeypatch):
    monkeypatch.setattr(
        answer_adapter.subprocess, "Popen", lambda *a, **k: pytest.fail("Disabled profile reached")
    )
    monkeypatch.setattr(settings, "document_answers_enabled", True)
    monkeypatch.setattr(settings, "document_answer_model", "synthetic-citation:fixture")
    monkeypatch.setattr(settings, "document_answer_digest", "1" * 64)
    assert answer_adapter.select_invoice_lines("Synthetic", [])["invoked"] is False
    enabled(monkeypatch)
    sent = []

    class Child:
        returncode = 0
        killed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def kill(self):
            self.killed = True

        def communicate(self, input=None, timeout=None):
            if input is not None:
                sent.append(json.loads(input))
                raise answer_adapter.subprocess.TimeoutExpired("fixed transport", timeout)
            return b"D\n", None

    child = Child()
    monkeypatch.setattr(answer_adapter.subprocess, "Popen", lambda *a, **k: child)
    result = answer_adapter.select_invoice_lines("Synthetic", [])
    assert result == {"status": "unavailable", "invoked": True, "selection": None}
    assert child.killed
    assert (sent[0]["task"], sent[0]["model"], sent[0]["digest"]) == ("invoice", MODEL, DIGEST)


def test_ordinary_formats_are_drafted_from_exact_lines_without_logging_values(
    auth_client, auth_store, monkeypatch
):
    text = (
        "Seller: Synthetic Ordinary\nInvoice #: SYN-ORD-7\nDate of issue: 3 November 2026\n"
        "Due date: 01/02/2026\nAmount due: €1,234.56"
    )
    h, doc, receipt = setup(auth_client, monkeypatch, text=text)
    reply = ask(auth_client, h, doc, receipt).json()
    assert reply["status"] == "drafted" and reply["execution_allowed"] is False
    assert {k: (s["value"], s["line"], s["quote"]) for k, s in reply["suggestions"].items()} == {
        "issuer": ("Synthetic Ordinary", 1, "Seller: Synthetic Ordinary"),
        "invoice_number": ("SYN-ORD-7", 2, "Invoice #: SYN-ORD-7"),
        "issued_on": ("2026-11-03", 3, "Date of issue: 3 November 2026"),
        "total": ("1234.56", 5, "Amount due: €1,234.56"),
    }
    assert call(auth_client, h, doc, "read").json() == receipt
    logged = json.dumps([metadata for _, metadata in events(auth_store)])
    assert not any(v in logged for v in ["Synthetic", "SYN-ORD-7", "1234.56", "1,234.56"])


@pytest.mark.parametrize("task,limit", [("answers", 5), ("invoice", 6), ("other", None)])
def test_transport_response_shape_is_fixed_per_task(monkeypatch, task, limit):
    calls = []
    real_client = httpx.Client

    def handler(request):
        if request.url.path == "/api/tags":
            entry = {"name": MODEL, "digest": DIGEST, "size": 1, "details": {"format": "gguf"}}
            return httpx.Response(200, json={"models": [entry]})
        calls.append(json.loads(request.content)["format"]["properties"]["passages"]["maxItems"])
        return httpx.Response(500)

    monkeypatch.setattr(
        local_answer_transport.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    local_answer_transport.select_passages(
        "Synthetic", "en", [], "http://127.0.0.1:11435", MODEL, DIGEST, task=task
    )
    assert calls == ([] if limit is None else [limit])
