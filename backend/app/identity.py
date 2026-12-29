"""Local identity. Call inside a transaction and commit before releasing a result."""

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from math import ceil
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuditEvent, AuthRateWindow, AuthSession, Credential, Scope, User, UserScope

SCOPES = frozenset(
    {
        "household_shared",
        "member_a_private",
        "member_b_private",
        "parents_child",
        "member_business",
        "finance_private",
        "technical_admin",
    }
)
COOKIE = "__Host-butler_session"
SESSION_LIFETIME = timedelta(hours=8)
IDLE_LIFETIME = timedelta(minutes=30)
RATE_WINDOW = timedelta(minutes=15)
# Spec 126: only failed password sign-ins are counted. An account is never locked: after FREE_FAILURES a growing wait
# applies, and one place (a network address, or an approved browser) has a wide limit across all accounts.
FREE_FAILURES = 4
WAITS = tuple(timedelta(seconds=s) for s in (5, 10, 20, 40, 60))
PLACE_FAILURES = 100
_hasher = PasswordHasher()
_dummy_hash = _hasher.hash(secrets.token_urlsafe(32))
_hash_slots = BoundedSemaphore(2)


def now_utc() -> datetime:
    return datetime.now(UTC)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str) -> str:
    if not 14 <= len(password) or len(password.encode()) > 1024:
        raise ValueError("Password must contain at least 14 characters and at most 1024 bytes")
    with _hash_slots:
        return _hasher.hash(password)


def audit(
    db: Session,
    event: str,
    result: str,
    *,
    user: User | None = None,
    scope: str = "technical_admin",
    entity: str | None = None,
    metadata: dict | None = None,
    entity_type: str = "identity",
    approval_id=None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    # Security-event scope is metadata, not a grant of technical_admin access.
    db.add(
        AuditEvent(
            environment=settings.env,
            initiator_type="human" if user else "anonymous",
            initiator_id=str(user.id) if user else "anonymous",
            scope_key=scope,
            event_type=event,
            entity_type=entity_type,
            approval_id=approval_id,
            before_json=before,
            after_json=after,
            entity_id=entity,
            result_status=result,
            source_context={},
            metadata_json=metadata or {},
        )
    )
    db.flush()  # Any audit persistence error aborts the enclosing operation.


def attempt(db: Session, key: str, limit: int, now: datetime) -> bool:
    table = AuthRateWindow.__table__
    factory = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stale = table.c.window_started_at <= now - RATE_WINDOW
    stmt = factory(table).values(key=digest(key), window_started_at=now, attempts=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.key],
        set_={
            "window_started_at": case((stale, now), else_=table.c.window_started_at),
            "attempts": case((stale, 1), else_=table.c.attempts + 1),
        },
    ).returning(table.c.attempts)
    return db.execute(stmt).scalar_one() <= limit


def failure_wait(failures: int) -> timedelta:
    """How long after its last failure an account must wait before the next password is looked at."""
    if failures <= FREE_FAILURES:
        return timedelta(0)
    return WAITS[min(failures - FREE_FAILURES, len(WAITS)) - 1]


def _reserve(db: Session, key: str, now: datetime, ready, start) -> tuple[datetime, int] | None:
    """Add one failure to a counter when `ready` holds; otherwise change nothing and return its time and count.

    One conditional upsert, so parallel guesses queue on the row and cannot share a free attempt. `forgive` undoes it.
    """
    table = AuthRateWindow.__table__
    factory = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    last, count = table.c.window_started_at, table.c.attempts
    stale = last <= now - RATE_WINDOW
    stmt = factory(table).values(key=digest(key), window_started_at=now, attempts=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.key],
        set_={
            "window_started_at": start(last, stale),
            "attempts": case((stale, 1), else_=count + 1),
        },
        where=or_(stale, *ready(last, count)),
    ).returning(count)
    if db.execute(stmt).scalar_one_or_none() is not None:
        return None
    row = db.execute(select(last, count).where(table.c.key == digest(key))).one()
    return aware(row[0]), row[1]


