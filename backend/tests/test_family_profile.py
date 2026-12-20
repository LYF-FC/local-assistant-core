# ruff: noqa: F811 - pytest fixtures shared with the spec 081/114 modules are imported by name
"""Spec 117: real folder filing for one dedicated family installation (``BUTLER_ENV=family_alpha``), in-process.

The environment is switched to ``family_alpha`` only after the synthetic activation, and the SQLite epoch
fallback (test-only by design) is borrowed for the in-process database; PostgreSQL, the restricted role and
the bind mount are separate evidence (integration/test_family_profile_postgres.py, not run here).
"""

import sys
from uuid import uuid4

import pytest
from alpha_support import sha
from folder_support import folder_pass, folder_request, release_writes, technical_admin
from sqlalchemy import select
from test_filing import rows
from test_filing_alpha import nothing_written, only_row, ready  # noqa: F401
from test_filing_folder import clock, denials, published  # noqa: F401
from test_invoice_filing import approved

from app import (
    family_profile,
    filing,
    filing_worker,
    folder_authority,
    folder_destination,
    runtime_role,
)
from app.config import settings
from app.main import create_app
from app.models import AuditEvent

FAMILY = "family_alpha"


@pytest.fixture
def family(ready, monkeypatch):
    """The ``ready`` alpha stack, now running under the family environment."""
    real = folder_authority.current_epoch

    def epoch(
        db,
    ):  # the in-process database has no physical identity; PostgreSQL decides it for real
        monkeypatch.setattr(settings, "env", "test")
        try:
            return real(db)
        finally:
            monkeypatch.setattr(settings, "env", FAMILY)

    monkeypatch.setattr(folder_authority, "current_epoch", epoch)
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "postgres_user", "butler_runtime")
    assert family_profile.folder_environment_ok()
    return ready


# ----------------------------------------------------------------------------------- the predicate
@pytest.mark.parametrize(
    ("env", "mode", "root", "listed", "expected"),
    [
        ("development", "pilot", None, "", True),
        ("test", "family_alpha", None, "", True),
        ("family_alpha", "family_alpha", str(uuid4()), "", True),
        ("family_alpha", "pilot", str(uuid4()), "", False),
        ("family_alpha", "", str(uuid4()), "", False),
        ("family_alpha", " family_alpha ", str(uuid4()), "", False),
        ("family_alpha", "Family_Alpha", str(uuid4()), "", False),
        ("family_alpha", "family_alpha", None, "", False),
        ("family_alpha", "family_alpha", "00000000-0000-0000-0000-000000000000", "", False),
        ("family_alpha", "family_alpha", str(uuid4()).upper(), "", False),
        ("family_alpha", "family_alpha", "not-a-uuid", "", False),
        ("family_alpha", "family_alpha", str(uuid4()), "a" * 64, False),
        ("staging", "family_alpha", str(uuid4()), "", False),
        ("production", "family_alpha", str(uuid4()), "", False),
    ],
)
def test_the_folder_profile_truth_table(monkeypatch, env, mode, root, listed, expected):
    monkeypatch.setattr(settings, "env", env)
    monkeypatch.setattr(settings, "filing_folder_mode", mode)
    monkeypatch.setattr(settings, "filing_folder_root_id", root)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", listed)
    assert family_profile.folder_environment_ok() is expected
    if env == "family_alpha":
        assert filing.folder_advertised() is expected


def test_the_default_environment_and_mode_open_nothing_for_the_family_value(monkeypatch):
    assert settings.env in {"test", "development"}
    monkeypatch.setattr(settings, "env", FAMILY)
    assert settings.filing_folder_mode == "pilot"
    assert not family_profile.folder_environment_ok()
    assert filing.folder_advertised() is False


# ----------------------------------------------------------------------------------- API start-up
@pytest.mark.parametrize("env", ["staging", "production"])
def test_the_api_still_refuses_staging_and_production(monkeypatch, env):
    monkeypatch.setattr(settings, "env", env)
    monkeypatch.setattr(settings, "postgres_user", "butler_runtime")
    with pytest.raises(RuntimeError, match="development/test only"):
        create_app()


