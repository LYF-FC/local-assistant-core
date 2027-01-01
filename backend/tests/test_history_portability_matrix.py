"""Spec 089: the history-portability matrix, checked against the registered operations.

Every record domain in the fixed registry either has an export route, exercised here except work
(covered by its own tests), or is listed in ``EXCLUDED`` with a written reason. Server-rendered Markdown is checked where it
exists and listed as a gap where it does not. Synthetic data only.
"""

from contextlib import ExitStack
from datetime import timedelta
from uuid import uuid4

import mvp_leakage_support as lk
import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_approvals import signin
from test_notifications import clock, delivered_reminder  # noqa: F401 (pytest fixture)

from app import identity, notification_worker
from app import notifications as notes
from app.manage import provision
from app.models import (
    Approval,
    AuditEvent,
    NotificationDelivery,
    NotificationDeliveryEvent,
)

REGISTRY = (
    "approvals", "audit", "notifications", "memory", "tasks", "calendar", "documents", "email",
    "finance", "invoices", "reminders", "routines", "work",
)  # fmt: skip

# domain -> (method, registered path, leakage adapter, adapter method)
EXPORTS = {
    "approvals": ("POST", "/api/v1/approvals/export", "approvals", "export"),
    "notifications": ("POST", "/api/v1/notifications/export", None, None),
    "memory": ("GET", "/api/v1/memory/export", "memory", "export"),
    "tasks": ("POST", "/api/v1/tasks/export", "tasks", "export"),
    "calendar": ("POST", "/api/v1/calendars/{identifier}/export", "calendars", "export_one"),
    "documents": ("POST", "/api/v1/documents/export", "documents", "export"),
    "email": ("POST", "/api/v1/email-intake/{identifier}/export", "email-intake", "export_one"),
    "finance": ("POST", "/api/v1/finance/export", "finance", "export"),
    "invoices": ("POST", "/api/v1/invoices/{identifier}/export", "invoices", "export_one"),
    "reminders": ("POST", "/api/v1/reminders/export", "reminders", "export"),
    "routines": ("POST", "/api/v1/routines/{identifier}/export", "routines", "export_one"),
    "work": ("POST", "/api/v1/work/workspaces/{workspace_id}/notes/export", None, None),
}
EXCLUDED = {
    "audit": (
        "blocked, owner decision needed: the restricted runtime role is INSERT-only on audit_events "
        "(migration 0037, app/runtime_role.py), so an export needs a reviewed migration or a new grant"
    ),
}
SERVER_MARKDOWN = {"approvals", "notifications", "finance"}
MARKDOWN_GAPS = {
    domain: "open CORE-03 gap: this export predates spec 089 and the server returns JSON only"
    for domain in (
        "memory",
        "tasks",
        "calendar",
        "documents",
        "email",
        "invoices",
        "reminders",
        "routines",
        "work",
    )
}
# Exports that carry current records only. Their history is readable through /history routes only.
HISTORY_GAPS = {
    domain: "open CORE-03 gap: the export carries current records, not their history"
    for domain in ("memory", "tasks", "documents", "reminders")
}
# Export routes and route families that are not one of the registry's record domains.
OUTSIDE = {
    "/api/v1/installation/export": "a setup template, not a household record history",
    "/api/v1/finance/{identifier}/export": "the per-record form of the finance export above",
    "/api/v1/care/export": "parent-only childcare journal download (spec 121), outside the spec 089 registry",
}
OUTSIDE_FAMILIES = {
    "answers": "computed answers; nothing is stored",
    "document-answers": "computed answers; nothing is stored",
    "context": "a computed view over memory, which is exported",
    "discovery": "computed views and notes stored as memory records, which are exported",
    "speech": "disabled; stores nothing",
    "auth": "identity and sessions, not household history",
    "operations": "computed observations; stored recovery observations have no export",
    "installation": "configuration, not household history",
    "health": "liveness",
    "live": "liveness",
    "system": "disabled; returns nothing",
    "filing": "open gap outside the spec 089 registry: stored filing executions have no export",
    "jobs": "open gap outside the spec 089 registry: stored synthetic jobs have no export",
    "childcare-model": "configuration: which local model reads the journal (spec 143), not household history",
    "care": "outside the spec 089 registry: the parent-only childcare journal has its own parent-only export, /api/v1/care/export (spec 121 S1); erase and retention stay open (Q5)",
    "needs": "open gap outside the spec 089 registry: stored candidate choices have no export",
    "policy": "open gap outside the spec 089 registry: stored connector permissions have no export",
}
FAMILY = {"calendars": "calendar", "email-intake": "email"}


