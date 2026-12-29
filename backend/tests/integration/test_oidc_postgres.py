"""Spec 122 (provisional number) on a disposable PostgreSQL: migration 0058_oidc_pairing, seals, grants, races.

Not run in the A3 sessions that wrote it (no PostgreSQL or Docker there). Every test uses the fresh-database ``ws`` or
``fresh_database`` fixtures: links, enrolments and browsers can never be deleted (the seal triggers forbid it),
and audit rows can never be deleted, so none of them may reach the shared migrated database, whose later
downgrade tests would then refuse. The provider is the in-process fake from ``oidc_support`` (no socket); the
database is real, and every web step runs on the restricted ``butler_runtime`` role.
"""

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import SYNTHETIC_PASSWORD
from oidc_support import (
    CALLBACK,
    FakeProvider,
    configure,
    enroll,
    make_client,
    request_browser,
    sign_in,
)
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app import identity, oidc_pairing
from app.models import (
    AuditEvent,
    AuthSession,
    OidcBrowser,
    OidcEnrollment,
    OidcLink,
    OidcSession,
    User,
)

pytestmark = pytest.mark.integration

BACKEND = Path(__file__).resolve().parents[2]
HEAD = "0063_care_food_decisions"  # the migration head; the change here is 0058
PREVIOUS = "0057_care_journal"
SUBJECT_A = "synthetic-subject-parent-a"
SUBJECT_B = "synthetic-subject-parent-b"
TABLES = ("oidc_links", "oidc_enrollments", "oidc_browsers", "oidc_transactions", "oidc_sessions")


