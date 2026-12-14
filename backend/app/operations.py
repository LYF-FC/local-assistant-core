"""Bounded, metadata-only observations; never a monitoring or activation authority."""

import re
from collections import Counter
from datetime import timedelta
from importlib.metadata import PackageNotFoundError, version
from platform import python_version
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select, text

from app import (
    asset_version_observations,
    capacity_observations,
    certificate_observations,
    identity,
    model_observations,
    worker_heartbeats,
)
from app import queue_eligibility as eligible
from app.config import settings
from app.manual_tasks import authority, stamp
from app.models import (
    AssetVersionObservation,
    AssetVersionTarget,
    CapacityObservation,
    CertificateObservation,
    DurableJob,
    FilingExecution,
    JobOutbox,
    ModelAvailabilityObservation,
    NotificationDelivery,
    RecoveryObservation,
    ReminderPreferences,
    TaskReminder,
    WorkerHeartbeat,
)

COMPONENTS = (
    "api",
    "database",
    "archive",
    "pdf_parser",
    "local_answers",
    "workers",
    "storage_capacity",
    "backup_restore",
    "certificates",
    "independent_observer",
    "remote_hardware",
)
PACKAGES = ("fastapi", "sqlalchemy", "psycopg", "pydantic")
JOB_STATES = ("queued", "running", "succeeded", "dead_letter")


class Read(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


AUDIT_CATEGORIES = (
    "sign_in",
    "denied_access",
    "access_change",
    "recovery_admin",
    "other_admin",
    "operations_read",
    "other_security",
)
AUDIT_OUTCOMES = ("success", "denied", "other")
AUDIT_WINDOWS = {"24h": 24, "7d": 168}
AUDIT_EXCLUDES = ("content_domain_events", "overdue_jobs", "capacity", "per_event_detail")


class AuditSummaryRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]
    window: Literal["24h", "7d"]


# Spec 073: queue-level overdue/stalled observation. States only; never counts, ages, owners,
# scopes, ids, payloads, recipients, destinations, reasons or attempts.
WORK_GRACE = timedelta(seconds=120)
WORK_LOCK_TIMEOUT = "2s"
WORK_STATEMENT_TIMEOUT = "5s"
WORK_QUEUES = ("approved_jobs", "reminders", "notifications", "filing")
WORK_STATES = ("none_observed", "overdue", "stalled")
WORK_NOT_OBSERVED = ("calendar_sync", "routines", "work")
WORK_EXCLUDES = (
    "counts",
    "ages",
    "owners_and_scopes",
    "items",
    "worker_liveness",
    "capacity",
    "backups",
    "restore",
)


class WorkStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


# Spec 084: recorded backup/restore observations. Closed categories only. The age bounds are fixed
# engineering bounds for this view, not a backup freshness, retention or recovery policy.
RECOVERY_FRESH = timedelta(hours=48)
RECOVERY_RECENT = timedelta(days=30)
RECOVERY_CLOCK_SKEW = timedelta(seconds=5)
RECOVERY_NOT_OBSERVED = (
    "nas_headroom",
    "certificate_validity",
    "remote_hardware",
    "independent_alerting",
)


class RecoveryStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


# Spec 095: recorded worker heartbeats. The bounds are fixed engineering bounds for this view, not an
# SLA or alerting policy. 360 s covers the filing worker's largest configurable pause (300 s).
WORKER_ALIVE_WITHIN = timedelta(seconds=360)
WORKER_CLOCK_SKEW = timedelta(seconds=5)


class WorkerStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


# Spec 096: recorded capacity samples. Fixed engineering bounds for this view, not a threshold,
# sampling or capacity policy.
CAPACITY_FRESH = timedelta(hours=24)
CAPACITY_CLOCK_SKEW = timedelta(seconds=5)


class CapacityStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


# Spec 109: recorded certificate and model statements. Fixed engineering bounds for these views, not
# a renewal, availability or alerting policy.
OBSERVATION_FRESH = timedelta(hours=24)
OBSERVATION_CLOCK_SKEW = timedelta(seconds=5)
CERTIFICATE_EXPIRING = timedelta(days=30)


class CertificateStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


class ModelStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


class AssetVersionStatusRead(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    scope: Literal["technical_admin"]


def safe_version(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}", value)
        else None
    )


def installed_version(package):
    try:
        return safe_version(version(package))
    except PackageNotFoundError:
        return None


def inventory():
    return [
        {"key": key, "version": value, "source": source, "assessment": "not_assessed"}
        for key, value, source in (
            ("api_build", safe_version(settings.app_version), "declared_build"),
            ("python", safe_version(python_version()), "runtime_metadata"),
            *((name, installed_version(name), "runtime_metadata") for name in PACKAGES),
        )
    ]


def components():
    configured = {
        "archive": settings.document_archive_directory is not None,
        "pdf_parser": settings.pdf_socket_directory is not None,
        "local_answers": settings.document_answers_enabled,
    }
    return [
        {
            "key": key,
            "state": "observed"
            if key in {"api", "database"}
            else "configured_unverified"
            if configured.get(key)
            else "disabled"
            if key == "local_answers"
            else "unknown",
        }
        for key in COMPONENTS
    ]


def read(db, token, csrf, body):
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    checked = identity.now_utc()
    start = checked - timedelta(hours=24)
    # An authenticated transaction query is the only database reachability probe.
    db.execute(text("SELECT 1"))
    statuses = list(
        db.scalars(
            select(DurableJob.status)
            .where(
                DurableJob.scope_key == "technical_admin",
                DurableJob.requested_by == user.id,
                DurableJob.created_at >= start,
                DurableJob.created_at <= checked,
            )
            .order_by(DurableJob.created_at.desc(), DurableJob.id.desc())
            .limit(26)
        )
    )
    # A long query/lock wait must not revive an expired session or stale receipt.
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    counts = Counter(s if s in JOB_STATES else "other" for s in statuses[:25])
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "window_start": stamp(start),
        "window_end": stamp(checked),
        "components": components(),
        "software": inventory(),
        "activity": {"state": "not_available"},
        "jobs": {
            "sampled": min(len(statuses), 25),
            "has_more": len(statuses) > 25,
            "counts": {key: counts[key] for key in (*JOB_STATES, "other")},
        },
    }
    identity.audit(
        db,
        "operations.read",
        "success",
        user=user,
        scope="technical_admin",
        metadata={"jobs_sampled": min(len(statuses), 25)},
    )
    return identity.Result(200, payload)


def audit_summary(db, token, csrf, body):
    """Count-only security/administrative audit summary through the reviewed projection.

    The runtime role has no audit SELECT; the only read path is the SECURITY DEFINER function
    from migration 0037, which returns aggregates for a closed catalogue and nothing else.
    """
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name != "postgresql":
        # The projection exists only in PostgreSQL; never fabricate counts elsewhere.
        return identity.Result(503, {"detail": "Audit summary is unavailable"})
    db.execute(text("SET LOCAL lock_timeout='2s'"))
    db.execute(text("SET LOCAL statement_timeout='5s'"))
    checked = identity.now_utc()
    hours = AUDIT_WINDOWS[body.window]
    rows = db.execute(
        text(
            "SELECT category_key, outcome_key, event_count FROM public.butler_audit_summary(:a,:e,:h)"
        ),
        {"a": token, "e": checked, "h": hours},
    ).all()
    counts = {(category, outcome): 0 for category in AUDIT_CATEGORIES for outcome in AUDIT_OUTCOMES}
    for category, outcome, number in rows:
        if (category, outcome) not in counts or not isinstance(number, int) or number < 0:
            raise RuntimeError("Unexpected audit summary row")
        counts[(category, outcome)] = number
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "window": body.window,
        "window_start": stamp(checked - timedelta(hours=hours)),
        "window_end": stamp(checked),
        "categories": [
            {
                "key": category,
                **{outcome: counts[(category, outcome)] for outcome in AUDIT_OUTCOMES},
            }
            for category in AUDIT_CATEGORIES
        ],
        "totals": {
            outcome: sum(counts[(category, outcome)] for category in AUDIT_CATEGORIES)
            for outcome in AUDIT_OUTCOMES
        },
        "excludes": list(AUDIT_EXCLUDES),
    }
    identity.audit(
        db,
        "operations.audit_summary",
        "success",
        user=user,
        scope="technical_admin",
        metadata={"window": body.window},
    )
    return identity.Result(200, payload)