@pytest.fixture
def world(auth_client, auth_store):
    with ExitStack() as stack:
        env = lk.support.sqlite_environment(auth_store, stack)
        built = lk.build_world(env)
        yield built
        lk.cleanup(built)


def test_every_registry_domain_has_an_export_or_a_written_exclusion():
    registered = lk.registered_operations()
    assert set(EXPORTS) | set(EXCLUDED) == set(REGISTRY)
    assert not set(EXPORTS) & set(EXCLUDED)
    for domain, (method, path, _, _) in EXPORTS.items():
        assert (method, path) in registered, domain
    assert all(len(reason) > 30 for reason in EXCLUDED.values())
    assert SERVER_MARKDOWN | set(MARKDOWN_GAPS) == set(EXPORTS)
    assert not SERVER_MARKDOWN & set(MARKDOWN_GAPS)
    assert set(HISTORY_GAPS) <= set(EXPORTS)


def test_no_registered_route_family_or_export_is_unaccounted_for():
    registered = lk.registered_operations()
    claimed = {path for _, path, _, _ in EXPORTS.values()} | set(OUTSIDE)
    assert {p for _, p in registered if p.endswith("/export")} <= claimed
    families = {path.split("/")[3] for _, path in registered}
    assert {FAMILY.get(f, f) for f in families} <= set(REGISTRY) | set(OUTSIDE_FAMILIES)
    # An audit read route must not appear while the matrix says there is none.
    assert not [p for _, p in registered if p.startswith("/api/v1/audit")]


@pytest.mark.parametrize("domain", sorted(d for d, e in EXPORTS.items() if e[2]))
def test_export_is_versioned_json_carrying_the_record_identifier(world, domain):
    _, _, name, method = EXPORTS[domain]
    adapter = lk.ADAPTERS[name]
    rec = lk.make(world, adapter, lk.OWNER, adapter.private_scope, lk.mark("port-"))
    owner = world.callers[lk.OWNER]
    if method == "export":
        response = adapter.export(owner, rec.scope)
    else:
        response = adapter.export_one(owner, rec)
    assert response.status_code == 200, response.text[:300]
    assert response.json()["schema_version"] >= 1
    assert rec.id in response.text
    # A caller without the scope grant gets that surface's own documented denial.
    stranger = world.callers[lk.STRANGER]
    if method == "export":
        refused = adapter.export(stranger, rec.scope)
        expected = adapter.scope_denied_list
    else:
        refused = adapter.export_one(stranger, rec)
        expected = adapter.scope_denied
    assert refused.status_code == (200 if expected == "empty" else expected)
    assert rec.id not in refused.text


def approvals_export(client, headers, scope="household_shared", **extra):
    body = {"scope": scope, "acknowledge_copy_limits": True, **extra}
    return client.post("/api/v1/approvals/export", headers=headers, json=body)


SECRET = "synthetic-secret-payload-value"
APPROVAL_KEYS = {
    "id", "scope", "action_type", "policy_version", "payload_hash", "status", "effective_status",
    "requested_at", "expires_at", "resolved_at", "consumed_at", "requested_by_you",
    "approved_by_you", "source",
}  # fmt: skip


def new_approval(client, headers):
    response = client.post(
        "/api/v1/approvals",
        headers=headers,
        json={"scope": "household_shared", "payload": {"password": SECRET}},
    )
    assert response.status_code == 201
    return response.json()