def test_the_family_api_needs_the_restricted_role_like_development(monkeypatch):
    for env in ("development", FAMILY):
        monkeypatch.setattr(settings, "env", env)
        monkeypatch.setattr(settings, "postgres_user", "butler")
        with pytest.raises(RuntimeError, match="butler_runtime"):
            create_app()
        monkeypatch.setattr(settings, "postgres_user", "butler_runtime")
        create_app()


def test_unknown_environment_values_still_fail_settings_validation(monkeypatch):
    from pydantic import ValidationError

    from app.config import Settings

    for value in ("family", "Family_Alpha", "prod", ""):
        monkeypatch.setenv("BUTLER_ENV", value)
        monkeypatch.setenv("BUTLER_POSTGRES_PASSWORD", "synthetic-only-password-0123456789")
        with pytest.raises(ValidationError):
            Settings()
    monkeypatch.setenv("BUTLER_ENV", FAMILY)
    assert Settings().env == FAMILY


# ------------------------------------------------------------------------------ the real filing
def test_an_unlisted_reviewed_pdf_is_filed_byte_for_byte_once_on_the_family_environment(family):
    assert filing.folder_advertised()
    created = family.request()
    assert created.status_code == 201, created.json()
    row = only_row(family)
    assert len(row.folder_consent) == 64 and row.destination == "local_folder"
    result = folder_pass(family.store, family.destination)
    assert result["filed"] == 1 and result["quarantined"] == 0
    assert published(family.folder, family.path) == family.raw
    row = only_row(family)
    assert row.state == "filed" and row.attempts == 1 and row.folder_sha256 == sha(family.raw)
    again = family.request()
    assert again.status_code == 200 and again.json()["replayed"] is True
    assert folder_pass(family.store, family.destination)["checked"] == 0
    assert len(rows(family.store)) == 1
    with family.store() as db:
        environments = {e.environment for e in db.scalars(select(AuditEvent))}
    assert FAMILY in environments


def test_the_listing_names_the_root_for_the_consent_only_when_the_profile_holds(
    family, monkeypatch
):
    body = {"scope": family.doc["scope"], "state": "all"}
    answer = family.client.post("/api/v1/filing/query", headers=family.h, json=body)
    assert answer.status_code == 200, answer.json()
    assert answer.json()["local_folder_alpha"] == {"root_id": family.root_id}
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    closed = family.client.post("/api/v1/filing/query", headers=family.h, json=body).json()
    assert "local_folder_available" not in closed and "local_folder_alpha" not in closed


# ------------------------------------------------------------------------- closed configurations
@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("filing_folder_mode", "pilot"),
        ("filing_folder_mode", ""),
        ("filing_folder_mode", "alpha"),
        ("filing_folder_root_id", None),
        ("filing_folder_root_id", "00000000-0000-0000-0000-000000000000"),
        ("filing_folder_allowed_sha256", "ab" * 32),
        ("env", "staging"),
        ("env", "production"),
    ],
)
def test_a_misconfigured_family_install_takes_no_request_and_writes_nothing(
    family, monkeypatch, setting, value
):
    monkeypatch.setattr(settings, setting, value)
    refused = family.request()
    assert refused.status_code == 422, refused.json()
    assert denials(family.store)[-1] == "filing.folder_environment_closed"
    assert rows(family.store) == []
    nothing_written(family)
    with pytest.raises(folder_destination.FolderError):
        folder_destination.FolderDestination(family.folder, family.root_id)


def test_a_synthetic_destination_is_closed_on_the_family_environment_only(family, monkeypatch):
    body = {
        "scope": family.doc["scope"],
        "document_id": family.doc["id"],
        "expected_document_revision": family.doc["revision"],
        "expected_review_revision": family.receipt["review_revision"],
        "destination": "synthetic",
        "acknowledge_synthetic_destination": True,
        "acknowledge_exact_plan": True,
    }
    refused = family.client.post("/api/v1/filing/request", headers=family.h, json=body)
    assert refused.status_code == 422
    assert denials(family.store)[-1] == "filing.destination_closed"
    assert rows(family.store) == []
    monkeypatch.setattr(settings, "env", "test")  # the pilot/test behaviour is unchanged
    assert (
        family.client.post("/api/v1/filing/request", headers=family.h, json=body).status_code == 201
    )