def alembic(name, *args):
    return subprocess.run(
        ["alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "BUTLER_POSTGRES_DB": name},
        capture_output=True,
        text=True,
        check=False,
    )


def scalar(engine, statement, **values):
    with engine.connect() as connection:
        return connection.scalar(text(statement), values)


def owner_step(ws, action):
    with ws.db.owner.begin() as db:
        return action(db, identity.now_utc())


def slug_id(ws, slug):
    with ws.db.owner() as db:
        return db.scalar(select(User.id).where(User.slug == slug))


@pytest.fixture
def provider(monkeypatch):
    fake = FakeProvider()
    configure(monkeypatch, fake)
    return fake


@pytest.fixture
def parents(ws):
    """Two more existing accounts on the fresh database, provisioned by the owner connection."""
    from app.manage import provision

    with ws.db.owner.begin() as db:
        provision(
            db,
            "pg-parent-a",
            "Synthetic PG Parent A",
            SYNTHETIC_PASSWORD,
            {"household_shared", "member_a_private"},
        )
        provision(
            db,
            "pg-parent-b",
            "Synthetic PG Parent B",
            SYNTHETIC_PASSWORD,
            {"household_shared", "member_b_private"},
        )


def link_parent(ws, client, provider, slug, subject, label, approved_ago=timedelta(0)):
    """Approve the browser ``approved_ago`` in the past (the start of its 180 days), then link the account."""
    code = request_browser(client)
    owner_step(
        ws,
        lambda db, now: oidc_pairing.approve_browser(
            db, code, db.scalar(select(User).where(User.slug == slug)), label, now - approved_ago
        ),
    )
    enrolment, _ = owner_step(
        ws,
        lambda db, now: oidc_pairing.create_enrollment(
            db, db.scalar(select(User).where(User.slug == slug)), now
        ),
    )
    assert enroll(client, provider, enrolment, subject, slug).status_code == 200
    pending = owner_step(ws, lambda db, now: oidc_pairing.pending_pairings(db))
    enrollment_id = next(row.id for row, user in pending if user.slug == slug)
    owner_step(ws, lambda db, now: oidc_pairing.confirm_link(db, enrollment_id, False, now))


# --- schema, grants and seals --------------------------------------------------------------------------------


def test_head_and_schema_check(ws):
    assert scalar(ws.db.owner_engine, "SELECT version_num FROM alembic_version") == HEAD
    checked = alembic(ws.db.name, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_the_runtime_grants_are_exactly_the_proposed_ones(ws):
    engine = ws.db.owner_engine
    table = {
        "oidc_links": {"SELECT"},
        "oidc_enrollments": {"SELECT"},
        "oidc_browsers": {"SELECT", "INSERT"},
        "oidc_transactions": {"SELECT", "INSERT"},
        "oidc_sessions": {"SELECT", "INSERT"},
    }
    for name, granted in table.items():
        for privilege in (
            "SELECT",
            "INSERT",
            "UPDATE",
            "DELETE",
            "TRUNCATE",
            "REFERENCES",
            "TRIGGER",
        ):
            allowed = scalar(
                engine,
                "SELECT has_table_privilege('butler_runtime', :t, :p)",
                t=f"public.{name}",
                p=privilege,
            )
            assert allowed is (privilege in granted), (name, privilege)
    columns = {
        "oidc_enrollments": {
            "state",
            "pending_issuer",
            "pending_subject",
            "pending_hint",
            "recorded_at",
        },
        "oidc_transactions": {"consumed_at", "code_verifier"},
        # Owner decision O7: the one column a sign-in renews, and nothing else of a browser.
        "oidc_browsers": {"last_signin_at"},
    }
    for name, writable in columns.items():
        every = scalar(
            engine,
            "SELECT array_agg(column_name::text) FROM information_schema.columns WHERE table_name = :t",
            t=name,
        )
        for column in every:
            allowed = scalar(
                engine,
                "SELECT has_column_privilege('butler_runtime', :t, :c, 'UPDATE')",
                t=f"public.{name}",
                c=column,
            )
            assert allowed is (column in writable), (name, column)
    for name in ("oidc_links", "oidc_sessions"):
        for column in scalar(
            engine,
            "SELECT array_agg(column_name::text) FROM information_schema.columns WHERE table_name = :t",
            t=name,
        ):
            assert not scalar(
                engine,
                "SELECT has_column_privilege('butler_runtime', :t, :c, 'UPDATE')",
                t=f"public.{name}",
                c=column,
            )
    for name in TABLES:
        # No grant to PUBLIC (grantee 0) on any of them.
        assert scalar(
            engine,
            "SELECT NOT EXISTS (SELECT 1 FROM pg_class c, aclexplode(c.relacl) a "
            "WHERE c.oid = CAST(:t AS regclass) AND a.grantee = 0)",
            t=f"public.{name}",
        ), name


def test_the_runtime_role_cannot_create_a_link_approve_a_browser_or_open_an_enrolment(ws, parents):
    user = slug_id(ws, "pg-parent-a")
    now = identity.now_utc()
    with ws.db.runtime() as db:
        with pytest.raises(DBAPIError, match="permission denied"):
            db.execute(
                text(
                    "INSERT INTO oidc_links (id, user_id, issuer, subject, created_at) "
                    "VALUES (gen_random_uuid(), :u, 'https://idp.example.test', 'self-linked', :n)"
                ),
                {"u": user, "n": now},
            )
        db.rollback()
        with pytest.raises(DBAPIError, match="permission denied"):
            db.execute(
                text(
                    "INSERT INTO oidc_enrollments (id, user_id, environment, code_hash, state, created_at, expires_at) "
                    "VALUES (gen_random_uuid(), :u, 'test', repeat('a', 64), 'open', :n, :n)"
                ),
                {"u": user, "n": now},
            )
        db.rollback()
        with pytest.raises(DBAPIError, match="permission denied"):
            db.execute(text("UPDATE oidc_browsers SET state = 'approved'"))
        db.rollback()
        for statement in (
            "DELETE FROM oidc_links",
            "TRUNCATE oidc_browsers",
            "DELETE FROM oidc_sessions",
        ):
            with pytest.raises(DBAPIError, match="permission denied"):
                db.execute(text(statement))
            db.rollback()


def test_the_seals_hold_even_for_the_owner_connection(ws, parents):
    a, b = slug_id(ws, "pg-parent-a"), slug_id(ws, "pg-parent-b")
    now = identity.now_utc()
    with ws.db.owner.begin() as db:
        link = OidcLink(
            user_id=a, issuer="https://idp.example.test", subject="seal-subject", created_at=now
        )
        db.add(link)
        db.flush()
        link_id = link.id
    engine = ws.db.owner_engine

    def refused(statement, **values):
        with (
            pytest.raises(
                DBAPIError, match="sealed|immutable|only be revoked|transition|starts|foreign key"
            ),
            engine.begin() as connection,
        ):
            connection.execute(text(statement), values)

    refused("DELETE FROM oidc_links")
    refused("TRUNCATE oidc_links")  # referenced by a foreign key, so refused even before the seal
    refused("TRUNCATE oidc_links CASCADE")  # the seal itself, which fires for every cascaded table
    refused("UPDATE oidc_links SET subject = 'changed' WHERE id = :i", i=link_id)
    refused("UPDATE oidc_links SET user_id = :b WHERE id = :i", i=link_id, b=b)
    refused(
        "UPDATE oidc_links SET revoked_at = NULL WHERE id = :i", i=link_id
    )  # not revoked yet: no change allowed
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE oidc_links SET revoked_at = :n WHERE id = :i"), {"i": link_id, "n": now}
        )
    refused("UPDATE oidc_links SET revoked_at = now() WHERE id = :i", i=link_id)  # only once
    # The partial unique indexes: a revoked link frees its subject and account.
    with ws.db.owner.begin() as db:
        db.add(
            OidcLink(
                user_id=a, issuer="https://idp.example.test", subject="seal-subject", created_at=now
            )
        )
    with pytest.raises(IntegrityError), ws.db.owner.begin() as db:
        db.add(
            OidcLink(
                user_id=b,
                issuer="https://idp.example.test",
                subject="seal-subject",
                created_at=now,
            )
        )
    with pytest.raises(IntegrityError), ws.db.owner.begin() as db:
        db.add(
            OidcLink(
                user_id=a, issuer="https://idp.example.test", subject="another", created_at=now
            )
        )
    # Browsers: only pending without an account at insert; a closed set of transitions; never deleted.
    refused(
        "INSERT INTO oidc_browsers (id, cookie_hash, pairing_code, user_id, label, state, created_at, expires_at, approved_at) "
        "VALUES (gen_random_uuid(), repeat('b', 64), 'SEALTEST', :a, 'x', 'approved', now(), now(), now())",
        a=a,
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO oidc_browsers (id, cookie_hash, pairing_code, state, created_at, expires_at) "
                "VALUES (gen_random_uuid(), repeat('c', 64), 'SEALTES2', 'pending', now(), now() + interval '1 hour')"
            )
        )
    refused("UPDATE oidc_browsers SET pairing_code = 'CHANGED00' WHERE pairing_code = 'SEALTES2'")
    refused("UPDATE oidc_browsers SET state = 'pending' WHERE pairing_code = 'SEALTES2'")
    refused("DELETE FROM oidc_browsers")
    refused("TRUNCATE oidc_browsers")
    refused("TRUNCATE oidc_browsers CASCADE")
    # Enrolments: start open, closed transitions, never deleted.
    refused(
        "INSERT INTO oidc_enrollments (id, user_id, environment, code_hash, state, created_at, expires_at) "
        "VALUES (gen_random_uuid(), :a, 'test', repeat('d', 64), 'confirmed', now(), now())",
        a=a,
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO oidc_enrollments (id, user_id, environment, code_hash, state, created_at, expires_at) "
                "VALUES (gen_random_uuid(), :a, 'test', repeat('e', 64), 'open', now(), now() + interval '1 hour')"
            ),
            {"a": a},
        )
    refused("UPDATE oidc_enrollments SET state = 'confirmed' WHERE code_hash = repeat('e', 64)")
    refused(
        "UPDATE oidc_enrollments SET code_hash = repeat('f', 64) WHERE code_hash = repeat('e', 64)"
    )
    refused("DELETE FROM oidc_enrollments")
    refused("TRUNCATE oidc_enrollments")
    refused("TRUNCATE oidc_enrollments CASCADE")


