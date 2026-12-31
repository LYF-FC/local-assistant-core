"""Isolated production-class recovery: the target is proven before any plan, and old entry points stay closed."""

import hashlib
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
import pytest

from app import restore_execution, restore_sessions
from app import restore_isolated as iso
from app.work_suppression_file import canonical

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


CLUSTER = "7000000000000000001"


class FakeDb:
    """Answers the target check's queries for a server with the given databases and clients."""

    def __init__(self, databases=(DB, "postgres"), clients=0, cluster=CLUSTER):
        self.databases, self.clients, self.cluster = set(databases), clients, cluster
        self.asked = []

    def execute(self, query, params=()):
        self.asked.append(query)
        if "datname=%s" in query:
            value = params[0] in self.databases
        elif "count(*) FROM pg_database" in query:
            value = len(self.databases - {"postgres", "template0", "template1", DB})
        elif "pg_stat_activity" in query:
            value = self.clients
        else:
            assert "pg_control_system()" in query
            value = self.cluster
        return SimpleNamespace(fetchone=lambda: (value,))


def test_database_proof_accepts_the_alone_unconnected_target_and_binds_it():
    assert iso.target_check(identity())(FakeDb(), DB, OID) == {
        "environment": "production",
        "cluster_id": CLUSTER,
    }


@pytest.mark.parametrize(
    ("name", "oid", "server"),
    [
        ("butler", OID, {}),  # live name
        (DB, OID + 1, {}),  # another database under the same name
        (DB, OID, {"databases": (DB, "postgres", "another")}),  # ambiguous server
        (DB, OID, {"databases": (DB, "postgres", "butler")}),  # the live database is here
        (DB, OID, {"clients": 1}),  # a consumer is still connected
        (DB, OID, {"cluster": None}),  # cluster cannot be identified
    ],
)
def test_database_proof_rejects(name, oid, server):
    with pytest.raises(iso.Rejected):
        iso.target_check(identity())(FakeDb(**server), name, oid)


@pytest.mark.parametrize("live", ["postgres", "template1", "template0"])
def test_named_live_database_is_refused_even_where_the_count_exempts_it(live):
    db = FakeDb(databases=(DB, "postgres", "template0", "template1"))
    with pytest.raises(iso.Rejected, match="live database exists"):
        iso.target_check(identity(live_database=live))(db, DB, OID)


def test_backend_type_null_counts_as_a_client():
    db = FakeDb()
    iso.target_check(identity())(db, DB, OID)
    assert any("COALESCE(backend_type,'client backend')" in query for query in db.asked)


ISSUED = datetime.now(UTC)


class PlanDb(FakeDb):
    """The same, plus what the reviewed session plan reads. Every server holds the same rows."""

    info = SimpleNamespace(transaction_status=psycopg.pq.TransactionStatus.INTRANS)
    rows = ((UUID(int=1), UUID(int=2), ISSUED, ISSUED, ISSUED),)

    def execute(self, query, params=()):
        one = None
        if "relowner" in query:
            one = (True, "read committed", True, 3)
        elif "datname,oid" in query:
            one = (DB, OID)
        elif query.startswith(("SET LOCAL", "LOCK TABLE")) or "FROM public.users" in query:
            one = (1,)
        elif "public.auth_sessions WHERE revoked_at IS NULL ORDER BY" in query:
            return SimpleNamespace(fetchall=lambda: self.rows)
        elif query.startswith("SELECT clock_timestamp"):
            one = (ISSUED,)
        else:
            assert not query.startswith(("UPDATE", "INSERT")), "A refused review wrote"
            return super().execute(query, params)
        return SimpleNamespace(fetchone=lambda: one)


def session_plan(monkeypatch, db, environment=None, **change):
    monkeypatch.setattr(restore_sessions.settings, "env", environment or "development")
    monkeypatch.setattr(restore_sessions.settings, "postgres_db", DB)
    monkeypatch.setattr(restore_sessions.work_drafts, "_now", lambda _: ISSUED)
    request = restore_sessions.Request(
        **({"restored_database": DB, "operator_id": UUID(int=3), "issued_at": ISSUED} | change)
    )
    check = None if environment is None else iso.target_check(identity(environment=environment))
    return restore_sessions.reconcile(db, request, check)


@pytest.mark.parametrize(
    ("cluster", "environment"),
    [("7000000000000000002", "production"), (CLUSTER, "staging"), (CLUSTER, "family_alpha")],
)
def test_review_does_not_carry_to_another_cluster_or_environment(monkeypatch, cluster, environment):
    plan = session_plan(monkeypatch, PlanDb(), "production")
    assert (plan["cluster_id"], plan["environment"]) == (CLUSTER, "production")
    with pytest.raises(ValueError, match="Plan changed"):
        session_plan(
            monkeypatch,
            PlanDb(cluster=cluster),
            environment,
            reviewed_hash=plan["reviewed_hash"],
            decision="revoke_restored_sessions",
        )


def test_development_plan_keeps_its_fields_and_hash(monkeypatch):
    plan = session_plan(monkeypatch, PlanDb())
    assert set(plan) == {
        "schema_version",
        "mode",
        "database",
        "database_oid",
        "operator_id",
        "issued_at",
        "limit",
        "items",
        "has_more",
        "api_activated",
        "recovery_complete",
        "reviewed_hash",
    }
    body = {key: value for key, value in plan.items() if key != "reviewed_hash"}
    assert (
        plan["reviewed_hash"]
        == hashlib.sha256(b"butler.restored-session-quarantine.v1\n" + canonical(body)).hexdigest()
    )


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


def drill(tmp_path, existing):
    """Run the drill against a fake `docker` that records its calls and fails at the first start."""
    log = tmp_path / "docker-calls"
    fake = tmp_path / "docker"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        f"if sys.argv[1] == {existing!r}: print('synthetic-existing-resource')\n"
        "sys.exit(1 if 'up' in sys.argv else 0)\n"
    )
    fake.chmod(0o700)
    result = subprocess.run(
        [
            "bash",
            str(Path(__file__).resolve().parents[2] / "scripts" / "test-isolated-recovery.sh"),
        ],
        env=dict(os.environ, PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    calls = log.read_text().splitlines()
    log.unlink()
    return result, calls


@pytest.mark.parametrize("existing", ["ps", "volume", "network"])
def test_drill_leaves_an_existing_project_alone(tmp_path, existing):
    result, calls = drill(tmp_path, existing)
    assert result.returncode == 1 and "already exists" in result.stderr
    assert not any(call.startswith("compose ") for call in calls)


def test_drill_cleans_only_its_own_new_project(tmp_path):
    projects = []
    for _ in range(2):
        result, calls = drill(tmp_path, "none")
        assert result.returncode == 1
        compose = [call.split() for call in calls if call.startswith("compose ")]
        assert all(call[1] == "-p" and call[2] == compose[0][2] for call in compose)
        assert sum("down" in call for call in compose) == 1
        projects.append(compose[0][2])
    assert projects[0] != projects[1]
    assert all(name.startswith("butler-ci-isolated-") for name in projects)
