"""Spec 126: only failures count, waits grow and end, approved browsers are separate, and the operator can unlock."""

import sys
from datetime import timedelta

import pytest
from conftest import SYNTHETIC_PASSWORD
from oidc_fixtures import PARENT_A_SUBJECT
from sqlalchemy import func, select

from app import identity, manage
from app.config import settings
from app.models import AuditEvent, AuthRateWindow, User

LOGIN = "/api/v1/auth/login"
SHARED_SOURCE = "198.51.100.77"


def login(client, slug="alice", password=SYNTHETIC_PASSWORD):
    return client.post(LOGIN, json={"slug": slug, "password": password})


@pytest.fixture
def clock(monkeypatch):
    start = identity.now_utc()
    state = {"now": start}
    monkeypatch.setattr(identity, "now_utc", lambda: state["now"])

    def forward(seconds):
        state["now"] += timedelta(seconds=seconds)

    return forward


def failures(store, key):
    with store() as db:
        return db.scalar(
            select(AuthRateWindow.attempts).where(AuthRateWindow.key == identity.digest(key))
        )


def test_the_wait_grows_and_stops_at_a_minute():
    waits = [identity.failure_wait(n).total_seconds() for n in range(12)]
    assert waits == [0, 0, 0, 0, 0, 5, 10, 20, 40, 60, 60, 60]


def test_successful_sign_ins_never_use_up_the_limit(auth_client, auth_store):
    for _ in range(12):
        assert login(auth_client).status_code == 200
    assert failures(auth_store, "account:alice") == 0
    assert failures(auth_store, "source:testclient") == 0


def test_a_success_clears_the_account_and_keeps_earlier_failures_of_the_address(
    auth_client, auth_store
):
    for _ in range(4):
        assert login(auth_client, password="wrong").status_code == 401
    assert login(auth_client).status_code == 200
    assert failures(auth_store, "account:alice") == 0
    assert failures(auth_store, "source:testclient") == 4


@pytest.mark.parametrize("slug", ["alice", "nobody"])
def test_each_wait_is_announced_and_ends_alike_for_known_and_unknown_accounts(
    auth_client, auth_store, clock, slug
):
    for _ in range(5):
        assert login(auth_client, slug, "wrong").status_code == 401
    for wait in (5, 10, 20, 40, 60, 60):
        refused = login(auth_client, slug, "wrong")
        assert refused.status_code == 429 and refused.headers["retry-after"] == str(wait)
        clock(wait - 1)
        assert login(auth_client, slug, "wrong").headers["retry-after"] == "1"
        clock(1)
        assert login(auth_client, slug, "wrong").status_code == 401
    # Refusals were not counted: five free or first failures and one after each of the six waits.
    assert failures(auth_store, "account:" + slug) == 11
    assert failures(auth_store, "source:testclient") == 11


def test_the_right_password_works_as_soon_as_the_wait_is_over(auth_client, clock):
    for _ in range(5):
        login(auth_client, password="wrong")
    assert login(auth_client).status_code == 429
    clock(5)
    assert login(auth_client).status_code == 200
    assert login(auth_client, password="wrong").status_code == 401  # free again
    assert login(auth_client).status_code == 200


def test_a_waiting_account_never_reaches_the_password_check(auth_client, monkeypatch, clock):
    for _ in range(5):
        login(auth_client, password="wrong")

    class Never:
        def verify(self, *_):
            raise AssertionError("hashing attempted")

    monkeypatch.setattr(identity, "_hasher", Never())
    assert login(auth_client).status_code == 429


def test_one_waiting_account_does_not_slow_another(auth_client, clock):
    for _ in range(6):
        login(auth_client, password="wrong")
    assert login(auth_client).status_code == 429
    assert login(auth_client, "bob").status_code == 200


def test_the_address_limit_covers_all_accounts_and_counts_no_refusal(
    auth_client, auth_store, monkeypatch, clock
):
    monkeypatch.setattr(identity, "PLACE_FAILURES", 6)
    for number in range(6):
        assert login(auth_client, f"guess-{number}", "wrong").status_code == 401
        clock(10)
    # The window opened with the first failure, 60 seconds ago, and the answer says what is left of it.
    for passed, left in ((0, "840"), (100, "740"), (739, "1")):
        clock(passed)
        refused = login(auth_client)
        assert refused.status_code == 429 and refused.headers["retry-after"] == left
    # Neither counter moved: no password was looked at.
    assert failures(auth_store, "source:testclient") == 6
    assert failures(auth_store, "account:alice") is None
    clock(1)
    assert login(auth_client).status_code == 200


def test_strangers_cannot_slow_an_approved_browser_and_its_cookie_opens_nothing(world):
    desktop = world.browser(source=SHARED_SOURCE)
    world.pair(desktop, "parent-a", PARENT_A_SUBJECT, "Desktop", "Synthetic Parent A")
    stranger = world.browser(source=SHARED_SOURCE)
    for _ in range(5):
        assert login(stranger, "parent-a", "wrong").status_code == 401
    assert login(stranger, "parent-a", "wrong").status_code == 429
    for _ in range(5):  # its own counter, which still limits it
        assert login(desktop, "parent-a", "wrong").status_code == 401
    assert login(desktop, "parent-a", "wrong").status_code == 429


def test_an_unapproved_or_invented_browser_cookie_keeps_the_shared_counter(world):
    from app.oidc_pairing import BROWSER_COOKIE

    for number in range(5):
        client = world.browser(source=SHARED_SOURCE)
        client.cookies.set(BROWSER_COOKIE, f"{number}" * 43)
        assert login(client, "parent-a", "wrong").status_code == 401
    assert login(world.browser(source=SHARED_SOURCE), "parent-a", "wrong").status_code == 429


def test_the_operator_can_unlock_one_account(auth_client, auth_store, monkeypatch):
    for slug in ("alice", "bob"):
        for _ in range(5):
            login(auth_client, slug, "wrong")
    with auth_store.begin() as db:
        db.add(
            AuthRateWindow(
                key="0" * 64, window_started_at=identity.now_utc() - timedelta(days=2), attempts=9
            )
        )
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(manage, "SessionLocal", auth_store)
    monkeypatch.setattr(
        sys, "argv", ["manage", "--environment", "test", "unlock", "--slug", "alice"]
    )
    manage.main()
    assert failures(auth_store, "account:alice") is None
    assert failures(auth_store, "account:bob") == 5
    with auth_store() as db:
        assert db.get(AuthRateWindow, "0" * 64) is None  # a day-old counter is swept as well
        alice = db.scalar(select(User.id).where(User.slug == "alice"))
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.event_type == "admin.login_unlocked",
                    AuditEvent.entity_id == str(alice),
                )
            )
            == 1
        )
    assert login(auth_client).status_code == 200