def test_the_destination_never_accepts_bytes_when_the_profile_is_closed(family, monkeypatch):
    assert folder_destination.acceptable_original(
        family.raw, sha(family.raw), len(family.raw), True
    )
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(family.raw))
    assert not folder_destination.acceptable_original(
        family.raw, sha(family.raw), len(family.raw), False
    )
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", "")
    monkeypatch.setattr(settings, "env", "production")
    assert not folder_destination.acceptable_original(
        family.raw, sha(family.raw), len(family.raw), True
    )


def test_a_queued_request_is_withdrawn_before_any_write_when_the_profile_closes(
    family, monkeypatch
):
    assert family.request().status_code == 201
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    assert folder_pass(family.store, family.destination)["cancelled"] == 1
    assert only_row(family).reason == "plan_changed" and only_row(family).attempts == 0
    nothing_written(family)


def test_a_row_without_a_consent_is_never_written_on_the_family_environment(family, monkeypatch):
    """A pilot-provenance row (a list entry, no consent) cannot be authorised there, even if it exists."""
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", sha(family.raw))
    assert family.request(alpha_consent=None).status_code == 201
    assert only_row(family).folder_consent is None
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", "")
    assert folder_pass(family.store, family.destination)["cancelled"] == 1
    nothing_written(family)


# ---------------------------------------------------------------- the Spec 114 guarantees still hold
def test_every_value_the_owner_consented_to_must_still_equal_the_current_record(family):
    for changes in (
        {"source_sha256": "0" * 64},
        {"source_byte_size": len(family.raw) + 1},
        {"relative_path": "invoices/other/file.pdf"},
        {"folder_root_id": str(uuid4())},
    ):
        refused = family.request(alpha_consent=family.consent(**changes))
        assert refused.status_code == 409, changes
        assert denials(family.store)[-1] == "filing.consent_mismatch"
    assert rows(family.store) == []
    nothing_written(family)


def test_stale_revisions_other_owner_and_absent_consent_are_refused(family):
    from test_approvals import signin

    stale = family.request(expected_review_revision=family.receipt["review_revision"] + 1)
    assert stale.status_code == 409 and denials(family.store)[-1] == "filing.review_changed"
    assert family.request(alpha_consent=None).status_code == 422
    assert denials(family.store)[-1] == "filing.alpha_consent_required"
    other = signin(family.client, "bob")
    foreign = folder_request(
        family.client, other, family.doc, family.receipt, alpha_consent=family.consent()
    )
    assert foreign.status_code in {403, 404}
    assert rows(family.store) == []
    nothing_written(family)


def test_revocation_and_a_later_activation_never_revive_an_older_family_request(family):
    assert family.request().status_code == 201
    folder_authority.revoke(family.store, family.destination, technical_admin(family.store))
    assert folder_pass(family.store, family.destination)["skipped"] == 1
    nothing_written(family)
    release_writes(family.store, family.folder, family.root_id)
    assert folder_pass(family.store, family.destination)["cancelled"] == 1
    assert only_row(family).reason == "authority_expired"
    nothing_written(family)
    receipt = approved(family.client, family.h, family.doc, family.receipt)
    fresh = family.request(expected_review_revision=receipt["review_revision"])
    assert fresh.status_code == 201, fresh.json()
    assert folder_pass(family.store, family.destination)["filed"] == 1
    assert published(family.folder, family.path) == family.raw


def test_a_foreign_file_at_the_name_is_a_collision_and_is_never_replaced(family):
    from pathlib import Path

    assert family.request().status_code == 201
    target = Path(family.folder, family.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"foreign")
    folder_pass(family.store, family.destination)
    assert target.read_bytes() == b"foreign"
    assert only_row(family).state != "filed"