def test_a_transaction_is_consumed_once_and_its_identity_is_fixed(ws):
    with ws.db.runtime.begin() as db:
        _, browser = oidc_pairing.request_browser(db, identity.now_utc())
        begun = oidc_pairing.begin_transaction(
            db, "login", identity.now_utc(), browser=browser, pkce=True
        )
    engine = ws.db.owner_engine
    for statement in (
        "UPDATE oidc_transactions SET nonce_hash = repeat('0', 64)",
        "UPDATE oidc_transactions SET expires_at = expires_at + interval '1 day'",
        "UPDATE oidc_transactions SET consumed_at = NULL",
        "UPDATE oidc_transactions SET consumed_at = now()",  # verifier still set: must be cleared with it
    ):
        with (
            pytest.raises(DBAPIError, match="immutable|consumed once"),
            engine.begin() as connection,
        ):
            connection.execute(text(statement))
    with ws.db.runtime.begin() as db:
        used = oidc_pairing.consume_transaction(db, begun.state, begun.cookie, identity.now_utc())
    assert not isinstance(used, str) and used.verifier == begun.verifier
    with ws.db.runtime.begin() as db:
        assert (
            oidc_pairing.consume_transaction(db, begun.state, begun.cookie, identity.now_utc())
            == "state_replayed"
        )
    assert scalar(engine, "SELECT code_verifier IS NULL FROM oidc_transactions") is True


# --- the real flow on the restricted role ----------------------------------------------------------------------


def test_sign_in_on_the_restricted_role_and_every_denial(ws, parents, provider):
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    phone = make_client("SyntheticPhone/1.0", "198.51.100.20")
    stranger = make_client("SyntheticStranger/1.0", "198.51.100.30")
    with laptop, phone, stranger:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        link_parent(ws, phone, provider, "pg-parent-b", SUBJECT_B, "Phone B")
        assert sign_in(laptop, provider, SUBJECT_A).status_code == 303
        assert sign_in(phone, provider, SUBJECT_B).status_code == 303
        assert laptop.get("/api/v1/auth/me").json()["display_name"] == "Synthetic PG Parent A"
        assert laptop.get("/api/v1/auth/scopes/member_b_private").status_code == 403
        assert laptop.get("/api/v1/auth/scopes/technical_admin").status_code == 403
        # Valid provider account, nothing linked: nothing is created.
        users = scalar(ws.db.owner_engine, "SELECT count(*) FROM users")
        assert sign_in(stranger, provider, "synthetic-subject-unlinked").status_code == 403
        assert scalar(ws.db.owner_engine, "SELECT count(*) FROM users") == users
        # An unapproved browser and a browser approved for the other account are refused.
        assert stranger.get("/api/v1/auth/oidc/login").status_code == 403
        assert sign_in(laptop, provider, SUBJECT_B).status_code == 403
        # The labelled sessions exist and every one belongs to an approved browser of its own account.
        assert (
            scalar(
                ws.db.owner_engine,
                "SELECT count(*) FROM oidc_sessions s JOIN auth_sessions a ON a.id = s.session_id "
                "JOIN oidc_links l ON l.id = s.link_id JOIN oidc_browsers b ON b.id = s.browser_id "
                "WHERE a.user_id = l.user_id AND b.user_id = l.user_id AND b.state = 'approved'",
            )
            == 2
        )


def test_revocation_survives_a_restart_and_provider_loss_fails_closed(ws, parents, provider):
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    with laptop:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        assert sign_in(laptop, provider, SUBJECT_A).status_code == 303
        provider.down = True
        assert laptop.get("/api/v1/auth/oidc/login").status_code == 503
        provider.down = False
        # An application restart: every pooled connection is dropped and rebuilt.
        ws.db.runtime_engine.dispose()
        assert laptop.get("/api/v1/auth/me").status_code == 200
        owner_step(
            ws,
            lambda db, now: oidc_pairing.revoke_link(
                db, db.scalar(select(User).where(User.slug == "pg-parent-a")), now
            ),
        )
        ws.db.runtime_engine.dispose()
        assert laptop.get("/api/v1/auth/me").status_code == 401
        assert laptop.post("/api/v1/auth/session", json={}).status_code == 401
        assert sign_in(laptop, provider, SUBJECT_A).status_code == 403


