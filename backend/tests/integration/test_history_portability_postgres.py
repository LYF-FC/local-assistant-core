"""Spec 089: history exports under the restricted runtime role. Synthetic data only."""

from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_notifications_postgres import enqueued

from app import notification_worker
from app import notifications as notes
from app.models import AuditEvent

pytestmark = pytest.mark.integration


def collect(client, headers, wanted):
    """Follow cursors; committed synthetic rows from other tests may share the scope."""
    after = None
    for _ in range(200):
        body = {"scope": "household_shared", "acknowledge_copy_limits": True, "after": after}
        response = client.post("/api/v1/approvals/export", headers=headers, json=body)
        assert response.status_code == 200, response.text
        page = response.json()
        for item in page["items"]:
            if item["id"] == wanted:
                return body, item
        after = page["next_cursor"]
        if after is None:
            break
    raise AssertionError("the approval is not in its scope's export")


def test_runtime_role_exports_approval_history_and_audits_it(scenario):
    client, headers, record, admin, user_id = scenario
    body, item = collect(client, headers, record["id"])
    assert item["payload_hash"] == record["payload_hash"] and "payload" not in item
    rendered = client.post(
        "/api/v1/approvals/export", headers=headers, json={**body, "format": "markdown"}
    )
    assert rendered.status_code == 200 and record["id"] in rendered.text
    with admin() as db:
        assert db.scalars(
            select(AuditEvent).where(
                AuditEvent.event_type == "approval.export",
                AuditEvent.initiator_id == str(user_id),
            )
        ).first()
    refused = client.post(
        "/api/v1/approvals/export",
        headers=headers,
        json={"scope": "member_b_private", "acknowledge_copy_limits": True},
    )
    assert refused.status_code == 403


def test_runtime_role_exports_notification_history(scenario, runtime_engine, monkeypatch):
    client, headers, admin = scenario[0], scenario[1], scenario[3]
    maker, _, _, _, delivery = enqueued(runtime_engine, scenario, monkeypatch)
    assert notification_worker.process(maker, delivery, notes.SyntheticChannel()) == "delivered"
    response = client.post(
        "/api/v1/notifications/export",
        headers=headers,
        json={
            "scope": delivery.scope_key,
            "delivery_id": str(delivery.id),
            "acknowledge_copy_limits": True,
        },
    )
    assert response.status_code == 200, response.text
    assert [i["operation"] for i in response.json()["items"]] == [
        "enqueued",
        "attempted",
        "delivered",
    ]
    with admin() as db:
        assert db.scalars(
            select(AuditEvent).where(
                AuditEvent.event_type == "notifications.export",
                AuditEvent.entity_id == str(delivery.id),
            )
        ).first()
    unknown = client.post(
        "/api/v1/notifications/export",
        headers=headers,
        json={
            "scope": delivery.scope_key,
            "delivery_id": str(uuid4()),
            "acknowledge_copy_limits": True,
        },
    )
    assert unknown.status_code == 404 and "items" not in unknown.json()


def test_audit_history_stays_unreadable_to_the_runtime_role(runtime_engine):
    """The matrix excludes audit history for this reason; a new grant must revisit it."""
    with runtime_engine.connect() as connection, pytest.raises(DBAPIError):
        connection.execute(text("SELECT id FROM public.audit_events LIMIT 1"))
