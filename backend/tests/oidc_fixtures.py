"""Fixtures for spec 122 (provisional number): two synthetic parents, a technical operator, a fake provider."""

from types import SimpleNamespace

import pytest
from conftest import SYNTHETIC_PASSWORD
from oidc_support import (
    DESKTOP_AGENT,
    FakeProvider,
    configure,
    enroll,
    make_client,
    override,
    request_browser,
)

from app import identity, oidc_pairing
from app.auth_routes import get_db
from app.main import app
from app.manage import provision
from app.models import User

PARENT_A_SUBJECT = "synthetic-subject-parent-a"
PARENT_B_SUBJECT = "synthetic-subject-parent-b"
OUTSIDER_SUBJECT = "synthetic-subject-unlinked"


def account(db, slug):
    return db.query(User).filter_by(slug=slug).one()


@pytest.fixture
def provider(monkeypatch):
    fake = FakeProvider()
    configure(monkeypatch, fake)
    return fake


@pytest.fixture
def world(auth_store, provider):
    """Two existing parent accounts with the shared scope and their own private scope, and a technical operator."""
    override(auth_store)
    with auth_store.begin() as db:
        provision(
            db,
            "parent-a",
            "Synthetic Parent A",
            SYNTHETIC_PASSWORD,
            {"household_shared", "member_a_private"},
        )
        provision(
            db,
            "parent-b",
            "Synthetic Parent B",
            SYNTHETIC_PASSWORD,
            {"household_shared", "member_b_private"},
        )
        provision(db, "operator-t", "Synthetic Operator", SYNTHETIC_PASSWORD, {"technical_admin"})
    clients = []

    def browser(agent=DESKTOP_AGENT, source="198.51.100.10"):
        client = make_client(agent, source)
        client.__enter__()
        clients.append(client)
        return client

    def operate(action):
        """Run one operator step on the privileged connection (here: the test store)."""
        with auth_store.begin() as db:
            return action(db, identity.now_utc())

    def approve(client, slug, label):
        code = request_browser(client)
        return operate(
            lambda db, now: oidc_pairing.approve_browser(db, code, account(db, slug), label, now)
        ).id

    def pair(client, slug, subject, label, name=None):
        """Operator approves the browser, then links the account through an enrolment and the provider."""
        approve(client, slug, label)
        code = operate(lambda db, now: oidc_pairing.create_enrollment(db, account(db, slug), now))[
            0
        ]
        response = enroll(client, provider, code, subject, name)
        assert response.status_code == 200, response.text
        enrollment_id = operate(lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id)
        operate(lambda db, now: oidc_pairing.confirm_link(db, enrollment_id, False, now))

    yield SimpleNamespace(
        store=auth_store,
        provider=provider,
        browser=browser,
        operate=operate,
        approve=approve,
        pair=pair,
        account=lambda slug: operate(lambda db, now: account(db, slug).id),
    )
    for client in clients:
        client.__exit__(None, None, None)
    app.dependency_overrides.pop(get_db, None)