def work_queries(c):
    """Observer rules at cutoff ``c = now - WORK_GRACE`` (spec 073 §1.4).

    Each queue maps to its stalled and overdue existence queries. They reuse the workers' own
    eligibility rules E1–E8 and add observer-only eligible-since guards: the row's eligibility
    inputs (and, where preferences decide eligibility, the owner's preferences) must not have
    changed since ``c``. These guards exist only here; workers never use them, so the grace
    period cannot delay or reorder worker selection. The inference assumes a non-decreasing
    application clock (spec 073 §1.4.1).
    """
    unchanged_preferences = or_(
        ReminderPreferences.owner_id.is_(None), ReminderPreferences.updated_at <= c
    )
    return {
        "approved_jobs": {
            "stalled": [select(JobOutbox.id).where(eligible.job_lease_expired(c))],
            "overdue": [select(JobOutbox.id).where(eligible.job_pending(c))],
        },
        "reminders": {
            # Reminder processing has no lease or in-flight marker: never stalled.
            "stalled": [],
            "overdue": [
                select(TaskReminder.id)
                .outerjoin(ReminderPreferences, eligible.preferences_on_reminder())
                .where(
                    eligible.reminder_due(c),
                    TaskReminder.updated_at <= c,
                    unchanged_preferences,
                )
            ],
        },
        "notifications": {
            "stalled": [
                select(NotificationDelivery.id)
                .outerjoin(ReminderPreferences, eligible.preferences_on_delivery())
                .where(eligible.notification_in_flight_expired(c))
            ],
            "overdue": [
                # Stage 1 (enqueue) only: eligibility to enqueue is not permission to send.
                select(TaskReminder.id)
                .outerjoin(NotificationDelivery, eligible.enqueue_on())
                .where(eligible.notification_enqueue_eligible(), TaskReminder.delivered_at <= c),
                select(NotificationDelivery.id)
                .outerjoin(ReminderPreferences, eligible.preferences_on_delivery())
                .where(
                    eligible.notification_due(c),
                    NotificationDelivery.updated_at <= c,
                    # A resumed paused delivery became eligible when preferences changed.
                    or_(
                        NotificationDelivery.reason.is_distinct_from("paused"),
                        ReminderPreferences.updated_at <= c,
                    ),
                ),
            ],
        },
        "filing": {
            "stalled": [select(FilingExecution.id).where(eligible.filing_in_flight_expired(c))],
            "overdue": [
                select(FilingExecution.id).where(
                    eligible.filing_due(c), FilingExecution.updated_at <= c
                )
            ],
        },
    }


def observe_work(db, c):
    """Return one state per queue in WORK_QUEUES order: stalled, else overdue, else none."""
    rules = work_queries(c)
    states = []
    for key in WORK_QUEUES:
        if any(db.scalar(select(query.exists())) for query in rules[key]["stalled"]):
            state = "stalled"
        elif any(db.scalar(select(query.exists())) for query in rules[key]["overdue"]):
            state = "overdue"
        else:
            state = "none_observed"
        states.append({"key": key, "state": state})
    return states


def work_status(db, token, csrf, body):
    """Queue-level overdue/stalled work observation for a technical administrator (spec 073).

    Household-wide and derived from members' private records, so it returns one state per
    queue and nothing else (owner decision D1). It is not a worker-health check.
    """
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name == "postgresql":
        # Transaction-local, bound values (equivalent to SET LOCAL).
        db.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": WORK_LOCK_TIMEOUT})
        db.execute(
            text("SELECT set_config('statement_timeout', :v, true)"),
            {"v": WORK_STATEMENT_TIMEOUT},
        )
    checked = identity.now_utc()
    queues = observe_work(db, checked - WORK_GRACE)
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "queues": queues,
        "not_observed": list(WORK_NOT_OBSERVED),
        "excludes": list(WORK_EXCLUDES),
    }
    # Metadata stays empty: no queue state is persisted, so no cross-member signal is kept.
    identity.audit(db, "operations.work_status", "success", user=user, scope="technical_admin")
    return identity.Result(200, payload)