def _seconds_until(moment: datetime, now: datetime) -> int:
    return max(1, ceil((moment - now).total_seconds()))


def reserve_failure(db: Session, key: str, now: datetime) -> int:
    """Count an account's password attempt as failed before checking it. Returns 0, or the seconds still to wait; then
    nothing was counted, so knocking during a wait never prolongs it. Here `window_started_at` is the last failure."""

    def ready(last, count):
        conditions = [count <= FREE_FAILURES]
        for step, wait in enumerate(WAITS, start=FREE_FAILURES + 1):
            reached = count >= step if step == FREE_FAILURES + len(WAITS) else count == step
            conditions.append(and_(reached, last <= now - wait))
        return conditions

    refused = _reserve(db, key, now, ready, lambda last, stale: now)
    return _seconds_until(refused[0] + failure_wait(refused[1]), now) if refused else 0


def reserve_place(db: Session, key: str, now: datetime) -> int:
    """The same for one address or approved browser, across all accounts: a fixed window that its first failure opens.
    Returns 0, or the seconds left in the window; a refused attempt is not counted."""
    refused = _reserve(
        db,
        key,
        now,
        lambda last, count: [count < PLACE_FAILURES],
        lambda last, stale: case((stale, now), else_=last),
    )
    return _seconds_until(refused[0] + RATE_WINDOW, now) if refused else 0


def forgive(db: Session, key: str, *, all_failures: bool) -> None:
    table = AuthRateWindow.__table__
    remaining = 0 if all_failures else case((table.c.attempts > 0, table.c.attempts - 1), else_=0)
    db.execute(update(table).where(table.c.key == digest(key)).values(attempts=remaining))


def source_group(host: str) -> str:
    """What one visitor is counted as. An IPv6 visitor usually owns a whole /64, so its addresses share one counter."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((int(address) >> 64 << 64, 64)))


def login_keys(slug: str, source: str, browser: str | None) -> tuple[str, str]:
    """The two counters of one attempt. An approved browser has its own pair, so failures elsewhere cannot slow it."""
    if browser:
        return "source:browser:" + browser, f"account:{slug}:browser:{browser}"
    return "source:" + source, "account:" + slug


@dataclass
class Result:
    status: int
    payload: dict = field(repr=False)
    token: str | None = field(default=None, repr=False)
    csrf: str | None = field(default=None, repr=False)
    retry_after: int | None = None


def denied(
    db: Session,
    status: int,
    event: str,
    *,
    user: User | None = None,
    scope: str = "technical_admin",
) -> Result:
    audit(db, event, "denied", user=user, scope=scope)
    return Result(status, {"detail": "Too many attempts" if status == 429 else "Access denied"})


def login(
    db: Session,
    slug: str,
    password: str,
    source: str,
    old_token: str | None,
    browser: str | None = None,
) -> Result:
    """`browser` is the id of an approved, unexpired browser, or nothing. It selects counters and grants nothing."""
    now = now_utc()
    place, account = login_keys(slug, source, browser)
    wait = reserve_place(db, place, now)
    if not wait and (wait := reserve_failure(db, account, now)):
        forgive(db, place, all_failures=False)  # no password was looked at
    if wait:
        outcome = denied(db, 429, "auth.rate_limited")
        outcome.retry_after = wait
        return outcome
    user = db.scalar(select(User).where(User.slug == slug).with_for_update())
    credential = db.get(Credential, user.id) if user else None
    hashed = credential.password_hash if credential else _dummy_hash
    try:
        with _hash_slots:
            valid = _hasher.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        valid = False
    if not valid or user is None or not user.is_active or credential is None:
        # Never reveal whether the slug exists or is disabled.
        return denied(db, 401, "auth.login_denied")
    forgive(db, place, all_failures=False)
    forgive(db, account, all_failures=True)
    if _hasher.check_needs_rehash(hashed):
        credential.password_hash = password_hash(password)
        credential.changed_at = now
    token, csrf, session = start_session(db, user, now, old_token)
    audit(db, "auth.login", "success", user=user, entity=str(session.id))
    return Result(200, {"user_id": str(user.id), "csrf_token": csrf}, token, csrf)


def start_session(
    db: Session, user: User, now: datetime, old_token: str | None
) -> tuple[str, str, AuthSession]:
    """The one place a session is created (password and OIDC sign-in); the old cookie's session is revoked."""
    if old_token and len(old_token) <= 128:
        db.execute(
            update(AuthSession)
            .where(AuthSession.token_hash == digest(old_token))
            .values(revoked_at=now)
        )
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    session = AuthSession(
        user_id=user.id,
        token_hash=digest(token),
        csrf_hash=digest(csrf),
        created_at=now,
        last_seen_at=now,
        expires_at=now + SESSION_LIFETIME,
    )
    db.add(session)
    db.flush()
    return token, csrf, session


