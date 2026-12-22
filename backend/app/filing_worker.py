"""Restricted worker applying approved filing requests to a synthetic destination.

The effect happens outside any database transaction. The attempt claim commits first, so a
crash or timeout leaves an in-flight mark that is reconciled by lookup and never re-applied.
Locks always run: owner, source and review (shared), then the filing row.

Every attempt and every reconciliation episode owns the row revision its own claim produced. The
outcome is applied only if the row still carries exactly that revision: the comparison is part of
the locking read (``WHERE revision = :fence ... FOR UPDATE``), so it is decided by the database
against the latest committed version and cannot race a concurrent change. Every transition
increments the revision (the seal trigger enforces ``revision + 1``), hence a stale worker whose
claim was reaped, reconciled, re-claimed, cancelled or scrubbed meets a different revision and is
skipped without writing the row or its history. A stale but truthful result is discarded on
purpose: the newer attempt, or the next lookup, resolves the filing.
"""

import argparse
import secrets
import time

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from app import (
    filing,
    folder_authority,
    folder_destination,
    identity,
    policy,
    synthetic_ledger,
    worker_heartbeats,
)
from app import queue_eligibility as eligible
from app.config import settings
from app.db import SessionLocal
from app.models import DocumentRecord, DocumentVersion, FilingExecution
from app.models import InvoiceReview as Review
from app.notification_worker import lock_owner


def lock_row(db, execution_id, revision=None):
    """Lock the filing row; with ``revision`` the lock only succeeds on exactly that revision."""
    query = select(FilingExecution).where(FilingExecution.id == execution_id)
    if revision is not None:
        query = query.where(FilingExecution.revision == revision)
    return db.scalar(query.with_for_update().execution_options(populate_existing=True))


def candidates(db, limit, kind=filing.DESTINATION):
    """Due work of one destination kind: a synthetic pass never touches a folder filing and vice versa."""
    now = identity.now_utc()
    return list(
        db.execute(
            select(
                FilingExecution.id,
                FilingExecution.owner_id,
                FilingExecution.scope_key,
                FilingExecution.document_id,
                FilingExecution.state,
                FilingExecution.attempt_started_at,
            )
            .where(
                FilingExecution.destination == kind,
                or_(eligible.filing_due(now), eligible.filing_in_flight_expired(now)),
            )
            .order_by(FilingExecution.next_attempt_at, FilingExecution.id)
            .limit(limit)
        )
    )