def observe_recovery(db, checked):
    """Bounded categories from recorded observations as of ``checked``.

    Only a backup recorded with outcome ``succeeded`` counts towards backup age; a failed or
    quarantined one never makes it fresh. The latest restore is reported whatever its outcome.
    Rows dated beyond the clock-skew tolerance after ``checked`` are ignored.
    """
    table = RecoveryObservation
    not_future = table.recorded_at <= checked + RECOVERY_CLOCK_SKEW
    backup = (not_future, table.kind == "backup_recorded", table.outcome == "succeeded")

    def any_row(*where):
        return db.scalar(select(select(table.id).where(*where).exists()))

    if any_row(*backup, table.recorded_at >= checked - RECOVERY_FRESH):
        backup_age = "fresh"
    else:
        backup_age = "stale" if any_row(*backup) else "none_observed"
    latest = db.execute(
        select(
            table.outcome,
            (table.recorded_at >= checked - RECOVERY_FRESH).label("within_48h"),
            (table.recorded_at >= checked - RECOVERY_RECENT).label("within_30d"),
        )
        .where(not_future, table.kind == "restore_recorded")
        .order_by(table.recorded_at.desc())  # unique per kind
        .limit(1)
    ).first()
    if latest is None:
        return backup_age, {"state": "none_observed", "outcome": None, "age": None}
    age = "within_48h" if latest.within_48h else "within_30d" if latest.within_30d else "older"
    return backup_age, {"state": "recorded", "outcome": latest.outcome, "age": age}


def recovery_status(db, token, csrf, body):
    """Recorded backup-age and last-restore categories for a technical administrator (spec 084).

    It reports what was recorded, never that a backup exists, is intact or can be restored.
    """
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": WORK_LOCK_TIMEOUT})
        db.execute(
            text("SELECT set_config('statement_timeout', :v, true)"),
            {"v": WORK_STATEMENT_TIMEOUT},
        )
    checked = identity.now_utc()
    backup_age, last_restore = observe_recovery(db, checked)
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "backup_age": backup_age,
        "last_restore": last_restore,
        "not_observed": list(RECOVERY_NOT_OBSERVED),
    }
    identity.audit(db, "operations.recovery_status", "success", user=user, scope="technical_admin")
    return identity.Result(200, payload)


def observe_workers(db, checked):
    """One entry per registered worker, from its latest recorded heartbeat as of ``checked``.

    A time further ahead of ``checked`` than the skew tolerance cannot be aged: it is ``stale``
    with no age, never ``alive``.
    """
    latest = dict(
        db.execute(select(WorkerHeartbeat.worker, WorkerHeartbeat.last_heartbeat_at)).all()
    )
    rows = []
    for key in worker_heartbeats.OBSERVED:
        at = latest.get(key)
        state, age = "never_observed", None
        if at is not None:
            at = identity.aware(at)
            elapsed = checked - at
            if elapsed < -WORKER_CLOCK_SKEW:
                state = "stale"
            else:
                elapsed = max(elapsed, timedelta())
                state = "alive" if elapsed <= WORKER_ALIVE_WITHIN else "stale"
                age = int(elapsed.total_seconds())
        rows.append(
            {
                "key": key,
                "state": state,
                "last_heartbeat_at": None if at is None else stamp(at),
                "age_seconds": age,
            }
        )
    return rows


def worker_status(db, token, csrf, body):
    """Recorded worker heartbeats for a technical administrator (spec 095).

    It reports that a worker loop was recorded recently, never that its work succeeds.
    """
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": WORK_LOCK_TIMEOUT})
        db.execute(
            text("SELECT set_config('statement_timeout', :v, true)"),
            {"v": WORK_STATEMENT_TIMEOUT},
        )
    checked = identity.now_utc()
    workers = observe_workers(db, checked)
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "alive_within_seconds": int(WORKER_ALIVE_WITHIN.total_seconds()),
        "clock_skew_seconds": int(WORKER_CLOCK_SKEW.total_seconds()),
        "workers": workers,
        "not_observed": list(worker_heartbeats.NOT_OBSERVED),
    }
    identity.audit(db, "operations.worker_status", "success", user=user, scope="technical_admin")
    return identity.Result(200, payload)