def test_an_older_session_is_revoked_across_the_callback_on_the_restricted_role(
    ws, parents, provider
):
    """The Strict cookie is not sent on the provider redirect; the start of the sign-in remembers its hash."""
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    probe = make_client("SyntheticProbe/1.0", "198.51.100.99")

    def alive(token):
        header = {"Cookie": f"{identity.COOKIE}={token}"}
        return probe.get("/api/v1/auth/me", headers=header).status_code

    def password_login():
        body = {"slug": "pg-parent-a", "password": SYNTHETIC_PASSWORD}
        assert laptop.post("/api/v1/auth/login", json=body).status_code == 200
        return laptop.cookies.get(identity.COOKIE)

    with laptop, probe:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        # A refused callback (wrong nonce) revokes nothing.
        first = password_login()
        start = laptop.get("/api/v1/auth/oidc/login")
        laptop.cookies.delete(identity.COOKIE)  # not sent on the cross-site redirect back
        provider.tamper = {"claims": {"nonce": "wrong"}}
        refused = laptop.get(provider.authorize(start.headers["location"], SUBJECT_A))
        provider.tamper = {}
        assert refused.status_code == 403 and alive(first) == 200
        # A good sign-in started while a session is held ends that session with the new one's creation.
        second = password_login()
        start = laptop.get("/api/v1/auth/oidc/login")
        laptop.cookies.delete(identity.COOKIE)
        done = laptop.get(provider.authorize(start.headers["location"], SUBJECT_A))
        assert done.status_code == 303
        assert alive(second) == 401 and alive(first) == 200  # only the session held at the start
        assert laptop.get("/api/v1/auth/me").status_code == 200
        assert (
            scalar(
                ws.db.owner_engine,
                "SELECT count(*) FROM auth_sessions WHERE token_hash = :h AND revoked_at IS NOT NULL",
                h=identity.digest(second),
            )
            == 1
        )


def test_turning_the_feature_off_closes_the_routes_and_keeps_the_data(
    ws, parents, provider, monkeypatch
):
    from app.config import settings

    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    with laptop:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        monkeypatch.setattr(settings, "oidc_enabled", False)
        assert laptop.get("/api/v1/auth/oidc/login").status_code == 404
        assert laptop.get(f"{CALLBACK}?code=x&state=y").status_code == 404
        assert (
            scalar(ws.db.owner_engine, "SELECT count(*) FROM oidc_links WHERE revoked_at IS NULL")
            == 1
        )
        login = laptop.post(
            "/api/v1/auth/login", json={"slug": "pg-parent-a", "password": SYNTHETIC_PASSWORD}
        )
        assert login.status_code == 200
        monkeypatch.setattr(settings, "oidc_enabled", True)
        assert laptop.get("/api/v1/auth/oidc/login").status_code == 303


def test_the_audit_rows_hold_no_secret_and_name_each_step(ws, parents, provider):
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    with laptop:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        sign_in(laptop, provider, SUBJECT_A)
        provider.tamper = {"claims": {"aud": "someone-else"}}
        sign_in(laptop, provider, SUBJECT_A)
        token = laptop.cookies.get(identity.COOKIE) or ""
    with ws.db.owner() as db:
        rows = db.scalars(select(AuditEvent).where(AuditEvent.event_type.like("oidc.%"))).all()
        names = {row.event_type for row in rows}
        dump = json.dumps(
            [[r.metadata_json, r.before_json, r.after_json, r.entity_id] for r in rows], default=str
        )
    assert {
        "oidc.browser_requested",
        "oidc.browser_approved",
        "oidc.enrollment_created",
        "oidc.enroll_started",
        "oidc.pairing_recorded",
        "oidc.link_confirmed",
        "oidc.login_started",
        "oidc.login",
        "oidc.callback_failed",
    } <= names
    for forbidden in (
        SUBJECT_A,
        "synthetic-access-token",
        "synthetic-code-",
        token,
        "idp.example.test",
    ):
        assert forbidden not in dump


# --- owner decision O7: approved browsers expire 180 days after the last sign-in ----------------------------------

LIFETIME = timedelta(days=180)


def browser_id_of(ws, label):
    return scalar(ws.db.owner_engine, "SELECT id FROM oidc_browsers WHERE label = :l", l=label)


def test_sign_in_renews_and_an_expired_browser_is_refused_and_approved_again(ws, parents, provider):
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    phone = make_client("SyntheticPhone/1.0", "198.51.100.20")
    with laptop, phone:
        # Laptop: approved 180 days less five minutes ago, so still valid. Phone: approved a minute too long ago.
        link_parent(
            ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A",
            LIFETIME - timedelta(minutes=5),
        )  # fmt: skip
        link_parent(
            ws,
            phone,
            provider,
            "pg-parent-b",
            SUBJECT_B,
            "Phone B",
            LIFETIME + timedelta(minutes=1),
        )
        assert phone.get("/api/v1/auth/oidc/status").json()["browser"] == "unknown"
        calls = len(provider.calls)
        assert phone.get("/api/v1/auth/oidc/login").status_code == 403  # no provider contact
        assert len(provider.calls) == calls
        refused = sign_in(
            laptop, provider, SUBJECT_B
        )  # wrong account on a valid browser: unchanged denial
        assert refused.status_code == 403
        renewed = sign_in(laptop, provider, SUBJECT_A)
        assert renewed.status_code == 303
        assert any(
            c.startswith(f"{oidc_pairing.BROWSER_COOKIE}=") and "Max-Age=15552000" in c
            for c in renewed.headers.get_list("set-cookie")
        )
        # The renewal is a database fact, made by the restricted role: the clock restarted at the sign-in.
        assert scalar(
            ws.db.owner_engine,
            "SELECT last_signin_at > now() - interval '1 minute' FROM oidc_browsers WHERE label = 'Laptop A'",
        )
        # The expired phone gets the uniform denial and no session at all.
        denied = sign_in(phone, provider, SUBJECT_B)
        assert denied.status_code == 403 and identity.COOKIE not in phone.cookies
        assert scalar(ws.db.owner_engine, "SELECT count(*) FROM oidc_sessions") == 1
        assert scalar(
            ws.db.owner_engine,
            "SELECT count(*) FROM audit_events WHERE event_type = 'oidc.login_refused' "
            "AND metadata_json->>'reason' = 'browser_expired'",
        )
        # It must be approved again, with a new device cookie and a new row; the old row stays as it was.
        old_cookie = phone.cookies[oidc_pairing.BROWSER_COOKIE]
        page = phone.post("/api/v1/auth/oidc/browser")
        assert page.status_code == 200 and "Read this code" in page.text
        assert phone.cookies[oidc_pairing.BROWSER_COOKIE] != old_cookie
        assert sign_in(phone, provider, SUBJECT_B).status_code == 403  # pending is not approved
        code = page.text.split("<strong>")[1].split("</strong>")[0]
        owner_step(
            ws,
            lambda db, now: oidc_pairing.approve_browser(
                db,
                code,
                db.scalar(select(User).where(User.slug == "pg-parent-b")),
                "Phone B again",
                now,
            ),
        )
        assert sign_in(phone, provider, SUBJECT_B).status_code == 303
        assert (
            scalar(
                ws.db.owner_engine, "SELECT count(*) FROM oidc_browsers WHERE state = 'approved'"
            )
            == 3
        )


