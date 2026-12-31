import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.db import Base

JSON_TYPE = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Scope(Base):
    __tablename__ = "scopes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(96), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UserScope(Base):
    __tablename__ = "user_scopes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    scope_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("scopes.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    action_type: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    request_payload: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    policy_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_occurred_at", "occurred_at"),
        Index("ix_audit_events_scope_key", "scope_key"),
        Index("ix_audit_events_event_type", "event_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    environment: Mapped[str] = mapped_column(String(32), nullable=False)
    initiator_type: Mapped[str] = mapped_column(String(32), nullable=False)
    initiator_id: Mapped[str] = mapped_column(String(128), nullable=False)
    worker: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    approval_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("approvals.id", ondelete="SET NULL"), nullable=True
    )
    source_context: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    before_json: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)
    after_json: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)
    result_status: Mapped[str] = mapped_column(String(32), nullable=False)
    model_runtime: Mapped[str | None] = mapped_column(String(256), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)


class Credential(Base):
    __tablename__ = "auth_credentials"
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthRateWindow(Base):
    __tablename__ = "auth_rate_windows"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)


class DurableJob(Base):
    __tablename__ = "durable_jobs"
    __table_args__ = (
        UniqueConstraint("requested_by", "idempotency_hash", name="uq_job_request_key"),
        CheckConstraint(
            "status IN ('queued','running','succeeded','dead_letter')", name="ck_job_status"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("approvals.id"), unique=True, nullable=False
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    action_type: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    result_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobOutbox(Base):
    __tablename__ = "job_outbox"
    __table_args__ = (
        CheckConstraint(
            "state IN ('pending','leased','done','dead_letter')", name="ck_outbox_state"
        ),
        CheckConstraint("attempts >= 0 AND attempts <= 3", name="ck_outbox_attempts"),
        CheckConstraint(
            "(state = 'leased' AND lease_hash IS NOT NULL AND lease_until IS NOT NULL) OR (state <> 'leased' AND lease_hash IS NULL AND lease_until IS NULL)",
            name="ck_outbox_lease",
        ),
        Index("ix_outbox_ready", "state", "available_at", "lease_until"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("durable_jobs.id"), nullable=False, unique=True
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    lease_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


MEMORY_JSON = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


class MemoryRecord(Base):
    __tablename__ = "memory_records"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_memory_revision"),
        CheckConstraint(
            "kind IN ('profile','preference','experience','procedure','context')",
            name="ck_memory_kind",
        ),
        CheckConstraint("state IN ('active','forgotten')", name="ck_memory_state"),
        CheckConstraint(
            "(state='active' AND title IS NOT NULL AND content IS NOT NULL AND source_type IS NOT NULL AND source_reference IS NOT NULL AND assessment IS NOT NULL AND assessment IN ('confirmed','tentative')) OR (state='forgotten' AND title IS NULL AND content IS NULL AND source_type IS NULL AND source_reference IS NULL AND assessment IS NULL AND expires_at IS NULL)",
            name="ck_memory_content",
        ),
        CheckConstraint(
            "state='forgotten' OR kind<>'context' OR expires_at IS NOT NULL",
            name="ck_memory_context_expiry",
        ),
        Index("ix_memory_scope_owner_id", "scope_key", "owner_id", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    content: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    source_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    assessment: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class MemoryRevision(Base):
    __tablename__ = "memory_revisions"
    __table_args__ = (
        UniqueConstraint("memory_id", "revision", name="uq_memory_revision"),
        CheckConstraint("revision >= 1", name="ck_memory_history_revision"),
        Index("ix_memory_history", "memory_id", "revision"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    memory_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("memory_records.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class WorkWorkspace(Base):
    """Identity registry only. Never store employer content in this table."""

    __tablename__ = "work_workspaces"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class WorkGrant(Base):
    __tablename__ = "work_access_grants"
    __table_args__ = (CheckConstraint("capability = 'work_private'", name="ck_work_capability"),)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("work_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    capability: Mapped[str] = mapped_column(String(32), nullable=False, default="work_private")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class WorkConfirmationRequest(Base):
    """Metadata queue only; content and consumption stay in private work storage."""

    __tablename__ = "work_confirmation_requests"
    __table_args__ = (
        UniqueConstraint("workspace_id", "actor_id", "session_id", "request_id"),
        UniqueConstraint("workspace_id", "review_preparation_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    review_preparation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reviewed_revision: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False)
    applied_revision: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    reason_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ManualTask(Base):
    """Human-controlled agenda, independent of legacy execution tasks."""

    __tablename__ = "manual_tasks"
    __table_args__ = (
        CheckConstraint("revision >= 1", name="ck_manual_task_revision"),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_manual_task_scope",
        ),
        CheckConstraint("state IN ('active','forgotten')", name="ck_manual_task_state"),
        CheckConstraint(
            "assignee_id IS NULL OR assignee_id=owner_id OR scope_key='household_shared'",
            name="ck_manual_task_assignee",
        ),
        CheckConstraint(
            "(state='active' AND title IS NOT NULL AND length(trim(title)) BETWEEN 1 AND 160 AND details IS NOT NULL AND source_reference IS NOT NULL AND length(trim(source_reference)) BETWEEN 1 AND 512 AND status IN ('open','done','cancelled') AND status IS NOT NULL AND ((status='open' AND completed_at IS NULL AND cancelled_at IS NULL) OR (status='done' AND completed_at IS NOT NULL AND cancelled_at IS NULL) OR (status='cancelled' AND cancelled_at IS NOT NULL AND completed_at IS NULL))) OR (state='forgotten' AND title IS NULL AND details IS NULL AND source_reference IS NULL AND status IS NULL AND due_at IS NULL AND assignee_id IS NULL AND completed_at IS NULL AND cancelled_at IS NULL)",
            name="ck_manual_task_content",
        ),
        Index("ix_manual_task_scope_owner", "scope_key", "owner_id", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(160))
    details: Mapped[str | None] = mapped_column(String(4000))
    source_reference: Mapped[str | None] = mapped_column(String(512))
    status: Mapped[str | None] = mapped_column(String(16))
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ManualTaskRevision(Base):
    __tablename__ = "manual_task_revisions"
    __table_args__ = (
        UniqueConstraint("task_id", "revision", name="uq_manual_task_revision"),
        CheckConstraint("revision >= 1", name="ck_manual_task_history_revision"),
        CheckConstraint(
            "operation IN ('created','corrected','delegated','completed','cancelled','reopened','forgotten')",
            name="ck_manual_task_operation",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("manual_tasks.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TaskReminder(Base):
    __tablename__ = "task_reminders"
    __table_args__ = (
        UniqueConstraint("task_id", name="uq_task_reminder_task"),
        CheckConstraint(
            "revision>=1 AND cycle>=1 AND policy_revision>=0 AND task_revision>=1",
            name="ck_reminder_versions",
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_reminder_scope",
        ),
        CheckConstraint(
            "state IN ('scheduled','delivered','acknowledged','cancelled')",
            name="ck_reminder_state",
        ),
        CheckConstraint(
            "(state='scheduled' AND next_attempt_at IS NOT NULL AND next_attempt_at>=scheduled_at AND delivered_at IS NULL) OR (state IN ('delivered','acknowledged') AND next_attempt_at IS NULL AND delivered_at IS NOT NULL) OR (state='cancelled' AND next_attempt_at IS NULL)",
            name="ck_reminder_delivery",
        ),
        CheckConstraint(
            "reason IS NULL OR reason IN ('quiet_hours','daily_limit','owner_unavailable','scope_unavailable','task_closed','task_forgotten','cancelled_by_owner')",
            name="ck_reminder_reason",
        ),
        Index("ix_reminder_due", "state", "next_attempt_at", "id"),
        Index("ix_reminder_owner_scope", "owner_id", "scope_key", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("manual_tasks.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    cycle: Mapped[int] = mapped_column(Integer, nullable=False)
    policy_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    task_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TaskReminderEvent(Base):
    __tablename__ = "task_reminder_events"
    __table_args__ = (
        UniqueConstraint("reminder_id", "revision", name="uq_reminder_event_revision"),
        CheckConstraint("revision>=1", name="ck_reminder_event_revision"),
        CheckConstraint(
            "operation IN ('scheduled','rescheduled','delivered','deferred','acknowledged','cancelled')",
            name="ck_reminder_event_operation",
        ),
        Index("ix_reminder_deliveries", "owner_id", "operation", "recorded_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reminder_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("task_reminders.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)


class ReminderPreferences(Base):
    __tablename__ = "reminder_preferences"
    __table_args__ = (
        CheckConstraint(
            "revision>=1 AND daily_limit BETWEEN 1 AND 20 AND quiet_start BETWEEN 0 AND 1439 AND quiet_end BETWEEN 0 AND 1439",
            name="ck_reminder_preferences",
        ),
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    quiet_start: Mapped[int] = mapped_column(Integer, nullable=False)
    quiet_end: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("reminder_id", "cycle", name="uq_notification_dedup"),
        CheckConstraint(
            "revision>=1 AND cycle>=1 AND attempts BETWEEN 0 AND 3", name="ck_notification_versions"
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_notification_scope",
        ),
        CheckConstraint("channel IN ('synthetic')", name="ck_notification_channel"),
        CheckConstraint(
            "state IN ('pending','delivered','failed','unknown','cancelled')",
            name="ck_notification_state",
        ),
        CheckConstraint(
            "(state='pending' AND next_attempt_at IS NOT NULL AND resolved_at IS NULL) OR (state='unknown' AND next_attempt_at IS NOT NULL AND attempt_started_at IS NULL AND resolved_at IS NULL) OR (state IN ('delivered','failed','cancelled') AND next_attempt_at IS NULL AND attempt_started_at IS NULL AND resolved_at IS NOT NULL)",
            name="ck_notification_timing",
        ),
        CheckConstraint(
            "reason IS NULL OR reason IN ('quiet_hours','daily_limit','paused','transient_error','rejected','attempts_exhausted','ambiguous_outcome','reconciled_absent','owner_unavailable','scope_unavailable','reminder_closed')",
            name="ck_notification_reason",
        ),
        Index("ix_notification_due", "state", "next_attempt_at", "id"),
        Index("ix_notification_owner_scope", "owner_id", "scope_key", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    reminder_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("task_reminders.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    cycle: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NotificationDeliveryEvent(Base):
    __tablename__ = "notification_delivery_events"
    __table_args__ = (
        UniqueConstraint("delivery_id", "revision", name="uq_notification_event_revision"),
        CheckConstraint("revision>=1", name="ck_notification_event_revision"),
        CheckConstraint(
            "operation IN ('enqueued','attempted','delivered','retry_scheduled','deferred','failed','unknown','reconciled','cancelled')",
            name="ck_notification_event_operation",
        ),
        Index("ix_notification_deliveries_day", "owner_id", "operation", "recorded_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    delivery_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("notification_deliveries.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)


class Xid(UserDefinedType):
    """PostgreSQL transaction id, as stored to recognise a re-inserted row."""

    cache_ok = True

    def get_col_spec(self, **_):
        return "xid"


class FilingFolderAuthority(Base):
    """Append-only activations and revocations of local-folder writes (spec 081)."""

    __tablename__ = "filing_folder_authority"
    __table_args__ = (
        CheckConstraint(
            "sequence>=1 AND length(root_id)=36 AND ((kind='activated' AND epoch IS NOT NULL AND length(epoch)=64 AND system_identifier IS NOT NULL AND database_oid IS NOT NULL AND filing_oid IS NOT NULL AND activation_xid IS NOT NULL) OR (kind='revoked' AND epoch IS NULL AND system_identifier IS NULL AND database_oid IS NULL AND filing_oid IS NULL AND activation_xid IS NULL))",
            name="ck_folder_authority",
        ),
    )
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    epoch: Mapped[str | None] = mapped_column(String(64), unique=True)
    root_id: Mapped[str] = mapped_column(String(36), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    system_identifier: Mapped[str | None] = mapped_column(String(32))
    database_oid: Mapped[int | None] = mapped_column(BigInteger)
    filing_oid: Mapped[int | None] = mapped_column(BigInteger)
    activation_xid: Mapped[str | None] = mapped_column(String(12).with_variant(Xid(), "postgresql"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FilingExecution(Base):
    __tablename__ = "filing_executions"
    __table_args__ = (
        UniqueConstraint("document_id", "plan_revision", name="uq_filing_dedup"),
        CheckConstraint(
            "revision>=1 AND plan_revision>=1 AND source_revision>=1 AND attempts BETWEEN 0 AND 3",
            name="ck_filing_versions",
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_filing_scope",
        ),
        CheckConstraint(
            "destination IN ('synthetic','local_folder')", name="ck_filing_destination"
        ),
        CheckConstraint(
            "(destination='synthetic' AND folder_root_id IS NULL AND folder_proof IS NULL AND folder_target IS NULL AND folder_sha256 IS NULL AND folder_size IS NULL) OR (destination='local_folder' AND folder_root_id IS NOT NULL AND length(folder_root_id)=36 AND (folder_proof IS NULL OR length(folder_proof)=64) AND (folder_sha256 IS NULL OR length(folder_sha256)=64) AND (folder_size IS NULL OR folder_size BETWEEN 1 AND 8388608) AND (attempts=0 OR folder_proof IS NOT NULL))",
            name="ck_filing_folder",
        ),
        CheckConstraint(
            "destination_key IS NULL OR length(destination_key)=64", name="ck_filing_key"
        ),
        CheckConstraint(
            "state IN ('pending','filed','failed','unknown','cancelled')", name="ck_filing_state"
        ),
        CheckConstraint(
            "(state='pending' AND next_attempt_at IS NOT NULL AND resolved_at IS NULL) OR (state='unknown' AND next_attempt_at IS NOT NULL AND attempt_started_at IS NULL AND resolved_at IS NULL) OR (state IN ('filed','failed','cancelled') AND next_attempt_at IS NULL AND attempt_started_at IS NULL AND resolved_at IS NOT NULL)",
            name="ck_filing_timing",
        ),
        CheckConstraint(
            "reason IS NULL OR reason IN ('transient_error','collision','attempts_exhausted','ambiguous_outcome','reconciled_absent','cancelled_by_owner','plan_changed','source_changed','owner_unavailable','scope_unavailable','ownership_unproven','authority_expired')",
            name="ck_filing_reason",
        ),
        CheckConstraint(
            "folder_epoch IS NULL OR (destination='local_folder' AND length(folder_epoch)=64)",
            name="ck_filing_epoch",
        ),
        CheckConstraint(
            "folder_consent IS NULL OR (destination='local_folder' AND length(folder_consent)=64)",
            name="ck_filing_consent",
        ),
        CheckConstraint(
            "(attempts=0 AND authorization_consumed_at IS NULL) OR (attempts>0 AND authorization_consumed_at IS NOT NULL)",
            name="ck_filing_consumed",
        ),
        CheckConstraint(
            "scrubbed_at IS NULL OR (destination_key IS NULL AND state IN ('filed','failed','cancelled'))",
            name="ck_filing_scrubbed",
        ),
        Index("ix_filing_due", "state", "next_attempt_at", "id"),
        Index("ix_filing_owner_scope", "owner_id", "scope_key", "id"),
        Index(
            "uq_filing_destination_active",
            "scope_key",
            "destination_key",
            unique=True,
            postgresql_where=text("state IN ('pending','unknown','filed')"),
            sqlite_where=text("state IN ('pending','unknown','filed')"),
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    plan_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    source_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    destination_key: Mapped[str | None] = mapped_column(String(64))
    destination: Mapped[str] = mapped_column(String(16), nullable=False)
    folder_root_id: Mapped[str | None] = mapped_column(String(36))
    folder_epoch: Mapped[str | None] = mapped_column(String(64))
    # Spec 114: digest of the family-alpha consent this request was made under; NULL means the pilot guard.
    folder_consent: Mapped[str | None] = mapped_column(String(64))
    folder_proof: Mapped[str | None] = mapped_column(String(64))
    folder_target: Mapped[str | None] = mapped_column(String(384))
    folder_sha256: Mapped[str | None] = mapped_column(String(64))
    folder_size: Mapped[int | None] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    authorization_consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scrubbed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FilingExecutionEvent(Base):
    __tablename__ = "filing_execution_events"
    __table_args__ = (
        UniqueConstraint("execution_id", "revision", name="uq_filing_event_revision"),
        CheckConstraint("revision>=1", name="ck_filing_event_revision"),
        CheckConstraint(
            "operation IN ('requested','attempted','filed','retry_scheduled','failed','unknown','reconciled','cancelled','scrubbed')",
            name="ck_filing_event_operation",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("filing_executions.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)


class DocumentRecord(Base):
    __tablename__ = "document_records"
    __table_args__ = (
        CheckConstraint("revision>=1", name="ck_document_revision"),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_document_scope",
        ),
        CheckConstraint("state IN ('active','forgotten')", name="ck_document_state"),
        CheckConstraint(
            "(state='active' AND title IS NOT NULL AND length(trim(title)) BETWEEN 1 AND 160 AND filename IS NOT NULL AND source_reference IS NOT NULL AND length(trim(source_reference)) BETWEEN 1 AND 512 AND content_text IS NOT NULL AND length(content_text) BETWEEN 0 AND 32000 AND sha256 IS NOT NULL AND length(sha256)=64 AND byte_size IS NOT NULL AND byte_size BETWEEN 1 AND 8388608 AND reviewed IS NOT NULL AND ((extraction_json IS NULL AND length(content_text)>=1) OR (extraction_json IS NOT NULL AND (reviewed=false OR extraction_json ->> 'status'='ready'))) AND ((ingest_key IS NULL AND ingest_hash IS NULL) OR (ingest_key IS NOT NULL AND ingest_hash IS NOT NULL AND length(ingest_hash)=64))) OR (state='forgotten' AND title IS NULL AND filename IS NULL AND source_reference IS NULL AND content_text IS NULL AND sha256 IS NULL AND byte_size IS NULL AND reviewed IS NULL AND extraction_json IS NULL AND ingest_hash IS NULL)",
            name="ck_document_content",
        ),
        Index("ix_document_scope_owner", "scope_key", "owner_id", "id"),
        UniqueConstraint("owner_id", "ingest_key", name="uq_document_ingest_key"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(160))
    filename: Mapped[str | None] = mapped_column(String(120))
    source_reference: Mapped[str | None] = mapped_column(String(512))
    content_text: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(String(64))
    byte_size: Mapped[int | None] = mapped_column(Integer)
    reviewed: Mapped[bool | None] = mapped_column(Boolean)
    extraction_json: Mapped[dict | None] = mapped_column(MEMORY_JSON)
    ingest_key: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    ingest_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "revision", name="uq_document_version"),
        CheckConstraint("revision>=1", name="ck_document_version_revision"),
        CheckConstraint(
            "operation IN ('uploaded','corrected','replaced','extracted','forgotten')",
            name="ck_document_operation",
        ),
        CheckConstraint(
            "(snapshot IS NULL AND original_bytes IS NULL) OR (snapshot IS NOT NULL AND original_bytes IS NOT NULL)",
            name="ck_document_version_content",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON)
    original_bytes: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DocumentArchiveBinding(Base):
    __tablename__ = "document_archive_bindings"
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), primary_key=True
    )
    root_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CalendarSource(Base):
    __tablename__ = "calendar_sources"
    __table_args__ = (
        CheckConstraint("revision BETWEEN 1 AND 101", name="ck_calendar_revision"),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_calendar_scope",
        ),
        CheckConstraint(
            "(state='active' AND data IS NOT NULL) OR (state='forgotten' AND data IS NULL)",
            name="ck_calendar_content",
        ),
        Index("ix_calendar_scope_owner", "scope_key", "owner_id", "id"),
        Index("uq_calendar_source_identity", "id", "owner_id", "scope_key", unique=True),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CalendarRevision(Base):
    __tablename__ = "calendar_revisions"
    __table_args__ = (
        UniqueConstraint("source_id", "revision", name="uq_calendar_revision"),
        CheckConstraint("revision BETWEEN 1 AND 101", name="ck_calendar_history_revision"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calendar_sources.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


_SCOPES = "'household_shared','member_a_private','member_b_private'"


class CalendarProviderLink(Base):
    """Marks a source as provider-mode (immutable). The PostgreSQL-only constraints and every
    trigger live in migration 0035; the model carries only portable constraints so unit tests on
    SQLite can create the tables."""

    __tablename__ = "calendar_provider_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "owner_id", "scope_key"],
            ["calendar_sources.id", "calendar_sources.owner_id", "calendar_sources.scope_key"],
            name="fk_calendar_link_source",
        ),
        UniqueConstraint("source_id", "owner_id", "scope_key", name="uq_calendar_link_identity"),
        CheckConstraint(f"scope_key IN ({_SCOPES})", name="ck_calendar_link_scope"),
        CheckConstraint("provider_kind IN ('synthetic')", name="ck_calendar_link_kind"),
    )
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    provider_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CalendarSeries(Base):
    __tablename__ = "calendar_series"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "owner_id", "scope_key"],
            [
                "calendar_provider_links.source_id",
                "calendar_provider_links.owner_id",
                "calendar_provider_links.scope_key",
            ],
            name="fk_calendar_series_link",
        ),
        UniqueConstraint(
            "id", "source_id", "owner_id", "scope_key", name="uq_calendar_series_identity"
        ),
        UniqueConstraint("source_id", "uid", name="uq_calendar_series_uid"),
        CheckConstraint(f"scope_key IN ({_SCOPES})", name="ck_calendar_series_scope"),
        CheckConstraint(
            "state IN ('active','deleted','forgotten')", name="ck_calendar_series_state"
        ),
        CheckConstraint(
            "kind IS NULL OR kind IN ('timed','all_day')", name="ck_calendar_series_kind"
        ),
        CheckConstraint(
            "status IS NULL OR status IN ('confirmed','tentative','cancelled')",
            name="ck_calendar_series_status",
        ),
        CheckConstraint("sequence >= 0", name="ck_calendar_series_sequence"),
        CheckConstraint("revision >= 1", name="ck_calendar_series_revision"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds BETWEEN 1 AND 2678400",
            name="ck_calendar_series_duration_seconds",
        ),
        CheckConstraint(
            "duration_days IS NULL OR duration_days BETWEEN 1 AND 31",
            name="ck_calendar_series_duration_days",
        ),
        CheckConstraint(
            "title IS NULL OR length(trim(title)) > 0", name="ck_calendar_series_title"
        ),
        CheckConstraint(
            "(state = 'forgotten' AND uid IS NULL) OR (state <> 'forgotten' AND uid IS NOT NULL)",
            name="ck_calendar_series_uid",
        ),
        CheckConstraint(
            "(state = 'deleted') = (deleted_at IS NOT NULL)", name="ck_calendar_series_deleted_at"
        ),
        CheckConstraint(
            "(state = 'active' AND status IS NOT NULL AND title IS NOT NULL"
            " AND exdates IS NOT NULL AND rdates IS NOT NULL"
            " AND ((kind = 'timed' AND start_local IS NOT NULL AND zone IS NOT NULL"
            " AND duration_seconds IS NOT NULL AND start_date IS NULL AND duration_days IS NULL)"
            " OR (kind = 'all_day' AND start_date IS NOT NULL AND duration_days IS NOT NULL"
            " AND start_local IS NULL AND zone IS NULL AND duration_seconds IS NULL)))"
            " OR (state IN ('deleted','forgotten') AND kind IS NULL AND status IS NULL"
            " AND title IS NULL AND start_local IS NULL AND start_date IS NULL AND zone IS NULL"
            " AND duration_seconds IS NULL AND duration_days IS NULL AND rule IS NULL"
            " AND exdates IS NULL AND rdates IS NULL AND provider_version IS NULL)",
            name="ck_calendar_series_content",
        ),
        Index("ix_calendar_series_source_state", "source_id", "state"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    uid: Mapped[str | None] = mapped_column(String(255), nullable=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    start_local: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    zone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    exdates: Mapped[list | None] = mapped_column(MEMORY_JSON, nullable=True)
    rdates: Mapped[list | None] = mapped_column(MEMORY_JSON, nullable=True)
    provider_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarOverride(Base):
    __tablename__ = "calendar_overrides"
    __table_args__ = (
        ForeignKeyConstraint(
            ["series_id", "source_id", "owner_id", "scope_key"],
            [
                "calendar_series.id",
                "calendar_series.source_id",
                "calendar_series.owner_id",
                "calendar_series.scope_key",
            ],
            name="fk_calendar_override_series",
        ),
        UniqueConstraint(
            "id", "source_id", "owner_id", "scope_key", name="uq_calendar_override_identity"
        ),
        UniqueConstraint("series_id", "recurrence_id", name="uq_calendar_override_instance"),
        CheckConstraint(f"scope_key IN ({_SCOPES})", name="ck_calendar_override_scope"),
        CheckConstraint(
            "state IN ('active','deleted','forgotten')", name="ck_calendar_override_state"
        ),
        CheckConstraint(
            "status IS NULL OR status IN ('confirmed','tentative','cancelled')",
            name="ck_calendar_override_status",
        ),
        CheckConstraint("sequence >= 0", name="ck_calendar_override_sequence"),
        CheckConstraint("revision >= 1", name="ck_calendar_override_revision"),
        CheckConstraint(
            "duration IS NULL OR duration BETWEEN 1 AND 2678400",
            name="ck_calendar_override_duration",
        ),
        CheckConstraint(
            "title IS NULL OR length(trim(title)) > 0", name="ck_calendar_override_title"
        ),
        CheckConstraint(
            "NOT deleted_by_cascade OR state = 'deleted'", name="ck_calendar_override_cascade"
        ),
        CheckConstraint(
            "(state = 'deleted') = (deleted_at IS NOT NULL)", name="ck_calendar_override_deleted_at"
        ),
        CheckConstraint(
            "(state = 'active' AND status IS NOT NULL)"
            " OR (state IN ('deleted','forgotten') AND status IS NULL AND start_wall IS NULL"
            " AND duration IS NULL AND title IS NULL)",
            name="ck_calendar_override_content",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    series_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    recurrence_id: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    deleted_by_cascade: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    start_wall: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str | None] = mapped_column(String(160), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarChange(Base):
    __tablename__ = "calendar_changes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "owner_id", "scope_key"],
            [
                "calendar_provider_links.source_id",
                "calendar_provider_links.owner_id",
                "calendar_provider_links.scope_key",
            ],
            name="fk_calendar_change_link",
        ),
        ForeignKeyConstraint(
            ["series_id", "source_id", "owner_id", "scope_key"],
            [
                "calendar_series.id",
                "calendar_series.source_id",
                "calendar_series.owner_id",
                "calendar_series.scope_key",
            ],
            name="fk_calendar_change_series",
        ),
        ForeignKeyConstraint(
            ["override_id", "source_id", "owner_id", "scope_key"],
            [
                "calendar_overrides.id",
                "calendar_overrides.source_id",
                "calendar_overrides.owner_id",
                "calendar_overrides.scope_key",
            ],
            name="fk_calendar_change_override",
        ),
        UniqueConstraint("source_id", "seq", name="uq_calendar_change_seq"),
        CheckConstraint(f"scope_key IN ({_SCOPES})", name="ck_calendar_change_scope"),
        CheckConstraint("seq BETWEEN 1 AND 5000", name="ck_calendar_change_seq"),
        CheckConstraint("entity IN ('series','override')", name="ck_calendar_change_entity"),
        CheckConstraint(
            "(entity = 'series' AND series_id IS NOT NULL AND override_id IS NULL)"
            " OR (entity = 'override' AND override_id IS NOT NULL AND series_id IS NULL)",
            name="ck_calendar_change_target",
        ),
        CheckConstraint(
            "operation IN ('upsert','delete','revive')", name="ck_calendar_change_operation"
        ),
        CheckConstraint("sequence >= 0", name="ck_calendar_change_sequence"),
        CheckConstraint(
            "cascade_count BETWEEN 0 AND 100 AND (cascade_count = 0 OR"
            " (entity = 'series' AND operation IN ('delete','revive')))",
            name="ck_calendar_change_cascade",
        ),
        CheckConstraint("actor_id IS NULL", name="ck_calendar_change_actor"),
        Index(
            "uq_calendar_change_applied",
            "source_id",
            "entity",
            text("COALESCE(series_id, override_id)"),
            "sequence",
            "content_hash",
            unique=True,
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    entity: Mapped[str] = mapped_column(String(16), nullable=False)
    series_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    override_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    cascade_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    sync_run_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    cursor_after: Mapped[str] = mapped_column(String(512), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CalendarSyncState(Base):
    __tablename__ = "calendar_sync_state"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "owner_id", "scope_key"],
            [
                "calendar_provider_links.source_id",
                "calendar_provider_links.owner_id",
                "calendar_provider_links.scope_key",
            ],
            name="fk_calendar_sync_link",
        ),
        CheckConstraint(f"scope_key IN ({_SCOPES})", name="ck_calendar_sync_scope"),
        CheckConstraint(
            "status IN ('never','ok','retry_wait','failed','blocked')",
            name="ck_calendar_sync_status",
        ),
        CheckConstraint("attempts BETWEEN 0 AND 5", name="ck_calendar_sync_attempts"),
        CheckConstraint("applied_seq BETWEEN 0 AND 5000", name="ck_calendar_sync_applied"),
        CheckConstraint("revision >= 1", name="ck_calendar_sync_revision"),
        CheckConstraint(
            "(claim_token IS NULL) = (claim_expires_at IS NULL)", name="ck_calendar_sync_claim"
        ),
        CheckConstraint(
            "(status = 'blocked') = (blocked_reason IS NOT NULL)", name="ck_calendar_sync_blocked"
        ),
        CheckConstraint(
            "blocked_detail IS NULL OR status = 'blocked'", name="ck_calendar_sync_detail"
        ),
    )
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    cursor: Mapped[str | None] = mapped_column(String(512), nullable=True)
    applied_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    claim_token: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    claim_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    blocked_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    blocked_detail: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Routine(Base):
    __tablename__ = "routines"
    __table_args__ = (
        CheckConstraint(
            "revision BETWEEN 1 AND 1000 AND changes BETWEEN 0 AND 102 AND position BETWEEN 0 AND 366",
            name="ck_routine_versions",
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_routine_scope",
        ),
        CheckConstraint(
            "(state='active' AND data IS NOT NULL AND next_at IS NOT NULL) OR (state IN ('paused','finished','blocked') AND data IS NOT NULL AND next_at IS NULL) OR (state='forgotten' AND data IS NULL AND next_at IS NULL)",
            name="ck_routine_content",
        ),
        CheckConstraint(
            "delegate_id IS NULL OR scope_key='household_shared'", name="ck_routine_delegate_scope"
        ),
        CheckConstraint(
            "delegate_id IS NULL OR state<>'forgotten'", name="ck_routine_delegate_state"
        ),
        Index("ix_routine_due", "state", "next_at", "id"),
        Index("ix_routine_scope_owner", "scope_key", "owner_id", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    delegate_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    changes: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RoutineRevision(Base):
    __tablename__ = "routine_revisions"
    __table_args__ = (UniqueConstraint("routine_id", "revision", name="uq_routine_revision"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    routine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("routines.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RoutineOccurrence(Base):
    __tablename__ = "routine_occurrences"
    __table_args__ = (
        UniqueConstraint("routine_id", "local_date", name="uq_routine_local_date"),
        UniqueConstraint("task_id", name="uq_routine_task"),
        CheckConstraint("routine_revision>=1", name="ck_routine_occurrence_revision"),
        CheckConstraint(
            "(outcome='created' AND task_id IS NOT NULL AND due_at IS NOT NULL) OR (outcome='missed' AND task_id IS NULL AND due_at IS NOT NULL) OR (outcome='dst_gap' AND task_id IS NULL AND due_at IS NULL) OR (outcome='holiday' AND task_id IS NULL)",
            name="ck_routine_outcome",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    routine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("routines.id"), nullable=False
    )
    routine_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    local_date: Mapped[str] = mapped_column(String(10), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("manual_tasks.id")
    )
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RoutineHoliday(Base):
    """One declared holiday date of a task scope (spec 097); at most 64 per scope."""

    __tablename__ = "routine_holidays"
    __table_args__ = (
        UniqueConstraint("scope_key", "holiday_date", name="uq_routine_holiday"),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_routine_holiday_scope",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InvoiceReview(Base):
    __tablename__ = "invoice_reviews"
    __table_args__ = (
        CheckConstraint(
            "revision BETWEEN 1 AND 101 AND source_revision>=1", name="ck_invoice_revision"
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_invoice_scope",
        ),
        CheckConstraint(
            "(state IN ('draft','reviewed') AND data IS NOT NULL) OR (state='forgotten' AND data IS NULL AND issuer_key IS NULL AND number_key IS NULL)",
            name="ck_invoice_content",
        ),
        CheckConstraint(
            "state='reviewed' OR (issuer_key IS NULL AND number_key IS NULL)",
            name="ck_invoice_keys",
        ),
        Index("ix_invoice_match", "scope_key", "issuer_key", "number_key", "document_id"),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), primary_key=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    source_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    issuer_key: Mapped[str | None] = mapped_column(String(512))
    number_key: Mapped[str | None] = mapped_column(String(288))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InvoiceRevision(Base):
    __tablename__ = "invoice_revisions"
    __table_args__ = (UniqueConstraint("document_id", "revision", name="uq_invoice_revision"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoice_reviews.document_id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmailEnvelope(Base):
    __tablename__ = "email_envelopes"
    __table_args__ = (
        UniqueConstraint("owner_id", "scope_key", "message_sha256", name="uq_email_message"),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_email_scope",
        ),
        CheckConstraint("message_size BETWEEN 1 AND 262144", name="ck_email_size"),
        CheckConstraint(
            "(state='active' AND original_message IS NOT NULL AND length(original_message)=message_size AND attachment_filename IS NOT NULL AND attachment_sha256 IS NOT NULL AND forgotten_at IS NULL) OR (state='forgotten' AND original_message IS NULL AND attachment_filename IS NULL AND attachment_sha256 IS NULL AND forgotten_at IS NOT NULL)",
            name="ck_email_content",
        ),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), primary_key=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    message_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    message_size: Mapped[int] = mapped_column(Integer, nullable=False)
    attachment_sha256: Mapped[str | None] = mapped_column(String(64))
    attachment_filename: Mapped[str | None] = mapped_column(String(120))
    original_message: Mapped[bytes | None] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    forgotten_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstallationConfig(Base):
    __tablename__ = "installation_config"
    __table_args__ = (
        CheckConstraint("id=1 AND revision BETWEEN 0 AND 100", name="ck_installation_singleton"),
        CheckConstraint(
            "(revision=0 AND installation_id IS NULL AND configuration IS NULL AND updated_by IS NULL) OR (revision>=1 AND installation_id IS NOT NULL AND configuration IS NOT NULL AND updated_by IS NOT NULL)",
            name="ck_installation_state",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    installation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), unique=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration: Mapped[dict | None] = mapped_column(MEMORY_JSON)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InstallationRevision(Base):
    __tablename__ = "installation_revisions"
    __table_args__ = (
        CheckConstraint("revision BETWEEN 1 AND 100", name="ck_installation_history_revision"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    singleton_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("installation_config.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    snapshot: Mapped[dict] = mapped_column(MEMORY_JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FinancialRecord(Base):
    __tablename__ = "financial_records"
    __table_args__ = (
        CheckConstraint("revision BETWEEN 1 AND 101", name="ck_financial_revision"),
        CheckConstraint("scope_key='finance_private'", name="ck_financial_scope"),
        CheckConstraint("kind IN ('goal','assumption','plan','source')", name="ck_financial_kind"),
        CheckConstraint(
            "(state='active' AND revision<=100 AND payload IS NOT NULL) OR (state='forgotten' AND payload IS NULL AND accepted_by IS NULL AND accepted_at IS NULL)",
            name="ck_financial_state",
        ),
        CheckConstraint(
            "(accepted_by IS NULL AND accepted_at IS NULL) OR (kind='plan' AND accepted_by=owner_id AND accepted_at IS NOT NULL)",
            name="ck_financial_acceptance",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict | None] = mapped_column(MEMORY_JSON)
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FinancialRevision(Base):
    __tablename__ = "financial_revisions"
    __table_args__ = (UniqueConstraint("record_id", "revision", name="uq_financial_revision"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    snapshot: Mapped[dict | None] = mapped_column(MEMORY_JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RecoveryObservation(Base):
    """Spec 084: recorded backup/restore events. Read-only to the application."""

    __tablename__ = "recovery_observations"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('backup_recorded','restore_recorded')", name="ck_recovery_observation_kind"
        ),
        CheckConstraint(
            "outcome IN ('succeeded','failed','quarantined')",
            name="ck_recovery_observation_outcome",
        ),
        UniqueConstraint("kind", "recorded_at", name="uq_recovery_observation_kind_time"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WorkerHeartbeat(Base):
    """Spec 095: latest heartbeat per resident worker; one row per catalogue name."""

    __tablename__ = "worker_heartbeats"
    __table_args__ = (
        CheckConstraint(
            "worker IN ('routine_worker','reminder_worker','notification_worker',"
            "'filing_worker','calendar_worker')",
            name="ck_worker_heartbeat_worker",
        ),
    )

    worker: Mapped[str] = mapped_column(Text, primary_key=True)
    last_heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CapacityObservation(Base):
    """Spec 096: latest capacity sample; one row per catalogue category."""

    __tablename__ = "capacity_observations"
    __table_args__ = (
        CheckConstraint(
            "category IN ('database_storage','disk_headroom')",
            name="ck_capacity_observation_category",
        ),
        CheckConstraint(
            "value_bytes BETWEEN 0 AND 9007199254740991", name="ck_capacity_observation_value"
        ),
    )

    category: Mapped[str] = mapped_column(Text, primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    value_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)


class CertificateObservation(Base):
    """Spec 109: latest stated certificate expiry; one row per catalogue key."""

    __tablename__ = "certificate_observations"
    __table_args__ = (
        CheckConstraint(
            "certificate IN ('local_https','remote_access')",
            name="ck_certificate_observation_key",
        ),
        CheckConstraint(
            "expires_at BETWEEN '2000-01-01T00:00:00Z' AND '2100-01-01T00:00:00Z'",
            name="ck_certificate_observation_expiry",
        ),
    )

    certificate: Mapped[str] = mapped_column(Text, primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelAvailabilityObservation(Base):
    """Spec 109: latest stated model availability; one row per catalogue key."""

    __tablename__ = "model_availability_observations"
    __table_args__ = (
        CheckConstraint(
            "model IN ('local_answer_model','embedding_model')",
            name="ck_model_observation_key",
        ),
        CheckConstraint(
            "availability IN ('available','unavailable')",
            name="ck_model_observation_availability",
        ),
    )

    model: Mapped[str] = mapped_column(Text, primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    availability: Mapped[str] = mapped_column(Text, nullable=False)


ASSET_KEYS_SQL = (
    "('application_backend','application_frontend','database_engine','local_answer_model')"
)


class AssetVersionTarget(Base):
    """Spec 110: owner-approved target version per asset. Read-only to the runtime role."""

    __tablename__ = "asset_version_targets"
    __table_args__ = (
        CheckConstraint(f"asset IN {ASSET_KEYS_SQL}", name="ck_asset_version_target_key"),
        # PostgreSQL also enforces the character set (migration 0051); SQLite has no regex.
        CheckConstraint(
            "length(target_version) BETWEEN 1 AND 32", name="ck_asset_version_target_version"
        ),
    )

    asset: Mapped[str] = mapped_column(Text, primary_key=True)
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    target_version: Mapped[str] = mapped_column(Text, nullable=False)


class AssetVersionObservation(Base):
    """Spec 110: latest stated version per asset; one row per catalogue key."""

    __tablename__ = "asset_version_observations"
    __table_args__ = (
        CheckConstraint(f"asset IN {ASSET_KEYS_SQL}", name="ck_asset_version_observation_key"),
        CheckConstraint(
            "status IN ('reported','absent','unreadable')",
            name="ck_asset_version_observation_status",
        ),
        CheckConstraint(
            "observed_version IS NULL OR length(observed_version) BETWEEN 1 AND 32",
            name="ck_asset_version_observation_version",
        ),
        CheckConstraint(
            "(status = 'reported' AND observed_version IS NOT NULL) "
            "OR (status IN ('absent','unreadable') AND observed_version IS NULL)",
            name="ck_asset_version_observation_shape",
        ),
    )

    asset: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "asset_version_targets.asset",
            name="fk_asset_version_observation_target",
            onupdate="RESTRICT",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    observed_version: Mapped[str | None] = mapped_column(Text, nullable=True)


class NeedsCandidateState(Base):
    """One viewer's confirm, dismiss or snooze choice for one needs candidate (spec 099)."""

    __tablename__ = "needs_candidate_states"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "scope_key",
            "rule",
            "source_type",
            "source_id",
            name="uq_needs_candidate_state",
        ),
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_needs_candidate_scope",
        ),
        CheckConstraint(
            "(rule IN ('task_due','task_overdue') AND source_type='manual_task') "
            "OR (rule='routine_window_ending' AND source_type='routine') "
            "OR (rule='document_review' AND source_type='document') "
            "OR (rule='filing_failed' AND source_type='filing_execution') "
            "OR (rule='notification_failed' AND source_type='notification_delivery') "
            "OR (rule='approval_pending' AND source_type='approval') "
            "OR (rule='calendar_overload_day' AND source_type='calendar_source')",
            name="ck_needs_candidate_rule",
        ),
        CheckConstraint(
            "(state IS NOT NULL AND state IN ('confirmed','dismissed') AND snoozed_until IS NULL) "
            "OR (state IS NULL AND snoozed_until IS NOT NULL) "
            "OR (state IS NULL AND snoozed_until IS NULL)",
            name="ck_needs_candidate_choice",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    rule: Mapped[str] = mapped_column(String(32), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    state: Mapped[str | None] = mapped_column(String(16))
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConnectorPolicy(Base):
    """One person's permission for one connector and action class (spec 102). Absent means deny."""

    __tablename__ = "connector_policies"
    __table_args__ = (
        UniqueConstraint("person_id", "connector", "action_class", name="uq_connector_policy"),
        CheckConstraint(
            "action_class IN ('read','propose','write','external_send')",
            name="ck_connector_policy_class",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    person_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    connector: Mapped[str] = mapped_column(String(64), nullable=False)
    action_class: Mapped[str] = mapped_column(String(16), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Spec 121: parent-only childcare journal (migration 0057) ---------------------
# The model carries the portable shape. Trigger functions (timezone validity, sequential revisions,
# pointer equals the greatest revision at commit, receipt entry ids belong to the journal) exist only
# in the migration, as for the calendar provider links.
CARE_ENTRY_TYPES = (
    "feeding",
    "diaper",
    "sleep",
    "hygiene",
    "medicine",
    "observation",
    "temperature",
    "symptom",
    "mood",
    "growth",
    "milestone",
    "vaccine",
    "appointment",
)
_CARE_TYPES_SQL = ",".join(f"'{name}'" for name in CARE_ENTRY_TYPES)
_CARE_OCCURRENCE = (
    "(occurrence_precision='exact' AND occurred_at IS NOT NULL AND occurred_on IS NULL) "
    "OR (occurrence_precision='date_only' AND occurred_at IS NULL AND occurred_on IS NOT NULL) "
    "OR (occurrence_precision='unknown' AND occurred_at IS NULL AND occurred_on IS NULL)"
)


class CareJournal(Base):
    """Operator-managed journal. The runtime role may only read it."""

    __tablename__ = "care_journals"
    __table_args__ = (
        CheckConstraint("length(timezone) BETWEEN 1 AND 64", name="ck_care_journal_timezone"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CareJournalMember(Base):
    __tablename__ = "care_journal_members"
    __table_args__ = (
        CheckConstraint(
            "(active AND ended_at IS NULL) OR (NOT active AND ended_at IS NOT NULL)",
            name="ck_care_member_state",
        ),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("care_journals.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), primary_key=True
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CareEntry(Base):
    """Stable event identity. Only ``current_revision`` is updatable by the runtime role."""

    __tablename__ = "care_entries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "entry_id", "current_revision"],
            [
                "care_entry_revisions.journal_id",
                "care_entry_revisions.entry_id",
                "care_entry_revisions.revision",
            ],
            name="fk_care_entry_current_revision",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        CheckConstraint(f"entry_type IN ({_CARE_TYPES_SQL})", name="ck_care_entry_type"),
        CheckConstraint(_CARE_OCCURRENCE, name="ck_care_entry_occurrence"),
        CheckConstraint("current_revision >= 1", name="ck_care_entry_revision"),
        Index("ix_care_entry_confirmed", "journal_id", "confirmed_at"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("care_journals.id"), primary_key=True
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    entry_type: Mapped[str] = mapped_column(String(16), nullable=False)
    occurrence_precision: Mapped[str] = mapped_column(String(12), nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    occurred_on: Mapped[date | None] = mapped_column(Date)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_revision: Mapped[int] = mapped_column(Integer, nullable=False)


class CareEntryRevision(Base):
    __tablename__ = "care_entry_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "entry_id"],
            ["care_entries.journal_id", "care_entries.entry_id"],
            name="fk_care_revision_entry",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("revision >= 1", name="ck_care_revision_positive"),
        CheckConstraint(
            "source IN ('typed_entry','typed_merge','typed_correction','typed_void')",
            name="ck_care_revision_source",
        ),
        CheckConstraint(
            "occurrence_source IN ('entry_time','explicit','correction')",
            name="ck_care_revision_occurrence_source",
        ),
        CheckConstraint(_CARE_OCCURRENCE, name="ck_care_revision_occurrence"),
        Index("ix_care_revision_occurred_at", "journal_id", "occurred_at"),
        Index("ix_care_revision_occurred_on", "journal_id", "occurred_on"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    entry_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    revised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    occurrence_precision: Mapped[str] = mapped_column(String(12), nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    occurred_on: Mapped[date | None] = mapped_column(Date)
    occurrence_source: Mapped[str] = mapped_column(String(12), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)


class CareConfirmationReceipt(Base):
    __tablename__ = "care_confirmation_receipts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_receipt_member",
        ),
        CheckConstraint("length(submission_key) BETWEEN 8 AND 64", name="ck_care_receipt_key"),
        CheckConstraint("length(payload_digest)=64", name="ck_care_receipt_digest"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    submission_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload_digest: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    entry_ids: Mapped[list] = mapped_column(JSON_TYPE, nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CareFoodDecision(Base):
    """Spec 134 slice B: what a parent decided about one food. Append-only; a food's state is its latest decision."""

    __tablename__ = "care_food_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_food_member",
        ),
        ForeignKeyConstraint(
            ["journal_id", "symptom_entry_id"],
            ["care_entries.journal_id", "care_entries.entry_id"],
            name="fk_care_food_symptom",
        ),
        CheckConstraint("number >= 1", name="ck_care_food_number"),
        CheckConstraint("length(food_name) BETWEEN 1 AND 64", name="ck_care_food_name"),
        CheckConstraint(
            "action IN ('paused','resumed','excluded','brought_back')", name="ck_care_food_action"
        ),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    food_name: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    symptom_entry_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))


class CareMedicinePlan(Base):
    """Spec 140: one version of a medicine or vitamin plan. Append-only; the newest version counts."""

    __tablename__ = "care_medicine_plans"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_plan_member",
        ),
        CheckConstraint("revision >= 1", name="ck_care_plan_revision"),
        CheckConstraint("state IN ('active','stopped')", name="ck_care_plan_state"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    state: Mapped[str] = mapped_column(String(8), nullable=False)
    content: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CareReminderMark(Base):
    """Spec 140: a reminder hidden for both parents, or shown again. Never a dose."""

    __tablename__ = "care_reminder_marks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_mark_member",
        ),
        CheckConstraint("number >= 1", name="ck_care_mark_number"),
        CheckConstraint("subject IN ('plan','vaccine')", name="ck_care_mark_subject"),
        CheckConstraint("action IN ('cleared','restored')", name="ck_care_mark_action"),
        CheckConstraint("length(slot) IN (3,5)", name="ck_care_mark_slot"),
        Index("ix_care_mark_day", "journal_id", "day"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    subject: Mapped[str] = mapped_column(String(8), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    slot: Mapped[str] = mapped_column(String(5), nullable=False)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CareCaptureKey(Base):
    """Spec 148 step B: the key of one phone, as a hash. It can add a text to the list and nothing else."""

    __tablename__ = "care_capture_keys"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_capture_key_member",
        ),
        UniqueConstraint("secret_sha256", name="uq_care_capture_key_secret"),
        CheckConstraint("length(secret_sha256)=64", name="ck_care_capture_key_secret"),
        CheckConstraint("length(stamp)=64", name="ck_care_capture_key_stamp"),
        CheckConstraint("length(label) BETWEEN 1 AND 40", name="ck_care_capture_key_label"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    key_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    parent_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    label: Mapped[str] = mapped_column(String(40), nullable=False)
    secret_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    stamp: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CareCapture(Base):
    """Spec 148 step B: a text that waits to be checked. Closing it takes the words away."""

    __tablename__ = "care_captures"
    __table_args__ = (
        ForeignKeyConstraint(
            ["journal_id", "key_id"],
            ["care_capture_keys.journal_id", "care_capture_keys.key_id"],
            name="fk_care_capture_key",
        ),
        ForeignKeyConstraint(
            ["journal_id", "closed_by"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_capture_closer",
        ),
        CheckConstraint(
            "state IN ('open','saved','discarded','expired')", name="ck_care_capture_state"
        ),
        CheckConstraint(
            "(state='open' AND text IS NOT NULL AND closed_at IS NULL AND closed_by IS NULL) "
            "OR (state<>'open' AND text IS NULL AND closed_at IS NOT NULL)",
            name="ck_care_capture_closed",
        ),
        Index("ix_care_capture_said", "journal_id", "said_at"),
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    capture_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    key_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    said_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    text: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    state: Mapped[str] = mapped_column(String(9), nullable=False)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OcrJob(Base):
    """One background OCR of one exact document revision (spec 120, provisional number).

    Identifiers, counters and fixed codes only: no text, hash, path or file name. ``revision`` is the fence:
    every change adds one, and a worker applies its result only to the revision its own claim produced.
    """

    __tablename__ = "ocr_jobs"
    __table_args__ = (
        CheckConstraint(
            "scope_key IN ('household_shared','member_a_private','member_b_private')",
            name="ck_ocr_job_scope",
        ),
        CheckConstraint(
            "state IN ('queued','running','succeeded','failed','cancelled')",
            name="ck_ocr_job_state",
        ),
        CheckConstraint(
            "source_revision >= 1 AND revision >= 1 AND attempts BETWEEN 0 AND 3 AND retries BETWEEN 0 AND 3 AND (pages IS NULL OR pages BETWEEN 0 AND 12) AND (result_revision IS NULL OR result_revision > source_revision)",
            name="ck_ocr_job_counters",
        ),
        CheckConstraint(
            "reason IS NULL OR reason IN ('worker_unavailable','lease_expired','owner_unavailable','scope_unavailable','source_changed','quota','version_limit')",
            name="ck_ocr_job_reason",
        ),
        CheckConstraint(
            "outcome IS NULL OR outcome IN ('ready','no_text','encrypted','invalid','resource_limit')",
            name="ck_ocr_job_outcome",
        ),
        CheckConstraint(
            "(state = 'queued' AND next_attempt_at IS NOT NULL AND lease_expires_at IS NULL AND finished_at IS NULL AND outcome IS NULL AND result_revision IS NULL AND pages IS NULL AND reason IS NULL) OR (state = 'running' AND next_attempt_at IS NULL AND lease_expires_at IS NOT NULL AND started_at IS NOT NULL AND finished_at IS NULL AND attempts >= 1 AND outcome IS NULL AND result_revision IS NULL AND pages IS NULL AND reason IS NULL) OR (state = 'succeeded' AND next_attempt_at IS NULL AND lease_expires_at IS NULL AND finished_at IS NOT NULL AND outcome IS NOT NULL AND result_revision IS NOT NULL AND pages IS NOT NULL AND reason IS NULL) OR (state IN ('failed','cancelled') AND next_attempt_at IS NULL AND lease_expires_at IS NULL AND finished_at IS NOT NULL AND outcome IS NULL AND result_revision IS NULL AND pages IS NULL AND reason IS NOT NULL)",
            name="ck_ocr_job_timing",
        ),
        CheckConstraint(
            "state <> 'failed' OR reason IN ('worker_unavailable','lease_expired')",
            name="ck_ocr_job_reason_state",
        ),
        Index(
            "uq_ocr_job_active",
            "document_id",
            unique=True,
            postgresql_where=text("state IN ('queued','running')"),
            sqlite_where=text("state IN ('queued','running')"),
        ),
        Index("ix_ocr_jobs_due", "state", "next_attempt_at", "id"),
        Index("ix_ocr_jobs_document", "document_id", "created_at", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_records.id"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(96), nullable=False)
    source_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(10), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    retries: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(20))
    outcome: Mapped[str | None] = mapped_column(String(14))
    result_revision: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OidcLink(Base):
    """An issuer and subject explicitly linked to one existing account by the local operator (spec 122)."""

    __tablename__ = "oidc_links"
    __table_args__ = (
        Index(
            "uq_oidc_link_subject",
            "issuer",
            "subject",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
        Index(
            "uq_oidc_link_user",
            "user_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    issuer: Mapped[str] = mapped_column(String(512), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcEnrollment(Base):
    """A single-use, short-lived request to link one account; it can only become a pending pairing (spec 122)."""

    __tablename__ = "oidc_enrollments"
    __table_args__ = (
        CheckConstraint(
            "state IN ('open','started','pending','confirmed','cancelled')",
            name="ck_oidc_enrollment_state",
        ),
        CheckConstraint(
            "(state IN ('pending','confirmed') AND pending_issuer IS NOT NULL AND pending_subject IS NOT NULL AND recorded_at IS NOT NULL) OR (state NOT IN ('pending','confirmed') AND pending_issuer IS NULL AND pending_subject IS NULL AND pending_hint IS NULL AND recorded_at IS NULL) OR state = 'cancelled'",
            name="ck_oidc_enrollment_pending",
        ),
        CheckConstraint("length(code_hash) = 64", name="ck_oidc_enrollment_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    environment: Mapped[str] = mapped_column(String(32), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    pending_issuer: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pending_subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pending_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcBrowser(Base):
    """A browser device cookie, pending until the local operator approves it for one account (spec 122)."""

    __tablename__ = "oidc_browsers"
    __table_args__ = (
        CheckConstraint("state IN ('pending','approved','revoked')", name="ck_oidc_browser_state"),
        CheckConstraint(
            "(state = 'pending' AND user_id IS NULL AND approved_at IS NULL AND revoked_at IS NULL AND label IS NULL AND last_signin_at IS NULL) OR (state = 'approved' AND user_id IS NOT NULL AND approved_at IS NOT NULL AND revoked_at IS NULL AND label IS NOT NULL AND last_signin_at IS NOT NULL AND last_signin_at >= approved_at) OR (state = 'revoked' AND revoked_at IS NOT NULL)",
            name="ck_oidc_browser_shape",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cookie_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    pairing_code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The approval time, then the time of each successful sign-in. The browser is valid for 180 days after it.
    last_signin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcTransaction(Base):
    """One authorization request. Consumed exactly once; the PKCE verifier is cleared on use (spec 122)."""

    __tablename__ = "oidc_transactions"
    __table_args__ = (
        CheckConstraint("purpose IN ('login','enroll')", name="ck_oidc_transaction_purpose"),
        CheckConstraint(
            "(purpose = 'login' AND browser_id IS NOT NULL AND enrollment_id IS NULL) OR (purpose = 'enroll' AND enrollment_id IS NOT NULL AND browser_id IS NULL)",
            name="ck_oidc_transaction_shape",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    state_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    nonce_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    binding_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    code_verifier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    purpose: Mapped[str] = mapped_column(String(8), nullable=False)
    environment: Mapped[str] = mapped_column(String(32), nullable=False)
    enrollment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("oidc_enrollments.id"), nullable=True
    )
    browser_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("oidc_browsers.id"), nullable=True
    )
    # Hash of the session cookie the browser held when it started the sign-in (the Strict cookie is not sent on the
    # provider's cross-site redirect, so the start is the only moment it can be seen). Revoked on success only.
    prior_session_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcSession(Base):
    """Labels an ordinary session with the link and browser it came from, so revoking either revokes it."""

    __tablename__ = "oidc_sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    link_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("oidc_links.id"), nullable=False, index=True
    )
    browser_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("oidc_browsers.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