def observe_capacity(db, checked):
    """One entry per catalogue category, from its latest recorded sample as of ``checked``.

    A time further ahead of ``checked`` than the skew tolerance cannot be aged: it is ``stale``
    with no age, never ``observed``.
    """
    table = CapacityObservation
    latest = {
        row.category: row
        for row in db.execute(select(table.category, table.recorded_at, table.value_bytes))
    }
    rows = []
    for key in capacity_observations.CATEGORIES:
        row = latest.get(key)
        state, at, value, age = "not_observed", None, None, None
        if row is not None:
            at, value = identity.aware(row.recorded_at), row.value_bytes
            elapsed = checked - at
            state = "stale"
            if elapsed >= -CAPACITY_CLOCK_SKEW:
                elapsed = max(elapsed, timedelta())
                if elapsed <= CAPACITY_FRESH:
                    state = "observed"
                age = int(elapsed.total_seconds())
        rows.append(
            {
                "key": key,
                "state": state,
                "recorded_at": None if at is None else stamp(at),
                "value_bytes": value,
                "age_seconds": age,
            }
        )
    return rows


def capacity_status(db, token, csrf, body):
    """Recorded capacity samples for a technical administrator (spec 096).

    It reports what was recorded, never a verified measurement of any host or disk.
    """
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": WORK_LOCK_TIMEOUT})
        db.execute(
            text("SELECT set_config('statement_timeout', :v, true)"),
            {"v": WORK_STATEMENT_TIMEOUT},
        )
    checked = identity.now_utc()
    categories = observe_capacity(db, checked)
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "fresh_within_seconds": int(CAPACITY_FRESH.total_seconds()),
        "clock_skew_seconds": int(CAPACITY_CLOCK_SKEW.total_seconds()),
        "categories": categories,
    }
    identity.audit(db, "operations.capacity_status", "success", user=user, scope="technical_admin")
    return identity.Result(200, payload)


def freshness(checked, recorded_at):
    """``(state, recorded_at, age_seconds)`` for a recorded time, as of ``checked``.

    A time further ahead of ``checked`` than the skew tolerance cannot be aged: it is ``stale``
    with no age, never ``observed``.
    """
    at = identity.aware(recorded_at)
    elapsed = checked - at
    if elapsed < -OBSERVATION_CLOCK_SKEW:
        return "stale", at, None
    elapsed = max(elapsed, timedelta())
    state = "observed" if elapsed <= OBSERVATION_FRESH else "stale"
    return state, at, int(elapsed.total_seconds())


def certificate_validity(checked, expires_at):
    if expires_at <= checked:
        return "expired"
    return "expiring" if expires_at <= checked + CERTIFICATE_EXPIRING else "valid"


def observe_certificates(db, checked):
    """One entry per catalogue key, from its latest recorded statement as of ``checked``."""
    table = CertificateObservation
    latest = {
        row.certificate: row
        for row in db.execute(select(table.certificate, table.recorded_at, table.expires_at))
    }
    rows = []
    for key in certificate_observations.KEYS:
        row = latest.get(key)
        entry = {
            "key": key,
            "state": "not_observed",
            "recorded_at": None,
            "expires_at": None,
            "validity": None,
            "age_seconds": None,
        }
        if row is not None:
            state, at, age = freshness(checked, row.recorded_at)
            expires = identity.aware(row.expires_at)
            entry.update(
                state=state,
                recorded_at=stamp(at),
                expires_at=stamp(expires),
                validity=certificate_validity(checked, expires),
                age_seconds=age,
            )
        rows.append(entry)
    return rows