def lock_plan(db, document_id):
    """Shared locks on the source and its review; always taken before the filing row."""
    source = db.scalar(
        select(DocumentRecord)
        .where(DocumentRecord.id == document_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    review = db.scalar(
        select(Review)
        .where(Review.document_id == document_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    return source, review


def inspect_original(row, source, review):
    """The exact unchanged original this row is bound to (spec 119), judged without any review or plan.

    The path is derived from the document id, never read from a plan, and the source must still be the exact
    revision, owner and scope, still unreviewed and still copy-restricted.
    """
    if (
        source.id != row.document_id
        or source.revision != row.source_revision
        or source.owner_id != row.owner_id
        or source.scope_key != row.scope_key
        or (review is not None and review.state == "reviewed")
    ):
        return "plan_changed", None
    path = filing.canonical_path(filing.original_path(row.document_id))
    if filing.destination_key(row.scope_key, path) != row.destination_key:
        return "plan_changed", None
    return None, (path, source.sha256, source.byte_size)


def inspect(row, user, granted, source, review):
    """Return (cancel_reason, effect) for the exact approved plan this row is bound to."""
    if user is None or not user.is_active:
        return "owner_unavailable", None
    if not granted:
        return "scope_unavailable", None
    if source is not None and filing.is_opaque(row, source):
        return inspect_original(row, source, review)
    plan = filing.current_plan(source, review)
    if (
        plan is None
        or review.revision != row.plan_revision
        or source.revision != row.source_revision
        or source.owner_id != row.owner_id
        or review.owner_id != row.owner_id
        or source.scope_key != row.scope_key
    ):
        return "plan_changed", None
    try:
        key = filing.destination_key(row.scope_key, plan["relative_path"])
        path = filing.canonical_path(plan["relative_path"])
    except ValueError:
        return "plan_changed", None
    if key != row.destination_key:
        return "plan_changed", None
    return None, (path, source.sha256, source.byte_size)


def folder_original(db, source, row):
    """The exact approved original bytes, or None unless this request may write exactly them.

    The request's own provenance decides (``filing.consent_authorizes``: a pilot request needs a listed
    fixture hash, an alpha request its still-matching consent), then the bytes must have the recorded
    size and SHA-256. Read under the same shared source lock as the claim, for the exact source revision.
    """
    if not filing.consent_authorizes(row, source):
        return None
    data = db.scalar(
        select(DocumentVersion.original_bytes).where(
            DocumentVersion.document_id == source.id,
            DocumentVersion.revision == row.source_revision,
        )
    )
    if data is None:
        return None
    data = bytes(data)
    return (
        data
        if folder_destination.acceptable_original(
            data, source.sha256, source.byte_size, consented=row.folder_consent is not None
        )
        else None
    )


def claim(db, candidate, kind=filing.DESTINATION, connector=None):
    # Lock order everywhere: owner, source, review, filing row. Forgetting follows the same order.
    user, granted = lock_owner(db, candidate.owner_id, candidate.scope_key)
    if kind == filing.LOCAL_FOLDER:
        folder_authority.shared(db)
    source, review = lock_plan(db, candidate.document_id)
    row = lock_row(db, candidate.id)
    if (
        row is None
        or row.state not in {"pending", "unknown"}
        or row.scrubbed_at is not None
        or row.destination != kind
    ):
        return "skipped", None
    now = identity.now_utc()
    in_flight = row.state == "pending" and row.attempt_started_at is not None
    if in_flight and identity.aware(row.attempt_started_at) > now - filing.IN_FLIGHT_DEADLINE:
        return "skipped", None
    if not in_flight and (row.next_attempt_at is None or identity.aware(row.next_attempt_at) > now):
        return "skipped", None
    if in_flight:
        # A prior claim never reported back: its effect may exist, so reconcile, never re-apply.
        filing.change(
            db,
            row,
            "unknown",
            now,
            state="unknown",
            reason="ambiguous_outcome",
            attempt_started_at=None,
            next_attempt_at=now + filing.RECONCILE_INTERVAL,
        )
        return "unknown", None
    if row.state == "unknown":
        # A lookup contacts the connector too (spec 102): never for a lost scope or without `read`.
        if connector is not None and not (
            granted
            and policy.evaluate(db, candidate.owner_id, connector, "read", candidate.scope_key)
        ):
            return "denied", None
        # The episode is identified by the revision that put the row into this unknown state.
        return "reconcile", (str(row.id), row.revision)
    reason, effect = inspect(row, user, granted, source, review)
    intent = {}
    if not reason and kind == filing.LOCAL_FOLDER:
        try:
            folder_destination.parts_of(effect[0])
        except folder_destination.FolderError:
            reason = "plan_changed"
        if not reason and (
            row.folder_root_id != settings.filing_folder_root_id or not row.folder_root_id
        ):
            reason = "plan_changed"
        if not reason and folder_original(db, source, row) is None:
            reason = "plan_changed"
        if not reason and folder_authority.stale(db, row):
            reason = "authority_expired"
        if not reason and row.folder_proof is None:
            # The intent is committed with the first claim, before any disk effect, and then sealed.
            intent = {
                "folder_proof": secrets.token_hex(32),
                "folder_target": effect[0],
                "folder_sha256": effect[1],
                "folder_size": effect[2],
            }
        elif not reason and (row.folder_target, row.folder_sha256, row.folder_size) != effect:
            reason = "plan_changed"
    if reason:
        filing.change(db, row, "cancelled", now, **filing.resolve("cancelled", now, reason))
        return "cancelled", None
    if connector is not None and not policy.authorize_send(
        db, user, row.scope_key, connector, [str(row.id), *effect]
    ):
        return "denied", None
    filing.change(
        db,
        row,
        "attempted",
        now,
        attempts=row.attempts + 1,
        attempt_started_at=now,
        # The authorization is consumed by the first claim, in the same atomic update.
        authorization_consumed_at=row.authorization_consumed_at or now,
        reason=None,
        **intent,
    )
    # The attempt owns the revision its own claim just produced.
    return "apply", (str(row.id), *effect, row.revision)


def finish(db, candidate, outcome, fence):
    lock_owner(db, candidate.owner_id, candidate.scope_key)
    row = lock_row(db, candidate.id, fence)
    if row is None or row.state != "pending" or row.attempt_started_at is None:
        return "skipped"
    return apply_outcome(db, row, outcome)


def apply_outcome(db, row, outcome):
    now = identity.now_utc()
    if outcome == filing.Outcome.ACCEPTED:
        filing.change(db, row, "filed", now, **filing.resolve("filed", now))
        return "filed"
    if outcome == filing.Outcome.COLLISION:
        filing.change(db, row, "failed", now, **filing.resolve("failed", now, "collision"))
        return "failed"
    if outcome == filing.Outcome.TIMEOUT:
        filing.change(
            db,
            row,
            "unknown",
            now,
            state="unknown",
            reason="ambiguous_outcome",
            attempt_started_at=None,
            next_attempt_at=now + filing.RECONCILE_INTERVAL,
        )
        return "unknown"
    if row.attempts >= filing.MAX_ATTEMPTS:
        filing.change(db, row, "failed", now, **filing.resolve("failed", now, "attempts_exhausted"))
        return "failed"
    filing.change(
        db,
        row,
        "retry_scheduled",
        now,
        reason="transient_error",
        attempt_started_at=None,
        next_attempt_at=now + filing.BACKOFF[row.attempts - 1],
    )
    return "retried"


def candidate_is_folder(db, candidate):
    # The destination kind is sealed at insert, so it can be read without a lock.
    return (
        db.scalar(select(FilingExecution.destination).where(FilingExecution.id == candidate.id))
        == filing.LOCAL_FOLDER
    )


def reconcile(db, candidate, found, fence):
    lock_owner(db, candidate.owner_id, candidate.scope_key)
    folder = candidate_is_folder(db, candidate)
    if folder:
        folder_authority.shared(db)
    row = lock_row(db, candidate.id, fence)
    if row is None or row.state != "unknown":
        return "skipped"
    now = identity.now_utc()
    if found == filing.Lookup.FILED:
        filing.change(db, row, "reconciled", now, **filing.resolve("filed", now))
        return "filed"
    if found == filing.Lookup.COLLISION:
        # The name belongs to something that is not this filing and Butler never linked it.
        filing.change(db, row, "failed", now, **filing.resolve("failed", now, "collision"))
        return "failed"
    if found in {filing.Lookup.UNAVAILABLE, filing.Lookup.UNPROVEN}:
        filing.change(
            db,
            row,
            "unknown",
            now,
            reason="ownership_unproven" if found == filing.Lookup.UNPROVEN else "ambiguous_outcome",
            next_attempt_at=now + filing.BACKOFF[-1],
        )
        return "unknown"
    if row.attempts >= filing.MAX_ATTEMPTS:
        filing.change(db, row, "failed", now, **filing.resolve("failed", now, "attempts_exhausted"))
        return "failed"
    if folder and folder_authority.stale(db, row):
        # Nothing is published and this request may never publish: it ends instead of waiting to retry.
        filing.change(
            db, row, "cancelled", now, **filing.resolve("cancelled", now, "authority_expired")
        )
        return "cancelled"
    filing.change(
        db,
        row,
        "reconciled",
        now,
        state="pending",
        reason="reconciled_absent",
        attempt_started_at=None,
        next_attempt_at=now,
    )
    return "retried"


def publish_locked(maker, candidate, fence, destination):
    """The folder effect, inside the transaction that holds the owner, source, review and filing locks.

    Forgetting, cancelling or revoking needs one of those locks, so it waits for the effect; one that
    committed first is seen by the re-inspection below and nothing is written. The fence makes a stale
    claimant (reaped, reconciled, re-claimed) fail before any disk effect.
    """
    with maker.begin() as db:
        user, granted = lock_owner(db, candidate.owner_id, candidate.scope_key)
        # Held through the effect: revocation or activation waits for it.
        folder_authority.shared(db)
        source, review = lock_plan(db, candidate.document_id)
        row = lock_row(db, candidate.id, fence)
        if row is None or row.state != "pending" or row.attempt_started_at is None:
            return "skipped"
        reason, effect = inspect(row, user, granted, source, review)
        data = None if reason else folder_original(db, source, row)
        if not reason and (
            data is None
            or not row.folder_proof
            or (row.folder_target, row.folder_sha256, row.folder_size) != effect
        ):
            reason = "plan_changed"
        if not reason and folder_authority.stale(db, row):
            reason = "authority_expired"
        if reason:
            # Provably before any effect: nothing was written for this attempt.
            now = identity.now_utc()
            filing.change(db, row, "cancelled", now, **filing.resolve("cancelled", now, reason))
            return "cancelled"
        try:
            outcome = destination.publish(row.folder_proof, effect[0], data, row.folder_epoch)
        except Exception:  # noqa: BLE001 - an unknown destination failure is ambiguous
            outcome = filing.Outcome.TIMEOUT
        return apply_outcome(db, row, outcome)


def folder_intent(maker, candidate):
    with maker.begin() as db:
        row = db.execute(
            select(
                FilingExecution.folder_proof,
                FilingExecution.folder_target,
                FilingExecution.folder_sha256,
                FilingExecution.folder_size,
            ).where(FilingExecution.id == candidate.id)
        ).first()
    return None if row is None or None in tuple(row) else tuple(row)


def process(maker, candidate, destination, write_ok=True):
    kind = getattr(destination, "kind", filing.DESTINATION)
    if (
        kind == filing.LOCAL_FOLDER
        and not write_ok
        and candidate.state == "pending"
        and candidate.attempt_started_at is None
    ):
        return "skipped"  # quarantine or reconcile-only: fresh work and retries never write
    with maker.begin() as db:
        action, payload = claim(db, candidate, kind, policy.governed(destination))
    if action == "apply" and kind == filing.LOCAL_FOLDER:
        return publish_locked(maker, candidate, payload[-1], destination)
    if action == "reconcile" and kind == filing.LOCAL_FOLDER:
        _, fence = payload
        intent = folder_intent(maker, candidate)
        try:
            found = destination.lookup(*intent) if intent else filing.Lookup.UNAVAILABLE
        except Exception:  # noqa: BLE001 - lookup failure keeps the ambiguity visible
            found = filing.Lookup.UNAVAILABLE
        with maker.begin() as db:
            return reconcile(db, candidate, found, fence)
    if action == "apply":
        key, path, sha256, size, fence = payload
        try:
            outcome = destination.put(key, path, sha256, size)
        except Exception:  # noqa: BLE001 - an unknown destination failure is ambiguous
            outcome = filing.Outcome.TIMEOUT
        with maker.begin() as db:
            return finish(db, candidate, outcome, fence)
    if action == "reconcile":
        key, fence = payload
        try:
            found = destination.lookup(key)
        except Exception:  # noqa: BLE001 - lookup failure keeps the ambiguity visible
            found = filing.Lookup.UNAVAILABLE
        with maker.begin() as db:
            return reconcile(db, candidate, found, fence)
    return action


def folder_write_allowed(destination, maker, reconcile_only):
    """Writes need a current authority that the folder agrees with, and a root whose evidence the database
    knows (design.md, restore authority and restore quarantine). Returns (allowed, unknown evidence)."""
    if reconcile_only:
        return False, 0
    with maker.begin() as db:
        epoch = folder_authority.current_epoch(db)
        known = set(
            db.scalars(
                select(FilingExecution.folder_proof).where(
                    FilingExecution.folder_proof.is_not(None)
                )
            )
        )
    strangers = destination.unknown_evidence(known)
    if strangers is None:
        return False, 0
    released = epoch is not None and destination.authority_epoch() == epoch
    return released and not strangers, len(strangers)


def run_once(destination, maker=SessionLocal, limit=100, reconcile_only=False):
    if not 1 <= limit <= 100:
        raise ValueError("A bounded pass is required")
    kind = getattr(destination, "kind", filing.DESTINATION)
    result = {
        key: 0
        for key in (
            "checked",
            "filed",
            "retried",
            "unknown",
            "failed",
            "cancelled",
            "skipped",
            "denied",
            "errors",
        )
    }
    if kind == filing.LOCAL_FOLDER and policy.governed(destination) is not None:
        raise ValueError("An external connector cannot use the local folder kind")
    write_ok = True
    try:
        if kind == filing.LOCAL_FOLDER:
            write_ok, strangers = folder_write_allowed(destination, maker, reconcile_only)
            result["quarantined"] = strangers
        with maker.begin() as db:
            batch = candidates(db, limit, kind)
    except SQLAlchemyError:
        result["errors"] += 1
        return result
    result["checked"] = len(batch)
    for item in batch:
        try:
            result[process(maker, item, destination, write_ok)] += 1
        except (SQLAlchemyError, ValueError):
            # A failed transaction rolls back; an uncommitted claim never started an effect.
            result["errors"] += 1
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Restricted filing worker; synthetic destinations only (memory, durable ledger, pilot folder)"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--once", action="store_true")
    group.add_argument("--loop", action="store_true")
    parser.add_argument(
        "--destination",
        choices=["memory", "durable", "folder"],
        default="memory",
        help="memory (default, forgets on restart), the opt-in durable synthetic ledger, "
        "or the opt-in synthetic local pilot folder",
    )
    parser.add_argument(
        "--reconcile-only",
        action="store_true",
        help="folder only: resolve unknown filings by lookup and never write (use after a restore)",
    )
    parser.add_argument("--interval", type=int, default=30, choices=range(1, 301))
    args = parser.parse_args()
    if (
        settings.env not in {"development", "test", "family_alpha"}
        or settings.postgres_user != "butler_runtime"
    ):
        raise RuntimeError(
            "Filing worker requires development/test or family restricted runtime credentials"
        )
    if settings.env == "family_alpha" and args.destination != "folder":
        raise RuntimeError("The family installation files only to the marked local folder")
    if settings.env == "test" and not settings.postgres_db.startswith("butler_test"):
        raise RuntimeError("Disposable test database required")
    if args.reconcile_only and args.destination != "folder":
        raise SystemExit("--reconcile-only applies to the folder destination only")
    if args.destination == "folder":
        destination = folder_destination.FolderDestination()
    elif args.destination == "durable":
        # Explicit opt-in; the ledger is verified (environment, marker, directory) on construction.
        destination = synthetic_ledger.DurableSyntheticDestination()
    else:
        destination = filing.SyntheticDestination()
    while True:
        if args.loop:
            worker_heartbeats.beat("filing_worker")
        result = run_once(destination, reconcile_only=args.reconcile_only)
        print(
            "Synthetic filing pass: " + ", ".join(f"{k}={v}" for k, v in result.items()),
            flush=True,
        )
        if args.once:
            if result.get("errors"):
                raise SystemExit(1)
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