def test_the_database_itself_refuses_to_renew_or_use_an_expired_or_revoked_browser(
    ws, parents, provider
):
    laptop = make_client("SyntheticDesktop/1.0", "198.51.100.10")
    phone = make_client("SyntheticPhone/1.0", "198.51.100.20")
    with laptop, phone:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A", timedelta(days=1))
        link_parent(
            ws,
            phone,
            provider,
            "pg-parent-b",
            SUBJECT_B,
            "Phone B",
            LIFETIME + timedelta(minutes=1),
        )
    live, expired = browser_id_of(ws, "Laptop A"), browser_id_of(ws, "Phone B")
    runtime = ws.db.runtime_engine

    def runtime_refused(statement, pattern, **values):
        with pytest.raises(DBAPIError, match=pattern), runtime.begin() as connection:
            connection.execute(text(statement), values)

    renew = "UPDATE oidc_browsers SET last_signin_at = {} WHERE id = :i"
    # The role may renew a valid browser, forward and to a time that is not in the future.
    with runtime.begin() as connection:
        connection.execute(text(renew.format("now()")), {"i": live})
    runtime_refused(renew.format("now() - interval '2 days'"), "renewed only forward", i=live)
    runtime_refused(renew.format("now() + interval '1 hour'"), "renewed only forward", i=live)
    # It cannot renew an expired one, whatever time it names, so the clock cannot be turned back to revive it.
    runtime_refused(renew.format("now()"), "before it expires", i=expired)
    runtime_refused(
        renew.format("now() - interval '179 days'"), "before it expires|forward", i=expired
    )
    # It can change nothing else of a browser (no column privilege), and it cannot approve or revoke.
    runtime_refused(
        "UPDATE oidc_browsers SET state = 'approved' WHERE id = :i", "permission denied", i=live
    )
    runtime_refused(
        "UPDATE oidc_browsers SET approved_at = now() WHERE id = :i", "permission denied", i=live
    )
    runtime_refused(
        "UPDATE oidc_browsers SET state = 'revoked' WHERE id = :i", "permission denied", i=live
    )
    # No session can be labelled for an expired browser, even by a caller that skips the application's check.
    label = (
        "INSERT INTO oidc_sessions (session_id, link_id, browser_id, created_at) "
        "VALUES (gen_random_uuid(), gen_random_uuid(), :b, now())"
    )
    runtime_refused(label, "has not expired", b=expired)
    # The owner connection: the approval clock starts at the approval, a revocation keeps the last sign-in,
    # and a revoked browser stays revoked and is never renewed.
    engine = ws.db.owner_engine
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO oidc_browsers (id, cookie_hash, pairing_code, state, created_at, expires_at) "
                "VALUES (gen_random_uuid(), repeat('9', 64), 'EXPIRY01', 'pending', now(), now() + interval '1 hour')"
            )
        )

    def owner_refused(statement, pattern, **values):
        with pytest.raises(DBAPIError, match=pattern), engine.begin() as connection:
            connection.execute(text(statement), values)

    a = slug_id(ws, "pg-parent-a")
    owner_refused(
        "UPDATE oidc_browsers SET state = 'approved', user_id = :a, label = 'x', approved_at = now(), "
        "last_signin_at = now() + interval '1 day' WHERE pairing_code = 'EXPIRY01'",
        "sign-in clock|ck_oidc_browser_shape|violates check",
        a=a,
    )
    owner_refused(
        "UPDATE oidc_browsers SET state = 'approved', user_id = :a, label = 'x', approved_at = now() "
        "WHERE pairing_code = 'EXPIRY01'",
        "sign-in clock|ck_oidc_browser_shape",
        a=a,
    )  # an approval without the clock
    owner_refused(
        "UPDATE oidc_browsers SET state = 'revoked', revoked_at = now(), last_signin_at = now() WHERE id = :i",
        "keeps the last sign-in",
        i=live,
    )
    with engine.begin() as connection:  # the owner may still revoke an expired browser
        connection.execute(
            text("UPDATE oidc_browsers SET state = 'revoked', revoked_at = now() WHERE id = :i"),
            {"i": expired},
        )
    runtime_refused(renew.format("now()"), "transition refused", i=expired)
    owner_refused(
        "UPDATE oidc_browsers SET state = 'approved' WHERE id = :i", "transition refused", i=expired
    )
    runtime_refused(label, "approved browser", b=expired)
    assert scalar(engine, "SELECT state FROM oidc_browsers WHERE id = :i", i=expired) == "revoked"


# --- closing the two integrity gaps (owner conditions of 25 December 2026) ---------------------------------------