def test_approval_export_holds_every_state_in_a_stable_schema(auth_client, auth_store):
    h = signin(auth_client)
    pending, cancelled, lapsed = (new_approval(auth_client, h) for _ in range(3))
    done = auth_client.post(
        f"/api/v1/approvals/{cancelled['id']}/cancel",
        headers=h,
        json={k: cancelled[k] for k in ("payload_hash", "policy_version")},
    )
    assert done.status_code == 200
    with auth_store.begin() as db:
        for row in db.scalars(select(Approval)):
            if str(row.id) == lapsed["id"]:
                row.expires_at = identity.now_utc() - timedelta(seconds=1)
    response = approvals_export(auth_client, h)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="butler-approvals-v1.json"'
    )
    page = response.json()
    assert set(page) == {
        "schema_version", "mode", "checked_at", "scope", "page_limit", "managed_copy", "items",
        "next_cursor",
    }  # fmt: skip
    assert page["schema_version"] == 1 and page["managed_copy"] is False
    rows = {item["id"]: item for item in page["items"]}
    assert all(set(item) == APPROVAL_KEYS for item in rows.values())
    assert rows[pending["id"]]["effective_status"] == "pending"
    assert rows[cancelled["id"]]["status"] == "cancelled" and rows[cancelled["id"]]["resolved_at"]
    # Reported as lapsed without rewriting the stored row.
    assert rows[lapsed["id"]]["status"] == "pending"
    assert rows[lapsed["id"]]["effective_status"] == "expired"
    assert rows[pending["id"]]["requested_at"].endswith("+00:00")
    assert rows[pending["id"]]["source"] == f"/api/v1/approvals/{pending['id']}"
    assert SECRET not in response.text

    text = approvals_export(auth_client, h, format="markdown")
    assert text.headers["content-type"].startswith("text/markdown")
    assert text.headers["content-disposition"].endswith('"butler-approvals-v1.md"')
    assert text.headers["cache-control"] == "no-store"
    assert text.text.startswith("# Approval history — unmanaged copy")
    for item in rows.values():
        assert item["id"] in text.text and item["payload_hash"] in text.text
        assert item["source"] in text.text
    assert SECRET not in text.text

    with auth_store() as db:
        events = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type == "approval.export"))
        )
    assert [e.metadata_json for e in events] == [{"returned": 3}, {"returned": 3}]


def test_approval_export_is_paged(auth_client):
    h = signin(auth_client)
    made = {new_approval(auth_client, h)["id"] for _ in range(26)}
    first = approvals_export(auth_client, h).json()
    assert len(first["items"]) == 25 and first["next_cursor"]
    second = approvals_export(auth_client, h, after=first["next_cursor"]).json()
    assert second["next_cursor"] is None
    assert {i["id"] for i in first["items"] + second["items"]} == made


def test_exports_require_explicit_acknowledgement(auth_client):
    h = signin(auth_client)
    for value in (False, "true", 1, None):
        body = {"scope": "household_shared", "acknowledge_copy_limits": value}
        refused = auth_client.post("/api/v1/approvals/export", headers=h, json=body)
        assert refused.status_code == 422
        body["delivery_id"] = str(uuid4())
        refused = auth_client.post("/api/v1/notifications/export", headers=h, json=body)
        assert refused.status_code == 422


def notification_export(client, headers, delivery, **extra):
    body = {
        "scope": "household_shared",
        "delivery_id": delivery,
        "acknowledge_copy_limits": True,
        **extra,
    }
    return client.post("/api/v1/notifications/export", headers=headers, json=body)


def delivered(client, store, clock, headers):  # noqa: F811
    delivered_reminder(client, store, clock, headers)
    assert notification_worker.run_once(notes.SyntheticChannel(), store)["delivered"] == 1
    with store() as db:
        return str(db.scalar(select(NotificationDelivery.id)))


def test_notification_export_is_versioned_json_and_markdown_with_source_links(
    auth_client,
    auth_store,
    clock,  # noqa: F811
):
    h = signin(auth_client)
    delivery = delivered(auth_client, auth_store, clock, h)
    response = notification_export(auth_client, h, delivery)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == (
        'attachment; filename="butler-notifications-v1.json"'
    )
    page = response.json()
    assert page["schema_version"] == 1 and page["managed_copy"] is False
    assert [i["operation"] for i in page["items"]] == ["enqueued", "attempted", "delivered"]
    for item in page["items"]:
        assert item["id"] == delivery and item["scope"] == "household_shared"
        assert item["recorded_at"].endswith("+00:00")
        assert item["source"]["delivery_id"] == delivery
        assert item["source"]["reminder_id"] == item["snapshot"]["reminder_id"]
    assert "synthetic:" not in response.text  # the recipient alias is not released
    text = notification_export(auth_client, h, delivery, format="markdown")
    assert text.headers["content-type"].startswith("text/markdown")
    assert text.text.startswith("# Notification history — unmanaged copy")
    assert delivery in text.text and page["items"][0]["source"]["reminder_id"] in text.text
    # The existing history route keeps its shape.
    plain = auth_client.post(
        "/api/v1/notifications/history",
        headers=h,
        json={"scope": "household_shared", "delivery_id": delivery},
    ).json()
    assert set(plain) == {"schema_version", "delivery_id", "items", "next_cursor"}
    assert set(plain["items"][0]) == {"revision", "operation", "recorded_at", "snapshot"}


