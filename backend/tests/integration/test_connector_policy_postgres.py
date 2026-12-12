"""Spec 102 on PostgreSQL: runtime grants, database constraints and the gate under the real role.

Runs in the disposable PostgreSQL suite.
"""

from uuid import uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

from app import policy
from app.manage import provision
from app.models import Approval, User
from app.notification_worker import lock_owner

pytestmark = pytest.mark.integration

INSERT = (
    "INSERT INTO public.connector_policies (id, person_id, connector, action_class, granted_at) "
    "VALUES (gen_random_uuid(), :person, :connector, :action_class, now())"
)


def test_runtime_role_can_select_insert_update_but_not_delete_or_truncate(
    postgres_engine, runtime_engine
):
    with postgres_engine.connect() as connection:
        for privilege, expected in [
            ("SELECT", True),
            ("INSERT", True),
            ("UPDATE", True),
            ("DELETE", False),
            ("TRUNCATE", False),
        ]:
            assert (
                connection.scalar(
                    text(
                        "SELECT has_table_privilege('butler_runtime','public.connector_policies',:p)"
                    ),
                    {"p": privilege},
                )
                is expected
            )
    for statement in (
        "DELETE FROM public.connector_policies",
        "TRUNCATE public.connector_policies",
    ):
        with pytest.raises(DBAPIError, match="permission denied"), runtime_engine.begin() as c:
            c.execute(text(statement))


@pytest.mark.parametrize(
    "change,constraint",
    [
        ({"connector": "Not A Name"}, "ck_connector_policy_name"),
        ({"action_class": "delete"}, "ck_connector_policy_class"),
    ],
)
def test_database_refuses_rows_outside_the_contract(scenario, runtime_engine, change, constraint):
    _, _, _, _, uid = scenario
    values = {"person": uid, "connector": "synthetic_stub", "action_class": "read", **change}
    with pytest.raises(IntegrityError, match=constraint), runtime_engine.begin() as connection:
        connection.execute(text(INSERT), values)


def test_the_gate_consumes_one_approval_under_the_runtime_role(scenario, runtime_engine):
    client, h, _, admin, uid = scenario
    runtime = sessionmaker(bind=runtime_engine, expire_on_commit=False)

    def authorize():
        with runtime.begin() as db:
            owner, granted = lock_owner(db, uid, "household_shared")
            assert granted and isinstance(owner, User)
            return policy.authorize_send(
                db, owner, "household_shared", "synthetic_stub", ["effect"]
            )

    assert authorize() is False  # empty policy
    body = {"connector": "synthetic_stub", "action_class": "external_send"}
    # The sender cannot grant it to themselves; an administrator designates them.
    assert client.post("/api/v1/policy/grant", headers=h, json=body).status_code == 403
    assert authorize() is False
    slug = "synthetic-admin-" + uuid4().hex
    with admin() as db:
        sender = db.get(User, uid).slug
        provision(db, slug, "Synthetic Administrator", SYNTHETIC_PASSWORD, {"technical_admin"})
        db.commit()
    login = client.post("/api/v1/auth/login", json={"slug": slug, "password": SYNTHETIC_PASSWORD})
    assert login.status_code == 200
    designated = {**body, "person_id": str(uid)}
    granted = client.post(
        "/api/v1/policy/grant",
        headers={"X-CSRF-Token": login.json()["csrf_token"]},
        json=designated,
    )
    assert granted.status_code == 200
    login = client.post("/api/v1/auth/login", json={"slug": sender, "password": SYNTHETIC_PASSWORD})
    h = {"X-CSRF-Token": login.json()["csrf_token"]}
    assert authorize() is False  # records the pending approval
    with admin() as db:
        (record,) = db.scalars(
            select(Approval).where(
                Approval.action_type == policy.APPROVAL_ACTION,
                Approval.requested_by == str(uid),
            )
        ).all()
    decision = client.post(
        f"/api/v1/approvals/{record.id}/decide",
        headers=h,
        json={
            "decision": "approve",
            "payload_hash": record.payload_hash,
            "policy_version": record.policy_version,
        },
    )
    assert decision.status_code == 200
    assert authorize() is True
    with admin() as db:
        assert db.get(Approval, record.id).status == "consumed"
    assert client.post("/api/v1/policy/revoke", headers=h, json=body).status_code == 200
    assert authorize() is False
