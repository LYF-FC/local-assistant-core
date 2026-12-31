"""Isolated production-class recovery: the target is proven before any plan, and old entry points stay closed."""

import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app import restore_execution, restore_sessions
from app import restore_isolated as iso

DB = "butler_restore_synthetic"
OID = 24577


def identity(**change):
    return iso.Identity(
        **(
            {
                "environment": "production",
                "database": DB,
                "database_oid": OID,
                "live_database": "butler",
            }
            | change
        )
    )


@pytest.mark.parametrize(
    "change",
    [
        {"environment": "development"},
        {"environment": "test"},
        {"environment": "prod"},
        {"database": "butler"},
        {"database": "butler_test"},
        {"database": "butler_restore_"},
        {"database": "butler_restore_UPPER"},
        {"database": "butler_restore_x;drop"},
        {"database_oid": 1},
        {"database_oid": 16383},
        {"database_oid": "24577"},
        {"database_oid": True},
        {"live_database": ""},
        {"live_database": DB},
        {"live_database": "butler_restore_other"},
        {"live_database": "db;drop"},
        {"extra": "unexpected"},
    ],
)
def test_invalid_identity(change):
    with pytest.raises(ValueError):
        identity(**change)


@pytest.mark.parametrize("environment", sorted(iso.CLASSES))
def test_production_classes_accepted(environment):
    assert identity(environment=environment).database == DB


@pytest.mark.parametrize(
    ("env", "db"),
    [
        ("test", DB),
        ("development", DB),
        ("staging", DB),  # configured differently from the named target
        ("production", "butler"),  # live name configured: wrong target
        ("production", "butler_restore_other"),
    ],
)
def test_configuration_must_match_exactly(monkeypatch, env, db):
    monkeypatch.setattr(iso.settings, "env", env)
    monkeypatch.setattr(iso.settings, "postgres_db", db)
    with pytest.raises(iso.Rejected):
        iso.check_configuration(identity())


def test_configuration_accepts_exact_match(monkeypatch):
    monkeypatch.setattr(iso.settings, "env", "production")
    monkeypatch.setattr(iso.settings, "postgres_db", DB)
    iso.check_configuration(identity())


class FakeDb:
    def __init__(self, others=0, clients=0):
        self.values = [others, clients]
        self.asked = []

    def execute(self, query, *_):
        self.asked.append(query)
        return SimpleNamespace(fetchone=lambda: (self.values[len(self.asked) - 1],))


def test_database_proof_accepts_only_the_alone_unconnected_target():
    db = FakeDb()
    iso.target_check(identity())(db, DB, OID)
    assert len(db.asked) == 2


@pytest.mark.parametrize(
    ("name", "oid", "others", "clients"),
    [
        ("butler", OID, 0, 0),  # live name
        (DB, OID + 1, 0, 0),  # another database under the same name
        (DB, OID, 1, 0),  # live or ambiguous server
        (DB, OID, 0, 1),  # a consumer is still connected
    ],
)
def test_database_proof_rejects(name, oid, others, clients):
    with pytest.raises(iso.Rejected):
        iso.target_check(identity())(FakeDb(others, clients), name, oid)


def test_backend_type_null_counts_as_a_client():
    db = FakeDb()
    iso.target_check(identity())(db, DB, OID)
    assert "COALESCE(backend_type,'client backend')" in db.asked[1]


@pytest.mark.parametrize("module", [restore_sessions, restore_execution])
def test_old_entry_points_still_reject_production(monkeypatch, module):
    monkeypatch.setattr(module.settings, "env", "production")
    with pytest.raises(ValueError, match="development/test"):
        module._plan(object(), object())


def argv(monkeypatch, *items):
    monkeypatch.setattr(sys, "argv", ["restore_isolated", *items])


def forbid_connect(monkeypatch):
    def forbidden(*_a, **_k):
        raise AssertionError("A rejected target reached the database")

    monkeypatch.setattr(iso.psycopg, "connect", forbidden)


BASE = (
    "--environment",
    "production",
    "--restored-database",
    DB,
    "--database-oid",
    str(OID),
    "--live-database",
    "butler",
    "--operator",
    str(uuid4()),
)


@pytest.mark.parametrize(
    "extra",
    [
        ("--environment", "test"),
        ("--restored-database", "butler"),
        ("--database-oid", "5"),
        ("--live-database", DB),
        ("--limit", "101"),
        ("--decision", "revoke_restored_sessions"),  # apply needs the exact review
        ("--reviewed-hash", "a" * 64),  # a preview cannot carry apply authority
    ],
)
def test_bad_sessions_request_never_connects(monkeypatch, capsys, extra):
    forbid_connect(monkeypatch)
    monkeypatch.setattr(iso.settings, "env", "production")
    monkeypatch.setattr(iso.settings, "postgres_db", DB)
    argv(monkeypatch, "sessions", *BASE, *extra)
    with pytest.raises(SystemExit) as error:
        iso.main()
    assert error.value.code in {1, 2} and not capsys.readouterr().out


def test_misconfigured_process_never_connects(monkeypatch, capsys):
    forbid_connect(monkeypatch)
    monkeypatch.setattr(iso.settings, "env", "production")
    monkeypatch.setattr(iso.settings, "postgres_db", "butler")
    argv(monkeypatch, "sessions", *BASE)
    with pytest.raises(SystemExit) as error:
        iso.main()
    out = capsys.readouterr()
    assert error.value.code == 2 and "rejected" in out.err and not out.out


def test_execution_requires_selected_ids(monkeypatch, capsys):
    forbid_connect(monkeypatch)
    monkeypatch.setattr(iso.settings, "env", "production")
    monkeypatch.setattr(iso.settings, "postgres_db", DB)
    argv(monkeypatch, "execution", *BASE, "--scope", "household_shared")
    with pytest.raises(SystemExit) as error:
        iso.main()
    assert error.value.code == 1 and not capsys.readouterr().out


def test_preview_and_apply_both_go_through_the_proof(monkeypatch, capsys):
    seen = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def transaction(self):
            return self

    def reconcile(db, request, check):
        seen.append((request.decision, check))
        return {"mode": "synthetic"}

    monkeypatch.setattr(iso.psycopg, "connect", lambda *_a, **_k: Connection())
    monkeypatch.setattr(iso.settings, "env", "production")
    monkeypatch.setattr(iso.settings, "postgres_db", DB)
    monkeypatch.setattr(restore_sessions, "reconcile", reconcile)
    argv(monkeypatch, "sessions", *BASE)
    iso.main()
    argv(
        monkeypatch,
        "sessions",
        *BASE,
        "--decision",
        "revoke_restored_sessions",
        "--issued-at",
        "2026-12-31T00:00:00+00:00",
        "--reviewed-hash",
        "a" * 64,
    )
    iso.main()
    assert [s[0] for s in seen] == ["preview", "revoke_restored_sessions"]
    assert all(s[1] is not None for s in seen)
    assert '"mode":"synthetic"' in capsys.readouterr().out.replace(" ", "")
