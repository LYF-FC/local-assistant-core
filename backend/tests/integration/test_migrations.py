import os
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.config import settings

pytestmark = pytest.mark.integration


def test_schema_round_trip_and_synthetic_record_survival():
    if os.environ.get("BUTLER_RUN_DB_TESTS") != "1":
        pytest.skip("explicit disposable database opt-in required")
    assert settings.env == "test", "never migrate a non-test environment in this test"
    assert settings.postgres_db.startswith("butler_test"), "use a disposable test database"
    backend = Path(__file__).resolve().parents[2]

    def migrate(*args):
        result = subprocess.run(
            ["alembic", *args], cwd=backend, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr

    migrate("upgrade", "head")
    migrate("check")
    engine = create_engine(settings.database_url)
    try:
        assert {
            "users",
            "scopes",
            "user_scopes",
            "tasks",
            "approvals",
            "audit_events",
            "durable_jobs",
            "job_outbox",
            "memory_records",
            "memory_revisions",
            "work_workspaces",
            "work_access_grants",
            "work_confirmation_requests",
            "recovery_observations",
            "worker_heartbeats",
            "capacity_observations",
            "certificate_observations",
            "model_availability_observations",
            "asset_version_targets",
            "asset_version_observations",
            "routine_holidays",
            "needs_candidate_states",
        } <= set(inspect(engine).get_table_names())
        assert {
            "validation_records",
            "validation_audit",
            "read_attempts",
            "retention_policies",
            "source_registry",
            "drafts",
            "draft_revisions",
            "draft_audit",
            "draft_tombstones",
            "draft_reviews",
            "draft_confirmations",
            "parties",
            "party_audit",
            "capture_intents",
            "capture_audit",
        } <= set(inspect(engine).get_table_names(schema="work"))
        assert "note_metadata" in inspect(engine).get_view_names(schema="work")
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='work' AND c.relname IN ('validation_records','validation_audit','read_attempts','retention_policies','source_registry','drafts','draft_revisions','draft_audit','draft_tombstones','draft_reviews','draft_confirmations','parties','party_audit','capture_intents','capture_audit') AND c.relrowsecurity AND c.relforcerowsecurity"
                    )
                ).scalar_one()
                == 15
            )
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM pg_trigger WHERE tgname='work_registry_barrier' AND tgenabled='O' AND NOT tgisinternal"
                    )
                ).scalar_one()
                == 2
            )
        synthetic_user_id, synthetic_workspace_id = uuid.uuid4(), uuid.uuid4()
        with engine.begin() as connection:
            scopes = connection.execute(text("SELECT key FROM scopes")).scalars().all()
            assert set(scopes) == {
                "household_shared",
                "member_a_private",
                "member_b_private",
                "parents_child",
                "member_business",
                "finance_private",
                "technical_admin",
            }
            connection.execute(
                text(
                    "INSERT INTO users (id,slug,display_name,is_active,created_at,updated_at) VALUES (:id,'synthetic-test','Synthetic',true,now(),now())"
                ),
                {"id": synthetic_user_id},
            )
        with engine.begin() as connection:
            assert (
                connection.execute(
                    text("SELECT count(*) FROM work_access_grants WHERE user_id=:id"),
                    {"id": synthetic_user_id},
                ).scalar_one()
                == 0
            )
            connection.execute(
                text(
                    "INSERT INTO work_workspaces (id,slug,is_active,created_at) VALUES (:id,'synthetic-migration',true,now())"
                ),
                {"id": synthetic_workspace_id},
            )
            connection.execute(
                text(
                    "INSERT INTO work_access_grants (user_id,workspace_id,capability,created_at) VALUES (:user,:workspace,'work_private',now())"
                ),
                {"user": synthetic_user_id, "workspace": synthetic_workspace_id},
            )
        migrate("upgrade", "head")
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT capability FROM work_access_grants WHERE user_id=:user AND workspace_id=:workspace"
                    ),
                    {"user": synthetic_user_id, "workspace": synthetic_workspace_id},
                ).scalar_one()
                == "work_private"
            )

            assert (
                connection.execute(
                    text("SELECT count(*) FROM users WHERE slug='synthetic-test'")
                ).scalar_one()
                == 1
            )
        # A party downgrade may not strand current or historical owner references.
        from datetime import UTC, datetime, timedelta

        from app import work_drafts, work_lifecycle, work_parties

        policy_id = uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO work.retention_policies VALUES(:workspace,:policy,86400)"),
                {"workspace": synthetic_workspace_id, "policy": policy_id},
            )
            driver = connection.connection.driver_connection
            party = work_parties.create(
                driver,
                synthetic_workspace_id,
                policy_id,
                "synthetic:migration-party",
                datetime.now(UTC) + timedelta(hours=1),
            )
            note = work_drafts.create(
                driver,
                synthetic_workspace_id,
                synthetic_user_id,
                policy_id,
                work_lifecycle.Draft(
                    kind="question",
                    marker="synthetic:migration-owned",
                    owner_id=party.id,
                    retain_until=datetime.now(UTC) + timedelta(minutes=30),
                ),
            )
        blocked = subprocess.run(
            ["alembic", "downgrade", "0012_work_confirmations"],
            cwd=backend,
            capture_output=True,
            text=True,
            check=False,
        )
        assert blocked.returncode != 0 and "Forget assigned note histories" in blocked.stderr
        with engine.begin() as connection:
            connection.execute(text("SELECT 1"))
            driver = connection.connection.driver_connection
            # Clearing current owner alone must not erase the previous revision reference.
            corrected = work_drafts.transition(
                driver,
                synthetic_workspace_id,
                synthetic_user_id,
                note.id,
                1,
                "correct",
                work_lifecycle.Draft(
                    kind="question",
                    marker="synthetic:migration-unassigned",
                    retain_until=note.retain_until,
                ),
            )
        blocked = subprocess.run(
            ["alembic", "downgrade", "0012_work_confirmations"],
            cwd=backend,
            capture_output=True,
            text=True,
            check=False,
        )
        assert blocked.returncode != 0 and "Forget assigned note histories" in blocked.stderr
        with engine.begin() as connection:
            connection.execute(text("SELECT 1"))
            work_drafts.transition(
                connection.connection.driver_connection,
                synthetic_workspace_id,
                synthetic_user_id,
                note.id,
                corrected.revision,
                "forget",
            )
        migrate("downgrade", "0012_work_confirmations")
        migrate("upgrade", "head")
        migrate("check")

        # Preserve an existing pre-binding approval as unbound, never silently authorize it.
        migrate("downgrade", "0002_identity")
        legacy_id = uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO approvals (id,scope_key,action_type,status,requested_by,request_payload,requested_at) VALUES (:id,'household_shared','validation.noop','pending','synthetic-legacy','{}'::jsonb,now())"
                ),
                {"id": legacy_id},
            )
        migrate("upgrade", "head")
        migrate("check")
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT status,payload_hash,expires_at FROM approvals WHERE id=:id"),
                {"id": legacy_id},
            ).one()
            assert row == ("pending", None, None)
        # Spec 095: 0044 downgrades and upgrades on its own, removing only its own table.
        migrate("downgrade", "0043_routine_delegation")
        assert "worker_heartbeats" not in inspect(engine).get_table_names()
        assert "recovery_observations" in inspect(engine).get_table_names()
        migrate("upgrade", "head")
        migrate("check")
        assert "worker_heartbeats" in inspect(engine).get_table_names()
        # Spec 096: 0045 downgrades and upgrades on its own, removing only its own table and keeping
        # the earlier audit classifications (a wrong restored mapping would reclassify them).
        audit_def = text(
            "SELECT pg_get_functiondef('public.butler_audit_summary(text,timestamptz,integer)'::regprocedure)"
        )
        migrate("downgrade", "0044_worker_heartbeats")
        assert "capacity_observations" not in inspect(engine).get_table_names()
        assert "worker_heartbeats" in inspect(engine).get_table_names()
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
        assert "operations.worker_status" in body
        assert "operations.recovery_status" in body
        assert "operations.capacity_status" not in body
        migrate("upgrade", "head")
        migrate("check")
        assert "capacity_observations" in inspect(engine).get_table_names()
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
        assert "operations.worker_status" in body
        assert "operations.recovery_status" in body
        assert "operations.capacity_status" in body
        # Spec 097: 0046 downgrades and upgrades on its own, removing only its own table.
        migrate("downgrade", "0045_capacity_observations")
        assert "routine_holidays" not in inspect(engine).get_table_names()
        assert "capacity_observations" in inspect(engine).get_table_names()
        migrate("upgrade", "head")
        migrate("check")
        assert "routine_holidays" in inspect(engine).get_table_names()
        # Spec 100: 0048 only widens a constraint; downgrading keeps the table and every other rule's rows, and
        # removes the rows its own rule made, which the narrower constraint would refuse.
        needs_owner = uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id,slug,display_name,is_active,created_at,updated_at) "
                    "VALUES (:id,'synthetic-needs-0048','Synthetic',true,now(),now())"
                ),
                {"id": needs_owner},
            )
            for rule, kind in (
                ("calendar_overload_day", "calendar_source"),
                ("task_overdue", "manual_task"),
            ):
                connection.execute(
                    text(
                        "INSERT INTO needs_candidate_states (id, owner_id, scope_key, rule, source_type, source_id, "
                        "state, snoozed_until, created_at, updated_at) VALUES (gen_random_uuid(), :owner, "
                        "'household_shared', :rule, :kind, gen_random_uuid(), 'dismissed', NULL, now(), now())"
                    ),
                    {"owner": needs_owner, "rule": rule, "kind": kind},
                )
        migrate("downgrade", "0047_needs_candidate_states")
        assert "needs_candidate_states" in inspect(engine).get_table_names()
        with engine.begin() as connection:
            kept = (
                connection.execute(
                    text("SELECT rule FROM needs_candidate_states WHERE owner_id = :owner"),
                    {"owner": needs_owner},
                )
                .scalars()
                .all()
            )
            assert kept == ["task_overdue"]
            connection.execute(
                text("DELETE FROM needs_candidate_states WHERE owner_id = :owner"),
                {"owner": needs_owner},
            )
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": needs_owner})
        (check,) = [
            c["sqltext"]
            for c in inspect(engine).get_check_constraints("needs_candidate_states")
            if c["name"] == "ck_needs_candidate_rule"
        ]
        assert "calendar_overload_day" not in check
        migrate("upgrade", "head")
        migrate("check")
        # Spec 099: 0047 downgrades and upgrades on its own, removing only its own table.
        migrate("downgrade", "0046_routine_holidays")
        assert "needs_candidate_states" not in inspect(engine).get_table_names()
        assert "routine_holidays" in inspect(engine).get_table_names()
        migrate("upgrade", "head")
        migrate("check")
        assert "needs_candidate_states" in inspect(engine).get_table_names()
        # Spec 111: 0052 only widens a constraint. Old confirm, snooze and dismiss rows read the same;
        # a downgrade refuses, changing nothing, while a neutral (undone) row exists; with none it
        # restores the earlier constraint, keeps every row, and audit history survives both ways.
        undo_owner = uuid.uuid4()
        old_rows = (
            ("task_overdue", "manual_task", "dismissed", None),
            ("task_due", "manual_task", "confirmed", None),
            ("approval_pending", "approval", None, "2999-01-01T00:00:00Z"),
        )
        insert_choice = text(
            "INSERT INTO needs_candidate_states (id, owner_id, scope_key, rule, source_type, source_id, "
            "state, snoozed_until, created_at, updated_at) VALUES (gen_random_uuid(), :owner, "
            "'household_shared', :rule, :kind, gen_random_uuid(), :state, CAST(:until AS timestamptz), "
            "now(), now())"
        )
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO users (id,slug,display_name,is_active,created_at,updated_at) "
                    "VALUES (:id,'synthetic-needs-0052','Synthetic',true,now(),now())"
                ),
                {"id": undo_owner},
            )
            for rule, kind, state, until in old_rows:
                connection.execute(
                    insert_choice,
                    {
                        "owner": undo_owner,
                        "rule": rule,
                        "kind": kind,
                        "state": state,
                        "until": until,
                    },
                )
            connection.execute(
                insert_choice,
                {
                    "owner": undo_owner,
                    "rule": "document_review",
                    "kind": "document",
                    "state": None,
                    "until": None,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO audit_events (id, occurred_at, environment, initiator_type, initiator_id, "
                    "scope_key, event_type, entity_type, entity_id, source_context, result_status, "
                    "metadata_json) VALUES (gen_random_uuid(), now(), 'test', 'human', :owner, "
                    "'household_shared', 'needs.undone', 'document', 'synthetic-0052', '{}', 'success', "
                    '\'{"from": "dismissed"}\')'
                ),
                {"owner": str(undo_owner)},
            )
        choice_state = text(
            "SELECT rule, state, snoozed_until IS NOT NULL FROM needs_candidate_states "
            "WHERE owner_id = :owner ORDER BY rule"
        )
        audit_count = text("SELECT count(*) FROM audit_events WHERE event_type = 'needs.undone'")
        with engine.connect() as connection:
            before_rows = connection.execute(choice_state, {"owner": undo_owner}).all()
            audit_before = connection.execute(audit_count).scalar()
        assert len(before_rows) == 4 and audit_before >= 1
        refused = subprocess.run(
            ["alembic", "downgrade", "0051_asset_version_catalogue"],
            cwd=backend,
            capture_output=True,
            text=True,
            check=False,
        )
        assert refused.returncode != 0
        assert "Refusing to downgrade" in refused.stdout + refused.stderr
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
                == "0052_needs_choice_undo"
            )
            assert connection.execute(choice_state, {"owner": undo_owner}).all() == before_rows
            assert connection.execute(audit_count).scalar() == audit_before
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM needs_candidate_states "
                    "WHERE owner_id = :owner AND state IS NULL AND snoozed_until IS NULL"
                ),
                {"owner": undo_owner},
            )
        migrate("downgrade", "0051_asset_version_catalogue")
        with engine.connect() as connection:
            kept_rows = connection.execute(choice_state, {"owner": undo_owner}).all()
            assert kept_rows == [row for row in before_rows if row[0] != "document_review"]
            assert connection.execute(audit_count).scalar() == audit_before
        refusal = pytest.raises(IntegrityError, match="ck_needs_candidate_choice")
        with refusal, engine.begin() as connection:
            connection.execute(
                insert_choice,
                {
                    "owner": undo_owner,
                    "rule": "document_review",
                    "kind": "document",
                    "state": None,
                    "until": None,
                },
            )
        migrate("upgrade", "head")
        migrate("check")
        with engine.begin() as connection:
            assert connection.execute(choice_state, {"owner": undo_owner}).all() == kept_rows
            assert connection.execute(audit_count).scalar() == audit_before
            connection.execute(
                insert_choice,
                {
                    "owner": undo_owner,
                    "rule": "document_review",
                    "kind": "document",
                    "state": None,
                    "until": None,
                },
            )
            connection.execute(
                text("DELETE FROM needs_candidate_states WHERE owner_id = :owner"),
                {"owner": undo_owner},
            )
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": undo_owner})
        # Spec 102: 0049 downgrades and upgrades on its own, removing only its own table.
        migrate("downgrade", "0048_needs_calendar_rule")
        assert "connector_policies" not in inspect(engine).get_table_names()
        assert "needs_candidate_states" in inspect(engine).get_table_names()
        migrate("upgrade", "head")
        migrate("check")
        assert "connector_policies" in inspect(engine).get_table_names()
        # Spec 110: 0051 downgrades and upgrades on its own. A target with an observation pointing
        # at it is present, so the drop order matters; the 0050 audit mapping is restored exactly.
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO asset_version_targets (asset,target_version) "
                    "VALUES ('database_engine','16.4')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO asset_version_observations (asset,status,observed_version) "
                    "VALUES ('database_engine','reported','16.3')"
                )
            )
        migrate("downgrade", "0050_cert_model_observations")
        names = set(inspect(engine).get_table_names())
        assert "asset_version_targets" not in names
        assert "asset_version_observations" not in names
        assert {"certificate_observations", "model_availability_observations"} <= names
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
            functions = (
                connection.execute(
                    text(
                        "SELECT proname FROM pg_proc WHERE proname LIKE 'butler\\_asset\\_version%'"
                    )
                )
                .scalars()
                .all()
            )
        for kept in ("worker_status", "capacity_status", "certificate_status", "model_status"):
            assert f"operations.{kept}" in body
        assert "operations.asset_version_status" not in body
        assert functions == []
        migrate("upgrade", "head")
        migrate("check")
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
            count = connection.execute(text("SELECT count(*) FROM asset_version_targets")).scalar()
        assert "operations.asset_version_status" in body and "operations.model_status" in body
        assert count == 0
        # Spec 109: 0050 downgrades and upgrades on its own, removes only its own tables and trigger
        # functions, and restores the 0045 audit mapping (earlier classifications stay).
        migrate("downgrade", "0049_connector_policy")
        names = set(inspect(engine).get_table_names())
        assert "certificate_observations" not in names
        assert "model_availability_observations" not in names
        assert "connector_policies" in names and "capacity_observations" in names
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
            functions = (
                connection.execute(
                    text(
                        "SELECT proname FROM pg_proc WHERE proname LIKE 'butler\\_%\\_observations\\_clock'"
                    )
                )
                .scalars()
                .all()
            )
        for kept in ("worker_status", "recovery_status", "capacity_status"):
            assert f"operations.{kept}" in body
        assert "operations.certificate_status" not in body
        assert "operations.model_status" not in body
        assert functions == ["butler_capacity_observations_clock"]
        migrate("upgrade", "head")
        migrate("check")
        names = set(inspect(engine).get_table_names())
        assert {"certificate_observations", "model_availability_observations"} <= names
        with engine.connect() as connection:
            body = connection.execute(audit_def).scalar_one()
        for added in ("certificate_status", "model_status", "capacity_status"):
            assert f"operations.{added}" in body
        # Spec 084: 0041 downgrades and upgrades on its own, removing only its own table.
        migrate("downgrade", "0040_filing_folder_authority")
        assert "recovery_observations" not in inspect(engine).get_table_names()
        migrate("upgrade", "head")
        migrate("check")
        assert "recovery_observations" in inspect(engine).get_table_names()
        # Destructive downgrade only inside explicitly opted-in disposable test databases.
        migrate("downgrade", "base")
        assert "users" not in inspect(engine).get_table_names()
        assert "work" not in inspect(engine).get_schema_names()
        migrate("upgrade", "head")
    finally:
        engine.dispose()