def test_the_runtime_role_cannot_confirm_a_pairing_and_confirmation_needs_its_own_link(
    ws, parents, provider
):
    """Gap (a). Confirmation is the operator's act: a time, and an active link for exactly this pair."""
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as client:
        code, _ = owner_step(
            ws,
            lambda db, now: oidc_pairing.create_enrollment(
                db, db.scalar(select(User).where(User.slug == "pg-parent-a")), now
            ),
        )
        assert enroll(client, provider, code, SUBJECT_A, "pg-parent-a").status_code == 200
    pairing = owner_step(ws, lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id)
    a, b = slug_id(ws, "pg-parent-a"), slug_id(ws, "pg-parent-b")
    runtime, owner = ws.db.runtime_engine, ws.db.owner_engine

    def refused(engine, statement, pattern, **values):
        with pytest.raises(DBAPIError, match=pattern), engine.begin() as connection:
            connection.execute(text(statement), values)

    def state():
        return scalar(owner, "SELECT state FROM oidc_enrollments WHERE id = :i", i=pairing)

    confirm = "UPDATE oidc_enrollments SET state = 'confirmed' WHERE id = :i"
    with_time = (
        "UPDATE oidc_enrollments SET state = 'confirmed', confirmed_at = now() WHERE id = :i"
    )
    # The restricted role: the state alone is refused by the trigger, the time by the missing column privilege.
    refused(runtime, confirm, "only together with its link", i=pairing)
    refused(runtime, with_time, "permission denied", i=pairing)
    assert state() == "pending"
    # Even the owner connection cannot confirm without a link, or with a time but no link.
    refused(owner, confirm, "only together with its link", i=pairing)
    refused(owner, with_time, "only together with its link", i=pairing)
    # A link that is not this account's, this issuer's or this subject's, or that is revoked, is not enough.
    issuer = scalar(owner, "SELECT pending_issuer FROM oidc_enrollments WHERE id = :i", i=pairing)
    now = identity.now_utc()
    with ws.db.owner.begin() as db:
        db.add(
            OidcLink(user_id=b, issuer=issuer, subject=SUBJECT_A, created_at=now)
        )  # right pair, wrong account
        db.add(
            OidcLink(user_id=a, issuer=issuer, subject="another-subject", created_at=now)
        )  # right account, wrong subject
    refused(owner, with_time, "only together with its link", i=pairing)
    with owner.begin() as connection:  # the wrong-account link is revoked: still nothing
        connection.execute(
            text("UPDATE oidc_links SET revoked_at = now() WHERE user_id = :b"), {"b": b}
        )
    refused(owner, with_time, "only together with its link", i=pairing)
    # A confirmation time on a pairing that is not confirmed, and on a new enrolment, is refused.
    refused(
        owner,
        "UPDATE oidc_enrollments SET state = 'cancelled', confirmed_at = now() WHERE id = :i",
        "Only a confirmed",
        i=pairing,
    )
    refused(
        owner,
        "INSERT INTO oidc_enrollments (id, user_id, environment, code_hash, state, created_at, expires_at, confirmed_at) "
        "VALUES (gen_random_uuid(), :a, 'test', repeat('7', 64), 'open', now(), now() + interval '1 hour', now())",
        "starts open",
        a=a,
    )
    assert state() == "pending"
    # The operator's own path still works: the account's link for another subject is replaced, then confirmed.
    owner_step(ws, lambda db, now: oidc_pairing.confirm_link(db, pairing, True, now))
    assert (
        scalar(
            owner,
            "SELECT count(*) FROM oidc_links WHERE user_id = :a AND subject = :s AND revoked_at IS NULL",
            a=a,
            s=SUBJECT_A,
        )
        == 1
    )
    assert state() == "confirmed"
    # A confirmed pairing is final for everyone.
    refused(
        runtime,
        "UPDATE oidc_enrollments SET state = 'cancelled' WHERE id = :i",
        "transition refused",
        i=pairing,
    )
    refused(
        owner,
        "UPDATE oidc_enrollments SET state = 'pending' WHERE id = :i",
        "transition refused",
        i=pairing,
    )


def plain_session(ws, slug, revoked=False):
    """An ordinary session row of an existing account, made by the owner connection, with no label."""
    identifier = uuid4()
    with ws.db.owner_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_sessions (id, user_id, token_hash, csrf_hash, created_at, last_seen_at, "
                "expires_at, revoked_at) SELECT :i, u.id, :t, :c, now(), now(), now() + interval '8 hours', :r "
                "FROM users u WHERE u.slug = :s"
            ),
            {
                "i": identifier,
                "t": uuid4().hex * 2,
                "c": uuid4().hex * 2,
                "r": identity.now_utc() if revoked else None,
                "s": slug,
            },
        )
    return identifier


def live_ids(ws, slug):
    owner = ws.db.owner_engine
    link = scalar(
        owner,
        "SELECT l.id FROM oidc_links l JOIN users u ON u.id = l.user_id "
        "WHERE u.slug = :s AND l.revoked_at IS NULL",
        s=slug,
    )
    browser = scalar(
        owner,
        "SELECT b.id FROM oidc_browsers b JOIN users u ON u.id = b.user_id "
        "WHERE u.slug = :s AND b.state = 'approved'",
        s=slug,
    )
    return link, browser


LABEL = (
    "INSERT INTO oidc_sessions (session_id, link_id, browser_id, created_at) "
    "VALUES (:s, :l, :b, now())"
)