def observe_models(db, checked):
    """One entry per catalogue key, from its latest recorded statement as of ``checked``."""
    table = ModelAvailabilityObservation
    latest = {
        row.model: row
        for row in db.execute(select(table.model, table.recorded_at, table.availability))
    }
    rows = []
    for key in model_observations.KEYS:
        row = latest.get(key)
        entry = {
            "key": key,
            "state": "not_observed",
            "recorded_at": None,
            "availability": None,
            "age_seconds": None,
        }
        if row is not None:
            state, at, age = freshness(checked, row.recorded_at)
            entry.update(
                state=state,
                recorded_at=stamp(at),
                availability=row.availability,
                age_seconds=age,
            )
        rows.append(entry)
    return rows


def recorded_view(db, token, csrf, body, event, observe, name, extra):
    """Shared path of the spec 109 views: authority, bounded read, receipt check, audit."""
    current = authority(
        db, token, csrf, body.scope, event_prefix="operations", scope_lock="installation"
    )
    if isinstance(current, identity.Result):
        return current
    user, _ = current
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT set_config('lock_timeout', :v, true)"), {"v": WORK_LOCK_TIMEOUT})
        db.execute(
            text("SELECT set_config('statement_timeout', :v, true)"),
            {"v": WORK_STATEMENT_TIMEOUT},
        )
    checked = identity.now_utc()
    rows = observe(db, checked)
    now = identity.now_utc()
    if identity.resolve(db, token, refresh_session=True) is None or now >= checked + timedelta(
        seconds=60
    ):
        return identity.denied(db, 401, "operations.session_denied", user=user)
    payload = {
        "schema_version": 1,
        "scope": "technical_admin",
        "actor_id": str(user.id),
        "checked_at": stamp(checked),
        "valid_until": stamp(checked + timedelta(seconds=60)),
        "fresh_within_seconds": int(OBSERVATION_FRESH.total_seconds()),
        "clock_skew_seconds": int(OBSERVATION_CLOCK_SKEW.total_seconds()),
        **extra,
        name: rows,
    }
    identity.audit(db, event, "success", user=user, scope="technical_admin")
    return identity.Result(200, payload)


def certificate_status(db, token, csrf, body):
    """Recorded certificate expiry statements for a technical administrator (spec 109).

    It reports what a writer recorded, never a verified inspection of any certificate.
    """
    return recorded_view(
        db,
        token,
        csrf,
        body,
        "operations.certificate_status",
        observe_certificates,
        "certificates",
        {"expiring_within_seconds": int(CERTIFICATE_EXPIRING.total_seconds())},
    )


def model_status(db, token, csrf, body):
    """Recorded model availability statements for a technical administrator (spec 109).

    It reports what a writer recorded; no model is started or contacted.
    """
    return recorded_view(
        db, token, csrf, body, "operations.model_status", observe_models, "models", {}
    )


def observe_assets(db, checked):
    """One entry per catalogue asset: its latest statement and approved target as of ``checked``."""
    obs = AssetVersionObservation
    latest = {
        row.asset: row
        for row in db.execute(select(obs.asset, obs.recorded_at, obs.status, obs.observed_version))
    }
    targets = {
        row.asset: row.target_version
        for row in db.execute(select(AssetVersionTarget.asset, AssetVersionTarget.target_version))
    }
    rows = []
    for key in asset_version_observations.KEYS:
        row, target = latest.get(key), targets.get(key)
        entry = {
            "key": key,
            "state": "not_observed",
            "status": None,
            "observed_version": None,
            "recorded_at": None,
            "age_seconds": None,
            "target_version": target,
            "relation": "not_comparable",
        }
        if row is not None:
            state, at, age = freshness(checked, row.recorded_at)
            entry.update(
                state=state,
                status=row.status,
                observed_version=row.observed_version,
                recorded_at=stamp(at),
                age_seconds=age,
            )
            # Information only: it approves nothing and starts no upgrade.
            if row.status == "reported" and target is not None:
                entry["relation"] = (
                    "matches_target" if row.observed_version == target else "differs_from_target"
                )
        rows.append(entry)
    return rows


def asset_version_status(db, token, csrf, body):
    """Recorded asset versions beside their approved targets, for a technical administrator.

    It reports what a writer recorded and what custody approved; it changes neither.
    """
    return recorded_view(
        db, token, csrf, body, "operations.asset_version_status", observe_assets, "assets", {}
    )