def resolve(
    db: Session, token: str | None, *, refresh_session: bool = False
) -> tuple[User, AuthSession] | None:
    if not token or not 40 <= len(token) <= 128:
        return None
    # Lock session while checking/touching it so logout is serialized.
    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == digest(token))
        .with_for_update()
        .execution_options(populate_existing=refresh_session)
    )
    if session is None:
        return None
    user = db.get(User, session.user_id)
    now = now_utc()
    if (
        user is None
        or not user.is_active
        or session.revoked_at is not None
        or aware(session.expires_at) <= now
        or aware(session.last_seen_at) <= now - IDLE_LIFETIME
    ):
        return None
    return user, session


def memberships(db: Session, user: User) -> list[str]:
    return list(
        db.scalars(
            select(Scope.key)
            .join(UserScope, UserScope.scope_id == Scope.id)
            .where(UserScope.user_id == user.id)
            .order_by(Scope.key)
        )
    )


def inspect_identity(db: Session, token: str | None, scope: str | None = None) -> Result:
    identity = resolve(db, token)
    if identity is None:
        return denied(db, 401, "auth.session_denied")
    user, session = identity
    scopes = memberships(db, user)
    if scope is not None and (scope not in SCOPES or scope not in scopes):
        return denied(
            db,
            403,
            "auth.scope_denied",
            user=user,
            scope=scope if scope in SCOPES else "technical_admin",
        )
    session.last_seen_at = now_utc()
    audit(
        db,
        "auth.scope_read" if scope else "auth.identity_read",
        "success",
        user=user,
        scope=scope or "technical_admin",
        entity=str(session.id),
    )
    return Result(
        200,
        {"id": str(user.id), "display_name": user.display_name, "scopes": scopes}
        if scope is None
        else {"scope": scope, "allowed": True},
    )


def logout(db: Session, token: str | None, csrf: str | None) -> Result:
    identity = resolve(db, token)
    if identity is None:
        return denied(db, 401, "auth.session_denied")
    user, session = identity
    if not csrf or len(csrf) > 128 or not hmac.compare_digest(session.csrf_hash, digest(csrf)):
        return denied(db, 403, "auth.csrf_denied", user=user)
    session.revoked_at = now_utc()
    audit(db, "auth.logout", "success", user=user, entity=str(session.id))
    return Result(200, {"status": "signed_out"})


def bootstrap_session(db: Session, token: str | None) -> Result:
    current = resolve(db, token)
    if current is None:
        return denied(db, 401, "auth.session_denied")
    user, session = current
    csrf = secrets.token_urlsafe(32)
    session.csrf_hash = digest(csrf)
    session.last_seen_at = now_utc()
    audit(db, "auth.session_bootstrap", "success", user=user, entity=str(session.id))
    return Result(
        200,
        {
            "user": {
                "id": str(user.id),
                "display_name": user.display_name,
                "scopes": memberships(db, user),
            },
            "csrf_token": csrf,
        },
        csrf=csrf,
    )