def test_a_session_cannot_be_labelled_across_accounts_or_with_a_revoked_link_or_session(
    ws, parents, provider
):
    """Gap (b), on the restricted role: ownership and revocation are held by the database, not only the code."""
    with (
        make_client("SyntheticDesktop/1.0", "198.51.100.10") as laptop,
        make_client("SyntheticPhone/1.0", "198.51.100.20") as phone,
    ):
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        link_parent(ws, phone, provider, "pg-parent-b", SUBJECT_B, "Phone B")
    link_a, browser_a = live_ids(ws, "pg-parent-a")
    link_b, browser_b = live_ids(ws, "pg-parent-b")
    mine, theirs = plain_session(ws, "pg-parent-a"), plain_session(ws, "pg-parent-b")
    gone = plain_session(ws, "pg-parent-a", revoked=True)
    runtime, owner = ws.db.runtime_engine, ws.db.owner_engine

    def refused(statement, pattern, engine=runtime, **values):
        with pytest.raises(DBAPIError, match=pattern), engine.begin() as connection:
            connection.execute(text(statement), values)

    one_account = "one account"
    # The browser of one account with the link of another, and the session of a third party.
    refused(LABEL, one_account, s=mine, l=link_b, b=browser_a)
    refused(LABEL, one_account, s=mine, l=link_a, b=browser_b)
    refused(LABEL, one_account, s=theirs, l=link_a, b=browser_a)
    refused(LABEL, one_account, s=uuid4(), l=link_a, b=browser_a)  # no such session
    refused(LABEL, "revoked session", s=gone, l=link_a, b=browser_a)
    # The owner connection is bound by the same rule.
    refused(LABEL, one_account, engine=owner, s=theirs, l=link_a, b=browser_a)
    assert scalar(owner, "SELECT count(*) FROM oidc_sessions") == 0
    # A correct label is accepted on the restricted role (the share locks need no privilege of its own) ...
    with runtime.begin() as connection:
        connection.execute(text(LABEL), {"s": mine, "l": link_a, "b": browser_a})
    assert scalar(owner, "SELECT count(*) FROM oidc_sessions") == 1
    # ... and a label is never changed afterwards, whoever asks.
    refused(
        "UPDATE oidc_sessions SET link_id = :l WHERE session_id = :s",
        "immutable",
        engine=owner,
        s=mine,
        l=link_b,
    )
    refused(
        "UPDATE oidc_sessions SET browser_id = :b WHERE session_id = :s",
        "immutable",
        engine=owner,
        s=mine,
        b=browser_b,
    )
    refused(
        "UPDATE oidc_sessions SET session_id = :t WHERE session_id = :s",
        "immutable|foreign key",
        engine=owner,
        s=mine,
        t=theirs,
    )
    refused(
        "UPDATE oidc_sessions SET link_id = :l WHERE session_id = :s",
        "permission denied",
        s=mine,
        l=link_a,
    )
    # Once the link is revoked no session can be labelled with it, even one that is otherwise correct.
    again = plain_session(ws, "pg-parent-a")
    with owner.begin() as connection:
        connection.execute(
            text("UPDATE oidc_links SET revoked_at = now() WHERE id = :l"), {"l": link_a}
        )
    refused(LABEL, "has not been revoked", s=again, l=link_a, b=browser_a)
    refused(LABEL, "has not been revoked", engine=owner, s=again, l=link_a, b=browser_a)
    assert scalar(owner, "SELECT count(*) FROM oidc_sessions") == 1


