"""Restricted role: committed audit, no locks across inference, current authority before release."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import UUID

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_documents import call as document_call
from test_invoice_draft_api import ask, chosen, enabled
from test_invoice_review import call, prepare, source

from app import answer_adapter, identity
from app.manage import set_scope
from app.models import AuditEvent, AuthSession, DocumentRecord, InvoiceReview, User

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def forget_owned_test_sources(scenario):
    yield
    client, _, _, admin, uid = scenario
    with admin.begin() as db:
        owner = db.get(User, uid)
        slug = owner.slug
        set_scope(db, owner, "household_shared", True)
        rows = [
            {"id": str(r.id), "scope": r.scope_key, "revision": r.revision}
            for r in db.scalars(
                select(DocumentRecord).where(
                    DocumentRecord.owner_id == uid, DocumentRecord.state == "active"
                )
            )
        ]
    if rows:
        response = client.post(
            "/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD}
        )
        assert response.status_code == 200
        headers = {"X-CSRF-Token": response.json()["csrf_token"]}
        for row in rows:
            assert document_call(client, headers, row, "forget").status_code == 200


def audits(admin, owner, name):
    with admin() as db:
        return list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.initiator_id == str(owner), AuditEvent.event_type == name
                )
            )
        )


def while_inferring(monkeypatch, client, h, doc, receipt, change):
    """Hold the synthetic model open, apply a real concurrent change, then let it answer."""
    started, finish = Event(), Event()

    def model(question, references):
        started.set()
        assert finish.wait(8)
        return chosen(references)

    monkeypatch.setattr(answer_adapter, "select_invoice_lines", model)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(ask, client, h, doc, receipt)
        try:
            assert started.wait(5)
            change()
        finally:
            finish.set()
        return pending.result(timeout=10)


def test_runtime_draft_releases_only_after_committed_audit(scenario, monkeypatch):
    client, h, _, admin, owner = scenario
    doc = source(client, h)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)

    def model(question, references):
        assert len(audits(admin, owner, "invoices.draft_prepared")) == 1
        return chosen(references)

    monkeypatch.setattr(answer_adapter, "select_invoice_lines", model)
    value = ask(client, h, doc, receipt).json()
    assert value["status"] == "drafted" and value["suggestions"]["total"]["value"] == "123.45"
    released = audits(admin, owner, "invoices.draft_released")
    assert len(released) == 1 and released[0].metadata_json["outcome"] == "drafted"
    assert "Synthetic Vendor" not in str(released[0].metadata_json)
    with admin() as db:
        row = db.get(InvoiceReview, UUID(doc["id"]))
        assert row.revision == 1 and row.state == "draft" and row.data["decisions"] is None


@pytest.mark.parametrize("fault,expected", [("review", 409), ("source", 409), ("forgotten", 410)])
def test_owner_changes_are_not_blocked_and_stale_output_is_withheld(
    scenario, monkeypatch, fault, expected
):
    client, h, _, admin, owner = scenario
    doc = source(client, h)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)

    def change():
        if fault == "review":
            assert call(client, h, doc, "review", receipt).status_code == 200
        elif fault == "source":
            assert (
                document_call(client, h, doc, "correct", title="Synthetic new").status_code == 200
            )
        else:
            assert document_call(client, h, doc, "forget").status_code == 200

    response = while_inferring(monkeypatch, client, h, doc, receipt, change)
    assert response.status_code == expected and "suggestions" not in response.json()
    assert not audits(admin, owner, "invoices.draft_released")
    held = audits(admin, owner, "invoices.draft_withheld")
    assert len(held) == 1 and held[0].metadata_json["model_invoked"] is True


@pytest.mark.parametrize("fault,expected", [("grant", 403), ("session", 401), ("inactive", 401)])
def test_revocation_during_inference_withholds_output(scenario, monkeypatch, fault, expected):
    client, h, _, admin, owner = scenario
    doc = source(client, h)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)

    def change():
        with admin.begin() as db:
            user = db.get(User, owner)
            if fault == "grant":
                set_scope(db, user, "household_shared", False)
            elif fault == "inactive":
                user.is_active = False
            else:
                for session in db.scalars(select(AuthSession).where(AuthSession.user_id == owner)):
                    session.expires_at = identity.now_utc() - timedelta(seconds=1)

    response = while_inferring(monkeypatch, client, h, doc, receipt, change)
    assert response.status_code == expected and "suggestions" not in response.json()
    assert not audits(admin, owner, "invoices.draft_released")
    if fault == "inactive":
        with admin.begin() as db:
            db.get(User, owner).is_active = True


def test_other_member_never_reaches_the_model(scenario, monkeypatch):
    from uuid import uuid4

    from app.manage import provision

    client, h, _, admin, _ = scenario
    doc = source(client, h)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)
    monkeypatch.setattr(
        answer_adapter, "select_invoice_lines", lambda *args: pytest.fail("Foreign dispatch")
    )
    slug = "synthetic-" + uuid4().hex
    with admin.begin() as db:
        provision(
            db,
            slug,
            "Synthetic other member",
            SYNTHETIC_PASSWORD,
            {"household_shared", "technical_admin"},
        )
    other = signin(client, slug)
    assert ask(client, other, doc, receipt).status_code == 403
    # Restore the owner's session for fixture cleanup.
    client.cookies.clear()


@pytest.mark.parametrize("phase", ["prepared", "released"])
def test_runtime_audit_failure_prevents_dispatch_or_release(
    scenario, runtime_engine, monkeypatch, phase
):
    client, h, _, admin, owner = scenario
    doc = source(client, h)
    receipt = prepare(client, h, doc)
    enabled(monkeypatch)
    calls = []

    def model(question, references):
        calls.append(True)
        return chosen(references)

    monkeypatch.setattr(answer_adapter, "select_invoice_lines", model)

    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO audit_events") and (
            "invoices.draft_" + phase in str(parameters)
        ):
            raise SQLAlchemyError("Synthetic draft audit failure")

    event.listen(runtime_engine, "before_cursor_execute", fail)
    try:
        response = ask(client, h, doc, receipt)
    finally:
        event.remove(runtime_engine, "before_cursor_execute", fail)
    assert response.status_code == 503 and "suggestions" not in response.json()
    assert bool(calls) == (phase == "released")
    assert not audits(admin, owner, "invoices.draft_released")
