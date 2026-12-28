"""Spec 128: the reminder and routine workers start for the family installation, on the restricted account only."""

import sys

import pytest

from app import notification_worker, reminder_worker, routine_worker, worker, worker_heartbeats
from app.config import settings

WORKERS = [reminder_worker, routine_worker]


@pytest.fixture
def start(monkeypatch):
    passes = []

    def run(module, *, env, user="butler_runtime", db="butler_family", argv=("--once",)):
        monkeypatch.setattr(settings, "env", env)
        monkeypatch.setattr(settings, "postgres_user", user)
        monkeypatch.setattr(settings, "postgres_db", db)
        monkeypatch.setattr(sys, "argv", ["worker", *argv])
        monkeypatch.setattr(module, "run_once", lambda: passes.append(module) or {"failed": 0})
        module.main()

    run.passes = passes
    return run


@pytest.mark.parametrize("module", WORKERS)
@pytest.mark.parametrize(
    ("env", "db"),
    [
        ("family_alpha", "butler_family"),
        ("development", "butler"),
        ("test", "butler_test_container"),
    ],
)
def test_a_reviewed_environment_runs_one_pass(start, module, env, db):
    start(module, env=env, db=db)
    assert start.passes == [module]


@pytest.mark.parametrize("module", WORKERS)
@pytest.mark.parametrize(
    "change",
    [
        {"env": "staging"},
        {"env": "production"},
        {"env": "family_alpha", "user": "butler"},
        {"env": "family_alpha", "user": "postgres"},
        {"env": "test", "db": "butler_family"},
    ],
)
def test_any_other_environment_or_account_is_refused_before_a_pass(start, module, change):
    with pytest.raises(RuntimeError, match="requires restricted"):
        start(module, **change)
    assert start.passes == []


@pytest.mark.parametrize(
    ("module", "name"), [(reminder_worker, "reminder_worker"), (routine_worker, "routine_worker")]
)
def test_the_family_loop_reports_that_it_runs_and_survives_a_failed_pass(
    start, monkeypatch, module, name
):
    """A database that is down for a moment must not end the loop: the next pass still happens."""
    from sqlalchemy.exc import OperationalError

    beats, waits = [], []

    class Stop(Exception):
        pass

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            raise Stop

    def broken():
        raise OperationalError("synthetic", {}, Exception("synthetic"))

    monkeypatch.setattr(worker_heartbeats, "beat", beats.append)
    monkeypatch.setattr(module.time, "sleep", wait)
    monkeypatch.setattr(settings, "env", "family_alpha")
    monkeypatch.setattr(settings, "postgres_user", "butler_runtime")
    monkeypatch.setattr(sys, "argv", ["worker", "--loop"])
    monkeypatch.setattr(module, "run_once", broken)
    with pytest.raises(Stop):
        module.main()
    assert beats == [name, name] and waits == [30, 30]


@pytest.mark.parametrize("module", [notification_worker, worker])
def test_the_other_workers_stay_closed_for_the_family(start, module):
    with pytest.raises(RuntimeError):
        start(module, env="family_alpha")
    assert start.passes == []