def test_a_revocation_and_a_label_in_flight_cannot_leave_a_live_session(ws, parents, provider):
    """Gap (b), the race: the label locks its link, so the revoker waits for it or the label is refused."""
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as laptop:
        link_parent(ws, laptop, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
    link_a, browser_a = live_ids(ws, "pg-parent-a")
    runtime, owner = ws.db.runtime_engine, ws.db.owner_engine
    # (1) The revocation is first and uncommitted: the label waits for it, then finds the link revoked.
    first = plain_session(ws, "pg-parent-a")

    def label(session):
        with runtime.begin() as connection:
            connection.execute(text(LABEL), {"s": session, "l": link_a, "b": browser_a})

    with ThreadPoolExecutor(max_workers=1) as pool:
        with owner.connect() as revoker:
            transaction = revoker.begin()
            revoker.execute(
                text("UPDATE oidc_links SET revoked_at = now() WHERE id = :l"), {"l": link_a}
            )
            waiting = pool.submit(label, first)
            time.sleep(1.5)
            assert not waiting.done(), "the label did not wait for the revocation"
            transaction.commit()
        with pytest.raises(DBAPIError, match="has not been revoked"):
            waiting.result(timeout=30)
    assert scalar(owner, "SELECT count(*) FROM oidc_sessions") == 0
    # (2) The label is first and uncommitted: the operator's revocation waits for it, then ends that session too.
    with make_client("SyntheticPhone/1.0", "198.51.100.20") as phone:
        link_parent(ws, phone, provider, "pg-parent-b", SUBJECT_B, "Phone B")
    link_b, browser_b = live_ids(ws, "pg-parent-b")
    second = plain_session(ws, "pg-parent-b")

    def revoke():
        return owner_step(
            ws,
            lambda db, now: oidc_pairing.revoke_link(
                db, db.scalar(select(User).where(User.slug == "pg-parent-b")), now
            ),
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        with runtime.connect() as signer:
            transaction = signer.begin()
            signer.execute(text(LABEL), {"s": second, "l": link_b, "b": browser_b})
            waiting = pool.submit(revoke)
            time.sleep(1.5)
            assert not waiting.done(), "the revocation did not wait for the label"
            transaction.commit()
        assert waiting.result(timeout=30) == 1
    assert (
        scalar(owner, "SELECT revoked_at IS NOT NULL FROM auth_sessions WHERE id = :i", i=second)
        is True
    )


# --- races -----------------------------------------------------------------------------------------------------


def test_a_state_replayed_from_two_threads_is_consumed_once(ws):
    with ws.db.runtime.begin() as db:
        _, browser = oidc_pairing.request_browser(db, identity.now_utc())
        begun = oidc_pairing.begin_transaction(
            db, "login", identity.now_utc(), browser=browser, pkce=True
        )

    def attempt(_):
        with ws.db.runtime.begin() as db:
            return oidc_pairing.consume_transaction(
                db, begun.state, begun.cookie, identity.now_utc()
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sum(not isinstance(r, str) for r in results) == 1
    assert [r for r in results if isinstance(r, str)] == ["state_replayed"] * 7


def test_one_subject_pending_for_two_accounts_can_be_linked_only_once(ws, parents, provider):
    ids = []
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as client:
        for slug in ("pg-parent-a", "pg-parent-b"):
            code, _ = owner_step(
                ws,
                lambda db, now, s=slug: oidc_pairing.create_enrollment(
                    db, db.scalar(select(User).where(User.slug == s)), now
                ),
            )
            assert enroll(client, provider, code, SUBJECT_A, slug).status_code == 200
            ids.append(owner_step(ws, lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id))

    def confirm(identifier):
        try:
            with ws.db.owner.begin() as db:
                oidc_pairing.confirm_link(db, identifier, True, identity.now_utc())
            return "linked"
        except oidc_pairing.Refused as error:
            return error.reason

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcome = list(pool.map(confirm, ids))
    # Exactly one wins. Not compared by sorted position: "link_conflict" sorts before "linked".
    assert outcome.count("linked") == 1
    assert set(outcome) - {"linked"} <= {"subject_already_linked", "link_conflict"}
    assert (
        scalar(
            ws.db.owner_engine,
            "SELECT count(*) FROM oidc_links WHERE subject = :s AND revoked_at IS NULL",
            s=SUBJECT_A,
        )
        == 1
    )


def test_two_confirmations_for_one_account_without_replacement_cannot_both_win(
    ws, parents, provider
):
    ids = []
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as client:
        for subject in ("synthetic-first", "synthetic-second"):
            code, _ = owner_step(
                ws,
                lambda db, now: oidc_pairing.create_enrollment(
                    db, db.scalar(select(User).where(User.slug == "pg-parent-a")), now
                ),
            )
            assert enroll(client, provider, code, subject).status_code == 200
            ids.append(owner_step(ws, lambda db, now: oidc_pairing.pending_pairings(db)[-1][0].id))

    def confirm(identifier):
        try:
            with ws.db.owner.begin() as db:
                oidc_pairing.confirm_link(db, identifier, False, identity.now_utc())
            return "linked"
        except oidc_pairing.Refused as error:
            return error.reason

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcome = sorted(pool.map(confirm, ids))
    assert outcome == ["account_already_linked", "linked"]
    assert (
        scalar(ws.db.owner_engine, "SELECT count(*) FROM oidc_links WHERE revoked_at IS NULL") == 1
    )


# --- migration reversal ----------------------------------------------------------------------------------------


def test_downgrade_is_refused_while_identity_data_exists(ws, parents, provider):
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as client:
        link_parent(ws, client, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
    refused = alembic(ws.db.name, "downgrade", PREVIOUS)
    assert refused.returncode != 0 and "Refusing to downgrade" in refused.stdout + refused.stderr
    assert scalar(ws.db.owner_engine, "SELECT version_num FROM alembic_version") == HEAD
    assert scalar(ws.db.owner_engine, "SELECT count(*) FROM oidc_links") == 1


def test_downgrade_and_upgrade_round_trip_when_only_transient_rows_exist(fresh_database):
    database = fresh_database()
    # A pending browser and an open enrolment are not identity data; nothing else exists.
    with database.runtime.begin() as db:
        oidc_pairing.request_browser(db, identity.now_utc())
    down = alembic(database.name, "downgrade", PREVIOUS)
    assert down.returncode == 0, down.stdout + down.stderr
    assert scalar(database.owner_engine, "SELECT version_num FROM alembic_version") == PREVIOUS
    for name in TABLES:
        assert (
            scalar(database.owner_engine, "SELECT to_regclass(:t) IS NULL", t=f"public.{name}")
            is True
        )
    for function in ("link", "enrollment", "browser", "transaction"):
        assert (
            scalar(
                database.owner_engine,
                "SELECT count(*) FROM pg_proc WHERE proname = :f",
                f=f"butler_seal_oidc_{function}",
            )
            == 0
        )
    up = alembic(database.name, "upgrade", "head")
    assert up.returncode == 0, up.stdout + up.stderr
    checked = alembic(database.name, "check")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert scalar(database.owner_engine, "SELECT version_num FROM alembic_version") == HEAD


def test_the_linked_records_exist_and_the_link_cannot_be_deleted(ws, parents, provider):
    with make_client("SyntheticDesktop/1.0", "198.51.100.10") as client:
        link_parent(ws, client, provider, "pg-parent-a", SUBJECT_A, "Laptop A")
        sign_in(client, provider, SUBJECT_A)
    with ws.db.owner() as db:
        assert db.scalar(select(OidcSession)) is not None
        assert db.scalar(select(OidcBrowser).where(OidcBrowser.state == "approved")) is not None
        assert (
            db.scalar(select(OidcEnrollment).where(OidcEnrollment.state == "confirmed")) is not None
        )
        assert db.scalar(select(AuthSession)) is not None
    with pytest.raises(DBAPIError), ws.db.owner_engine.begin() as connection:
        connection.execute(text("DELETE FROM oidc_links"))
