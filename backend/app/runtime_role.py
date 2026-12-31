"""Privileged development/test role setup. Never run from the web API."""

import os

import psycopg
from psycopg import sql

from app.config import settings

ROLE = "butler_runtime"


def configure(connection, password: str) -> None:
    if len(password) < 24 or "CHANGE_ME" in password.upper():
        raise ValueError("A distinct generated runtime password is required")
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database()")
        owner, database = cursor.fetchone()
        if owner == ROLE:
            raise ValueError("Use the privileged migration connection")
        # This public namespace is a fresh-installation schema. Reject older or
        # unrelated databases before altering role credentials or privileges.
        expected_scopes = {
            "member_a_private",
            "member_b_private",
            "parents_child",
            "member_business",
        }
        cursor.execute(
            "SELECT key FROM public.scopes WHERE key = ANY(%s)", (list(expected_scopes),)
        )
        if {row[0] for row in cursor.fetchall()} != expected_scopes:
            raise ValueError(
                "Public snapshot requires a fresh generic-scope database; no role changes made"
            )
        cursor.execute("SELECT oid FROM pg_roles WHERE rolname = %s", (ROLE,))
        existing = cursor.fetchone()
        if existing:
            cursor.execute("SELECT 1 FROM pg_auth_members WHERE member = %s LIMIT 1", existing)
            if cursor.fetchone():
                raise ValueError("Runtime role has unreviewed memberships")
            cursor.execute(
                "SELECT 1 FROM pg_class WHERE relowner=%s UNION ALL SELECT 1 FROM pg_namespace WHERE nspowner=%s UNION ALL SELECT 1 FROM pg_database WHERE datdba=%s UNION ALL SELECT 1 FROM pg_proc WHERE proowner=%s LIMIT 1",
                existing * 4,
            )
            if cursor.fetchone():
                raise ValueError("Runtime role owns database objects")
        else:
            cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(ROLE)))
        cursor.execute("SET LOCAL password_encryption = 'scram-sha-256'")
        cursor.execute(
            sql.SQL(
                "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(ROLE), sql.Literal(password))
        )
        cursor.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Reset column grants as well; table-level REVOKE does not erase them.
        cursor.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema='public'"
        )
        columns_by_table = {}
        for table, column in cursor.fetchall():
            columns_by_table.setdefault(table, []).append(column)
        for table, columns in columns_by_table.items():
            cursor.execute(
                sql.SQL("REVOKE ALL PRIVILEGES ({}) ON TABLE public.{} FROM {}").format(
                    sql.SQL(", ").join(sql.Identifier(column) for column in columns),
                    sql.Identifier(table),
                    sql.Identifier(ROLE),
                )
            )
        cursor.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cursor.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON DATABASE {} FROM {}").format(
                sql.Identifier(database), sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("REVOKE CREATE, TEMPORARY ON DATABASE {} FROM PUBLIC").format(
                sql.Identifier(database)
            )
        )
        cursor.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database), sql.Identifier(ROLE)
            )
        )
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(ROLE)))
        for table in (
            "users",
            "scopes",
            "user_scopes",
            "auth_credentials",
            "work_workspaces",
            "work_access_grants",
        ):
            cursor.execute(
                sql.SQL("GRANT SELECT ON TABLE public.{} TO {}").format(
                    sql.Identifier(table), sql.Identifier(ROLE)
                )
            )
        # PostgreSQL row locks require UPDATE on at least one column. Keep
        # account identity, active status and scope administration read-only.
        cursor.execute(
            sql.SQL("GRANT UPDATE (updated_at) ON public.users TO {}").format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (password_hash, changed_at) ON public.auth_credentials TO {}"
            ).format(sql.Identifier(ROLE))
        )
        for table in (
            "auth_sessions",
            "auth_rate_windows",
            "approvals",
            "durable_jobs",
            "job_outbox",
            "memory_records",
            "manual_tasks",
            "calendar_sources",
            "calendar_series",
            "calendar_overrides",
            "calendar_sync_state",
            "routines",
            "invoice_reviews",
            "installation_config",
            "financial_records",
            "document_records",
            "task_reminders",
            "reminder_preferences",
            "notification_deliveries",
            "filing_executions",
        ):
            cursor.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE ON TABLE public.{} TO {}").format(
                    sql.Identifier(table), sql.Identifier(ROLE)
                )
            )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.memory_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.memory_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.task_reminder_events, public.notification_delivery_events, public.filing_execution_events TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.filing_execution_events TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # The application role reads the folder write authority and can never grant it.
        cursor.execute(
            sql.SQL("GRANT SELECT ON public.filing_folder_authority TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 120 (provisional number): background OCR jobs are sealed. The role may add a job and change
        # only its mutable columns; identity columns, DELETE and TRUNCATE are never granted.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.ocr_jobs TO {}").format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (state, revision, attempts, retries, reason, outcome, result_revision, pages, "
                "updated_at, next_attempt_at, lease_expires_at, started_at, finished_at) "
                "ON public.ocr_jobs TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 122 (provisional number): OIDC sign-in. The role records pending facts and opens sessions for an
        # existing link; it can never insert or change a link, approve or revoke a browser, or insert an
        # enrolment (those are the privileged local operator connection). No DELETE or TRUNCATE anywhere.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT ON public.oidc_links, public.oidc_browsers, public.oidc_enrollments TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT INSERT ON public.oidc_browsers TO {}").format(sql.Identifier(ROLE))
        )
        # Owner decision O7: a successful sign-in renews the browser's 180 days. This one column is the only thing
        # the role may change on a browser; the trigger refuses a backward, future or post-expiry value.
        cursor.execute(
            sql.SQL("GRANT UPDATE (last_signin_at) ON public.oidc_browsers TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (state, pending_issuer, pending_subject, pending_hint, recorded_at) "
                "ON public.oidc_enrollments TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.oidc_transactions, public.oidc_sessions TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (consumed_at, code_verifier) ON public.oidc_transactions TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 095: workers overwrite their own latest heartbeat; nothing deletes rows.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON public.worker_heartbeats TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 096: a recorder overwrites the latest sample per category; nothing deletes rows.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON public.capacity_observations TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 109: a recorder overwrites the latest statement per key; nothing deletes rows.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE ON public.certificate_observations, "
                "public.model_availability_observations TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 110: a recorder overwrites the latest statement per asset; nothing deletes rows.
        # Approved targets are administrative custody: the application role may only read them.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE ON public.asset_version_observations TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT SELECT ON public.asset_version_targets TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 097: members declare and remove holiday dates; rows are never updated or truncated.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT, DELETE ON public.routine_holidays TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 099: a viewer's latest candidate choice is overwritten; nothing deletes rows.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON public.needs_candidate_states TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 102: revocation is an update; nothing deletes a permission row.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE ON public.connector_policies TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 084: recorded recovery observations are read-only to the application.
        cursor.execute(
            sql.SQL("GRANT SELECT ON public.recovery_observations TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.routine_revisions, public.routine_occurrences TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.routine_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.email_envelopes TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (state, original_message, attachment_filename, attachment_sha256, forgotten_at) ON public.email_envelopes TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.installation_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.invoice_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.invoice_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.calendar_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.calendar_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Calendar provider mode (migration 0035): no DELETE or TRUNCATE anywhere. Links are
        # immutable except provider_ref -> NULL; the change log is append-only except snapshot.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.calendar_provider_links TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (provider_ref) ON public.calendar_provider_links TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.calendar_changes TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.calendar_changes TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.manual_task_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (snapshot) ON public.manual_task_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.document_archive_bindings TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.document_versions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (snapshot, original_bytes) ON public.document_versions TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 121 (migration 0057), the reviewed minimum for the childcare journal.
        # Journals and members are read-only: provisioning and revocation are operator actions.
        # An entry head can only move its revision pointer; revisions and receipts are append-only.
        # No DELETE, TRUNCATE, row-locking of members or function grant is given.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT ON public.care_journals, public.care_journal_members TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.care_entries TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (current_revision) ON public.care_entries TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.care_entry_revisions, "
                "public.care_confirmation_receipts TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 134 slice B (migration 0063): the parents' decisions about foods, append-only.
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.care_food_decisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Spec 140 (migration 0064): medicine plans and cleared reminders, append-only.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.care_medicine_plans, "
                "public.care_reminder_marks TO {}"
            ).format(sql.Identifier(ROLE))
        )
        # Spec 148 step B (migration 0065): a key can be made and ended, a text added and closed. Guards in the
        # database refuse any other change with these columns. No DELETE.
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT ON public.care_capture_keys, public.care_captures TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE (ended_at) ON public.care_capture_keys TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT UPDATE (text, state, closed_by, closed_at) ON public.care_captures TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT INSERT ON public.audit_events TO {}").format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT SELECT ON public.work_confirmation_requests TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL(
                "GRANT INSERT(workspace_id,record_id,review_preparation_id,reviewed_revision,actor_id,session_id,request_id,expires_at) ON public.work_confirmation_requests TO {}"
            ).format(sql.Identifier(ROLE))
        )
        cursor.execute(
            sql.SQL("GRANT SELECT, INSERT ON public.financial_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        cursor.execute(
            sql.SQL("GRANT UPDATE(snapshot) ON public.financial_revisions TO {}").format(
                sql.Identifier(ROLE)
            )
        )
        # Verify only a bound digest receipt/deadline and lock the chosen private membership.
        # Runtime retains no SELECT on audit_events and no UPDATE on user_scopes.
        for function in (
            "butler_lock_discovery_scope(uuid,text)",
            "butler_lock_task_scope(uuid,text)",
            "butler_lock_finance_scope(uuid,text)",
            "butler_lock_installation_scope(uuid,text)",
            "butler_discovery_review_deadline(uuid,uuid,uuid,text,text,integer)",
            "butler_audit_summary(text,timestamptz,integer)",
            "butler_folder_epoch()",
        ):
            cursor.execute(
                sql.SQL("GRANT EXECUTE ON FUNCTION public.{} TO {}").format(
                    sql.SQL(function), sql.Identifier(ROLE)
                )
            )
        cursor.execute(
            sql.SQL("ALTER ROLE {} SET search_path TO pg_catalog, public").format(
                sql.Identifier(ROLE)
            )
        )


def main() -> None:
    if settings.env not in {"development", "test", "family_alpha"}:
        raise RuntimeError("Role setup is development/test or the family installation only")
    if settings.env == "test" and not settings.postgres_db.startswith("butler_test"):
        raise RuntimeError("Tests require a disposable butler_test database")
    password = os.environ.get("BUTLER_RUNTIME_PASSWORD", "")
    if password == settings.postgres_password.get_secret_value():
        raise ValueError("Runtime and migration credentials must differ")
    try:
        with psycopg.connect(
            host=settings.postgres_host,
            port=settings.postgres_port,
            dbname=settings.postgres_db,
            user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            connect_timeout=5,
        ) as connection:
            configure(connection, password)
    except psycopg.Error:
        # Do not print DDL, role passwords, connection details or raw driver errors.
        raise RuntimeError(
            "Runtime role setup failed; review privileged database configuration"
        ) from None
    print("Restricted runtime role configured; no secrets displayed")


if __name__ == "__main__":
    main()