def test_notification_export_scope_denial_parity(auth_client, auth_store, clock):  # noqa: F811
    h = signin(auth_client)
    delivery = delivered(auth_client, auth_store, clock, h)
    assert notification_export(auth_client, {"X-CSRF-Token": "wrong"}, delivery).status_code == 403
    with auth_store.begin() as db:
        provision(db, "carol", "Synthetic Carol", SYNTHETIC_PASSWORD, {"household_shared"})
    carol = signin(auth_client, "carol")
    foreign = notification_export(auth_client, carol, delivery)
    missing = notification_export(auth_client, carol, str(uuid4()))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json() and delivery not in foreign.text
    bob = signin(auth_client, "bob")  # no household_shared grant
    refused = notification_export(auth_client, bob, delivery, format="markdown")
    assert refused.status_code == 403 and delivery not in refused.text
    auth_client.cookies.clear()
    assert notification_export(auth_client, bob, delivery).status_code == 401


def test_markdown_values_stay_inert():
    from app import history_export

    text = history_export.markdown("T", {"items": [{"id": "a`\n# injected <b>"}]})
    assert "- id: `a' # injected <b>`" in text
    assert "\n# injected" not in text


def test_other_member_sees_no_identifiers(auth_client, auth_store):
    h = signin(auth_client)
    made = new_approval(auth_client, h)
    binding = {k: made[k] for k in ("payload_hash", "policy_version")}
    url = f"/api/v1/approvals/{made['id']}/decide"
    assert (
        auth_client.post(url, headers=h, json={"decision": "approve", **binding}).status_code == 200
    )
    with auth_store.begin() as db:
        provision(db, "carol", "Synthetic Carol", SYNTHETIC_PASSWORD, {"household_shared"})
        alice = str(db.scalar(select(Approval.approved_by)))
        db.scalar(select(Approval)).expires_at = identity.now_utc() - timedelta(seconds=1)
    response = approvals_export(auth_client, signin(auth_client, "carol"))
    (row,) = response.json()["items"]
    assert row["requested_by_you"] is False and row["approved_by_you"] is False
    assert row["status"] == "approved" and row["effective_status"] == "expired"
    assert alice not in response.text


def test_notification_export_pages_and_audits(auth_client, auth_store, clock):  # noqa: F811
    h = signin(auth_client)
    delivery = delivered(auth_client, auth_store, clock, h)
    with auth_store.begin() as db:
        last = db.scalar(
            select(NotificationDeliveryEvent).order_by(NotificationDeliveryEvent.revision.desc())
        )
        for revision in range(last.revision + 1, 28):
            db.add(
                NotificationDeliveryEvent(
                    delivery_id=last.delivery_id,
                    owner_id=last.owner_id,
                    revision=revision,
                    operation=last.operation,
                    recorded_at=last.recorded_at,
                    snapshot=last.snapshot,
                )
            )
    first = notification_export(auth_client, h, delivery).json()
    assert len(first["items"]) == 25 and first["next_cursor"] == 25
    second = notification_export(auth_client, h, delivery, after=25).json()
    assert [i["revision"] for i in second["items"]] == [26, 27] and second["next_cursor"] is None
    with auth_store() as db:
        events = list(
            db.scalars(select(AuditEvent).where(AuditEvent.event_type == "notifications.export"))
        )
    assert [(e.entity_id, e.result_status) for e in events] == [(delivery, "success")] * 2


def test_audit_failure_releases_nothing(auth_client, auth_store, clock, monkeypatch):  # noqa: F811
    h = signin(auth_client)
    made = new_approval(auth_client, h)
    delivery = delivered(auth_client, auth_store, clock, h)
    real = identity.audit

    def broken(db, event, *args, **kwargs):
        if event.endswith(".export"):
            raise SQLAlchemyError("synthetic audit failure")
        return real(db, event, *args, **kwargs)

    monkeypatch.setattr(identity, "audit", broken)
    for kind in ("json", "markdown"):
        for response, secret in (
            (approvals_export(auth_client, h, format=kind), made["id"]),
            (notification_export(auth_client, h, delivery, format=kind), delivery),
        ):
            assert response.status_code == 503 and secret not in response.text
            assert "content-disposition" not in response.headers
