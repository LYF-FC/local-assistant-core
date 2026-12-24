"""Spec 118: the family_alpha provisioning guards that need no PostgreSQL (the owner check is in the PostgreSQL module)."""

import sys
from types import SimpleNamespace

import pytest
from conftest import SYNTHETIC_PASSWORD
from sqlalchemy import select

from app import manage
from app.config import settings
from app.models import AuditEvent, User

DATABASE = "butler_synthetic_family"
BASE = ["create-user", "--slug", "x1", "--display-name", "X"]


@pytest.fixture
def command(monkeypatch, auth_store):
    """Run `manage.main` with a synthetic command line and a fake password prompt."""
    monkeypatch.setattr(settings, "postgres_db", DATABASE)
    prompts = []

    def run(*argv, env="family_alpha", configured=None):
        monkeypatch.setattr(settings, "env", configured or env)
        monkeypatch.setattr(sys, "argv", ["manage", "--environment", env, *argv])
        monkeypatch.setattr(
            manage, "read_password", lambda: prompts.append(1) or SYNTHETIC_PASSWORD
        )
        monkeypatch.setattr(manage, "SessionLocal", auth_store)
        manage.main()

    run.prompts = prompts
    run.maker = auth_store
    return run


def refused(command, *argv, **kw):
    with pytest.raises(SystemExit) as stop:
        command(*argv, **kw)
    assert stop.value.code == 2
    assert command.prompts == []


@pytest.mark.parametrize("environment", ["staging", "production", "family", ""])
def test_staging_production_and_unknown_environments_stay_refused(command, environment):
    refused(
        command,
        *BASE,
        "--scope",
        "household_shared",
        "--database",
        DATABASE,
        env=environment,
    )


def test_the_environment_must_match_the_configuration(command):
    refused(
        command, *BASE, "--scope", "household_shared", "--database", DATABASE, configured="test"
    )


@pytest.mark.parametrize("database", [[], ["--database", "butler"], ["--database", ""]])
def test_the_exact_dedicated_database_is_required(command, database):
    refused(command, *BASE, "--scope", "household_shared", *database)


@pytest.mark.parametrize(
    "scopes",
    [
        [],
        ["finance_private"],
        ["household_shared", "member_a_private"],
        ["parents_child", "finance_private"],
    ],
)
def test_only_the_family_scopes_can_be_created(command, scopes):
    argv = [*BASE, "--database", DATABASE]
    for scope in scopes:
        argv += ["--scope", scope]
    refused(command, *argv)


@pytest.mark.parametrize("scope", ["finance_private", "member_a_private", "member_business"])
def test_only_the_two_family_scopes_can_be_granted(command, scope):
    refused(
        command,
        "grant-scope",
        "--slug",
        "alice",
        "--scope",
        scope,
        "--database",
        DATABASE,
    )


def test_a_non_postgresql_connection_is_refused_before_any_password_is_requested(command):
    with pytest.raises(ValueError, match="requires PostgreSQL"):
        command(*BASE, "--scope", "technical_admin", "--database", DATABASE)
    assert command.prompts == []
    with command.maker() as db:
        assert db.scalar(select(User).where(User.slug == "x1")) is None


def test_database_flag_is_for_the_family_environment_only(command):
    refused(command, *BASE, "--database", DATABASE, env="test")


def test_development_and_test_behaviour_is_unchanged(command):
    command(
        "create-user",
        "--slug",
        "carol",
        "--display-name",
        "Synthetic Carol",
        "--scope",
        "finance_private",
        env="test",
    )
    assert command.prompts == [1]
    with command.maker() as db:
        carol = db.scalar(select(User).where(User.slug == "carol"))
        assert carol is not None
        event = db.scalar(select(AuditEvent).where(AuditEvent.entity_id == str(carol.id)))
        assert event.environment == "test" and event.event_type == "admin.user_created"


def test_the_password_is_read_only_from_an_interactive_terminal(monkeypatch):
    monkeypatch.setattr(manage, "sys", SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: False)))
    with pytest.raises(ValueError, match="interactive local terminal"):
        manage.read_password()
    answers = iter(["one-synthetic-passphrase", "two-synthetic-passphrase"])
    monkeypatch.setattr(manage, "sys", SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True)))
    monkeypatch.setattr(manage, "getpass", lambda prompt: next(answers))
    with pytest.raises(ValueError, match="differ"):
        manage.read_password()