# --------------------------------------------------------------- worker and provisioning start-up
def run_worker(monkeypatch, *argv, env=FAMILY, user="butler_runtime", db="butler_family"):
    monkeypatch.setattr(sys, "argv", ["filing_worker", *argv])
    monkeypatch.setattr(settings, "env", env)
    monkeypatch.setattr(settings, "postgres_user", user)
    monkeypatch.setattr(settings, "postgres_db", db)
    filing_worker.main()


def test_the_worker_refuses_staging_production_the_owner_role_and_synthetic_destinations(
    monkeypatch,
):
    for env in ("staging", "production"):
        with pytest.raises(RuntimeError, match="restricted runtime"):
            run_worker(monkeypatch, "--once", "--destination", "folder", env=env)
    with pytest.raises(RuntimeError, match="restricted runtime"):
        run_worker(monkeypatch, "--once", "--destination", "folder", user="butler")
    for destination in ("memory", "durable"):
        with pytest.raises(RuntimeError, match="only to the marked local folder"):
            run_worker(monkeypatch, "--once", "--destination", destination)
    with pytest.raises(RuntimeError, match="Disposable test database"):  # test keeps its rule
        run_worker(monkeypatch, "--once", "--destination", "folder", env="test", db="butler_x")


def test_the_family_worker_starts_for_the_folder_without_a_test_database_name(family, monkeypatch):
    calls = []
    monkeypatch.setattr(filing_worker, "run_once", lambda destination, **kw: calls.append(1) or {})
    run_worker(monkeypatch, "--once", "--destination", "folder")
    assert calls == [1]


def test_the_family_worker_refuses_to_start_its_destination_when_the_profile_is_closed(
    family, monkeypatch
):
    monkeypatch.setattr(settings, "filing_folder_mode", "pilot")
    with pytest.raises(folder_destination.FolderError):
        run_worker(monkeypatch, "--once", "--destination", "folder")


def test_role_provisioning_accepts_family_but_never_staging_or_production(monkeypatch):
    for env in ("staging", "production"):
        monkeypatch.setattr(settings, "env", env)
        with pytest.raises(RuntimeError, match="family installation only"):
            runtime_role.main()
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setenv("BUTLER_RUNTIME_PASSWORD", settings.postgres_password.get_secret_value())
    with pytest.raises(ValueError, match="must differ"):  # past the environment guard
        runtime_role.main()
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(settings, "postgres_db", "not_a_test_database")
    with pytest.raises(RuntimeError, match="butler_test"):
        runtime_role.main()


def test_the_other_development_test_features_stay_closed_on_the_family_environment(monkeypatch):
    from app import calendar_sync, document_archiving, synthetic_ledger, worker

    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "calendar_synthetic_directory", "/tmp/synthetic-calendar")
    assert not calendar_sync.enabled()
    with pytest.raises(synthetic_ledger.LedgerError):
        synthetic_ledger.guard_environment()
    with pytest.raises(RuntimeError, match="development/test only"):
        worker.main()
    monkeypatch.setattr(settings, "document_archive_directory", "/tmp/synthetic-archive")
    with pytest.raises(Exception, match="archive configuration"):
        document_archiving.root()


# ------------------------------------------------------------------------- empty-root bootstrap (init)
NIL = "00000000-0000-0000-0000-000000000000"


def family_init_settings(monkeypatch, root=None, mode="family_alpha", listed=""):
    monkeypatch.setattr(settings, "env", FAMILY)
    monkeypatch.setattr(settings, "filing_folder_mode", mode)
    monkeypatch.setattr(settings, "filing_folder_root_id", root)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", listed)


@pytest.mark.parametrize(
    ("env", "mode", "listed", "expected"),
    [
        ("development", "pilot", "", True),
        ("test", "", "", True),
        ("family_alpha", "family_alpha", "", True),
        ("family_alpha", "family_alpha", " , ", True),
        ("family_alpha", "pilot", "", False),
        ("family_alpha", "", "", False),
        ("family_alpha", " family_alpha ", "", False),
        ("family_alpha", "Family_Alpha", "", False),
        ("family_alpha", "family_alpha", "a" * 64, False),
        ("staging", "family_alpha", "", False),
        ("production", "family_alpha", "", False),
    ],
)
def test_the_init_predicate_needs_mode_and_empty_list_but_no_root_id(
    monkeypatch, env, mode, listed, expected
):
    monkeypatch.setattr(settings, "env", env)
    monkeypatch.setattr(settings, "filing_folder_mode", mode)
    monkeypatch.setattr(settings, "filing_folder_allowed_sha256", listed)
    for root in (None, "", NIL, str(uuid4())):  # the root id never changes the init decision
        monkeypatch.setattr(settings, "filing_folder_root_id", root)
        assert family_profile.folder_init_environment_ok() is expected


@pytest.mark.parametrize("root", [None, "", NIL])
def test_an_empty_root_can_be_marked_on_family_alpha_without_a_real_root_id(
    monkeypatch, tmp_path, root
):
    family_init_settings(monkeypatch, root)
    folder = tmp_path / "root"
    folder.mkdir()
    root_id = folder_destination.initialize(folder)
    assert len(root_id) == 36 and root_id != NIL
    assert (folder / ".evidence").is_dir()


def test_marking_still_needs_an_empty_directory_on_family_alpha(monkeypatch, tmp_path):
    family_init_settings(monkeypatch)
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "something").write_text("x")
    with pytest.raises(folder_destination.FolderError, match="empty"):
        folder_destination.initialize(busy)
    assert [p.name for p in busy.iterdir()] == ["something"]
    with pytest.raises(folder_destination.FolderError):
        folder_destination.initialize(tmp_path / "missing")


@pytest.mark.parametrize(
    ("mode", "listed"),
    [("", ""), ("pilot", ""), ("Family_Alpha", ""), ("family_alpha", "a" * 64)],
)
def test_init_stays_closed_on_family_alpha_without_the_exact_mode_and_an_empty_list(
    monkeypatch, tmp_path, mode, listed
):
    family_init_settings(monkeypatch, None, mode, listed)
    folder = tmp_path / "root"
    folder.mkdir()
    with pytest.raises(folder_destination.FolderError, match="family installation"):
        folder_destination.initialize(folder)
    assert list(folder.iterdir()) == []  # nothing was marked


@pytest.mark.parametrize("env", ["staging", "production"])
def test_init_stays_closed_outside_development_test_and_family_alpha(monkeypatch, tmp_path, env):
    family_init_settings(monkeypatch)
    monkeypatch.setattr(settings, "env", env)
    folder = tmp_path / "root"
    folder.mkdir()
    with pytest.raises(folder_destination.FolderError):
        folder_destination.initialize(folder)
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("root", [None, "", NIL, "not-a-uuid"])
def test_a_marked_root_is_still_unusable_at_runtime_without_the_real_root_id(
    monkeypatch, tmp_path, root
):
    family_init_settings(monkeypatch)
    folder = tmp_path / "root"
    folder.mkdir()
    real = folder_destination.initialize(folder)
    family_init_settings(monkeypatch, root)
    assert not family_profile.folder_environment_ok()
    assert filing.folder_advertised() is False
    with pytest.raises(folder_destination.FolderError):
        folder_destination.FolderDestination(
            root=folder, root_id=real
        )  # the guard refuses, not the id
    with pytest.raises(folder_destination.FolderError):
        folder_destination.FolderDestination(root=folder)
    family_init_settings(monkeypatch, real)  # the real id opens it; another well-formed id does not
    assert folder_destination.FolderDestination(root=folder).root_id == real
    family_init_settings(monkeypatch, str(uuid4()))
    with pytest.raises(folder_destination.Unavailable):
        folder_destination.FolderDestination(root=folder).open_root()


def test_the_init_command_marks_on_family_alpha_and_refuses_when_closed(
    monkeypatch, tmp_path, capsys
):
    family_init_settings(monkeypatch)
    folder = tmp_path / "root"
    folder.mkdir()
    folder_destination.main(["init", "--root", str(folder)])
    assert '"root_id"' in capsys.readouterr().out
    family_init_settings(monkeypatch, None, "pilot")
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(SystemExit) as stopped:
        folder_destination.main(["init", "--root", str(other)])
    assert stopped.value.code == 2 and list(other.iterdir()) == []
