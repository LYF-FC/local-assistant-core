"""OIDC pairing state for spec 122 (provisional number). Call inside a transaction; commit before releasing a result.

Two kinds of caller, two database roles. The web routes run as the restricted runtime role: they can record a
pending browser, start and consume a transaction, move an enrolment to ``pending`` and open a session for an
existing link. The operator functions (create_enrollment, confirm_link, approve_browser and the revocations) run
on the privileged connection only: the runtime role holds no privilege that could create a link or approve a
browser, so a callback can never grant access by itself.
"""

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import identity
from app.config import settings
from app.models import (
    AuditEvent,
    AuthSession,
    OidcBrowser,
    OidcEnrollment,
    OidcLink,
    OidcSession,
    OidcTransaction,
    User,
)
from app.oidc import Identity, new_secret

BROWSER_COOKIE = "__Host-butler_browser"
TRANSACTION_COOKIE = "__Host-butler_oidc"
# Owner decision O7: an approved browser expires 180 days after its last successful sign-in. The device cookie
# is given the same age and is renewed by each sign-in. The migration holds the same number in its triggers.
BROWSER_LIFETIME = timedelta(days=180)
BROWSER_COOKIE_AGE = BROWSER_LIFETIME
TRANSACTION_LIFETIME = timedelta(minutes=10)
ENROLLMENT_LIFETIME = timedelta(minutes=15)
PENDING_BROWSER_LIFETIME = timedelta(minutes=30)
PENDING_BROWSER_CAP = 50
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8


class Refused(Exception):
    """An operator or request step was refused; the reason is a fixed code and never contains secrets."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def subject_digest(issuer: str, subject: str) -> str:
    return identity.digest(issuer + "\n" + subject)[:12]


def operator_audit(db: Session, event: str, user: User | None, before=None, after=None, **meta):
    db.add(
        AuditEvent(
            environment=settings.env,
            initiator_type="local_admin",
            initiator_id="trusted_host_operator",
            scope_key="technical_admin",
            event_type=event,
            entity_type="oidc",
            entity_id=str(user.id) if user else None,
            result_status="success",
            before_json=before,
            after_json=after,
            source_context={},
            metadata_json=meta,
        )
    )
    db.flush()


def match_hash(stored: str, presented: str) -> bool:
    return hmac.compare_digest(stored, identity.digest(presented))


# --- browsers (runtime: request; operator: approve and revoke) ---------------------------------------------


def browser_for_cookie(db: Session, cookie: str | None) -> OidcBrowser | None:
    if not cookie or not 20 <= len(cookie) <= 128:
        return None
    return db.scalar(select(OidcBrowser).where(OidcBrowser.cookie_hash == identity.digest(cookie)))


def browser_expires_at(browser: OidcBrowser) -> datetime | None:
    """When an approved browser stops being valid; none for a browser that was never approved."""
    stamp = browser.last_signin_at or browser.approved_at
    return identity.aware(stamp) + BROWSER_LIFETIME if stamp else None


def browser_is_approved(browser: OidcBrowser | None, now: datetime) -> bool:
    """Approved, not revoked and not expired. The instant of expiry is already expired."""
    if browser is None or browser.state != "approved":
        return False
    expires = browser_expires_at(browser)
    return expires is not None and now < expires


def browser_status(browser: OidcBrowser, now: datetime) -> str:
    if browser.state == "approved" and not browser_is_approved(browser, now):
        return "expired"
    return browser.state


def renew_browser(db: Session, browser: OidcBrowser, now: datetime) -> str | None:
    """Move the last sign-in forward in one conditional update. Returns a refusal code, or None when renewed.

    The condition repeats the expiry test, so a browser revoked or expired between the decision and now is not
    renewed (the database trigger refuses it as well). The time never moves backwards.
    """
    result = db.execute(
        update(OidcBrowser)
        .where(
            OidcBrowser.id == browser.id,
            OidcBrowser.state == "approved",
            OidcBrowser.last_signin_at > now - BROWSER_LIFETIME,
        )
        .values(
            last_signin_at=case(
                (OidcBrowser.last_signin_at < now, now), else_=OidcBrowser.last_signin_at
            )
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount:
        db.refresh(browser)
        return None
    db.refresh(browser)
    return "browser_expired" if browser.state == "approved" else "browser_unapproved"


def request_browser(db: Session, now: datetime) -> tuple[str, OidcBrowser]:
    """Record a pending browser and return its new device cookie value. It grants nothing."""
    open_rows = db.scalar(
        select(func.count())
        .select_from(OidcBrowser)
        .where(OidcBrowser.state == "pending", OidcBrowser.expires_at > now)
    )
    if open_rows >= PENDING_BROWSER_CAP:
        raise Refused("browser_cap")
    cookie = new_secret(32)
    for _ in range(5):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        row = OidcBrowser(
            cookie_hash=identity.digest(cookie),
            pairing_code=code,
            state="pending",
            created_at=now,
            expires_at=now + PENDING_BROWSER_LIFETIME,
        )
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            continue
        return cookie, row
    raise Refused("browser_code")


def normalise_code(value: str) -> str:
    return value.replace("-", "").replace(" ", "").upper()


def approve_browser(db: Session, code: str, user: User, label: str, now: datetime) -> OidcBrowser:
    label = label.strip()
    if not label or len(label) > 64 or any(ord(ch) < 32 for ch in label):
        raise Refused("label_invalid")
    row = db.scalar(
        select(OidcBrowser)
        .where(OidcBrowser.pairing_code == normalise_code(code))
        .with_for_update()
    )
    if row is None or row.state != "pending":
        raise Refused("browser_unknown")
    if identity.aware(row.expires_at) <= now:
        raise Refused("browser_expired")
    if not user.is_active:
        raise Refused("user_disabled")
    row.state, row.user_id, row.label, row.approved_at = "approved", user.id, label, now
    row.last_signin_at = now  # the approval starts the 180 days
    db.flush()
    operator_audit(db, "oidc.browser_approved", user, label=label, browser=str(row.id))
    return row


def revoke_browser(db: Session, browser_id, now: datetime) -> int:
    row = db.scalar(select(OidcBrowser).where(OidcBrowser.id == browser_id).with_for_update())
    if row is None or row.state == "revoked":
        raise Refused("browser_unknown")
    user = db.get(User, row.user_id) if row.user_id else None
    row.state, row.revoked_at = "revoked", now
    db.flush()
    revoked = revoke_sessions(db, OidcSession.browser_id == row.id, now)
    operator_audit(db, "oidc.browser_revoked", user, browser=str(row.id), sessions_revoked=revoked)
    return revoked


def clear_pending(db: Session, now: datetime) -> int:
    """Close every pending browser request, so a flood cannot hold the cap. Approved browsers are untouched."""
    rows = db.scalars(
        select(OidcBrowser).where(OidcBrowser.state == "pending").with_for_update()
    ).all()
    for row in rows:
        row.state, row.revoked_at = "revoked", now
    db.flush()
    operator_audit(db, "oidc.pending_cleared", None, count=len(rows))
    return len(rows)


def revoke_sessions(db: Session, condition, now: datetime) -> int:
    """Revoke every ordinary session labelled by ``oidc_sessions`` rows matching the condition."""
    ids = select(OidcSession.session_id).where(condition)
    result = db.execute(
        update(AuthSession)
        .where(AuthSession.id.in_(ids), AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return result.rowcount or 0


# --- transactions (runtime) ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Begun:
    state: str
    nonce: str
    verifier: str | None
    cookie: str


def begin_transaction(
    db: Session,
    purpose: str,
    now: datetime,
    *,
    browser: OidcBrowser | None = None,
    enrollment: OidcEnrollment | None = None,
    prior_token: str | None = None,
    pkce: bool,
) -> Begun:
    state, nonce, cookie = new_secret(), new_secret(), new_secret(32)
    verifier = new_secret(64) if pkce else None
    db.add(
        OidcTransaction(
            state_hash=identity.digest(state),
            nonce_hash=identity.digest(nonce),
            binding_hash=identity.digest(cookie),
            code_verifier=verifier,
            purpose=purpose,
            environment=settings.env,
            enrollment_id=enrollment.id if enrollment else None,
            browser_id=browser.id if browser else None,
            prior_session_hash=(
                identity.digest(prior_token) if prior_token and len(prior_token) <= 128 else None
            ),
            created_at=now,
            expires_at=now + TRANSACTION_LIFETIME,
        )
    )
    db.flush()
    return Begun(state, nonce, verifier, cookie)


@dataclass(frozen=True)
class Consumed:
    purpose: str
    nonce_hash: str
    verifier: str | None
    enrollment_id: object
    browser_id: object
    prior_session_hash: str | None


def consume_transaction(
    db: Session, state: str, cookie: str | None, now: datetime
) -> Consumed | str:
    """Mark the transaction used. Returns the facts needed after the network call, or a fixed refusal code."""
    if not state or len(state) > 128:
        return "state_unknown"
    row = db.scalar(
        select(OidcTransaction)
        .where(OidcTransaction.state_hash == identity.digest(state))
        .with_for_update()
    )
    if row is None:
        return "state_unknown"
    if not cookie or len(cookie) > 128 or not match_hash(row.binding_hash, cookie):
        return "state_binding"
    if row.consumed_at is not None:
        return "state_replayed"
    if identity.aware(row.expires_at) <= now:
        return "state_expired"
    if row.environment != settings.env:
        return "state_environment"
    verifier = row.code_verifier
    row.consumed_at, row.code_verifier = now, None
    db.flush()
    return Consumed(
        row.purpose,
        row.nonce_hash,
        verifier,
        row.enrollment_id,
        row.browser_id,
        row.prior_session_hash,
    )


# --- enrolment (operator: create and confirm; runtime: start and record) ----------------------------------


def create_enrollment(db: Session, user: User, now: datetime) -> tuple[str, OidcEnrollment]:
    if not user.is_active:
        raise Refused("user_disabled")
    code = secrets.token_urlsafe(24)
    row = OidcEnrollment(
        user_id=user.id,
        environment=settings.env,
        code_hash=identity.digest(code),
        state="open",
        created_at=now,
        expires_at=now + ENROLLMENT_LIFETIME,
    )
    db.add(row)
    db.flush()
    operator_audit(db, "oidc.enrollment_created", user, enrollment=str(row.id))
    return code, row


def start_enrollment(db: Session, code: str, now: datetime) -> OidcEnrollment | None:
    """Spend a single-use code. Anything but an open, unexpired code of this environment returns nothing."""
    if not code or len(code) > 128:
        return None
    row = db.scalar(
        select(OidcEnrollment)
        .where(OidcEnrollment.code_hash == identity.digest(code))
        .with_for_update()
    )
    if (
        row is None
        or row.state != "open"
        or row.environment != settings.env
        or identity.aware(row.expires_at) <= now
    ):
        return None
    row.state = "started"
    db.flush()
    return row


def record_pairing(db: Session, enrollment_id, who: Identity, now: datetime) -> str | None:
    """Move a started enrolment to pending with the verified pair. Returns a refusal code or None."""
    row = db.scalar(
        select(OidcEnrollment).where(OidcEnrollment.id == enrollment_id).with_for_update()
    )
    if row is None or row.state != "started" or row.environment != settings.env:
        return "enrollment_state"
    if identity.aware(row.expires_at) <= now:
        return "enrollment_expired"
    if (
        db.scalar(
            select(OidcLink.id).where(
                OidcLink.issuer == who.issuer,
                OidcLink.subject == who.subject,
                OidcLink.revoked_at.is_(None),
            )
        )
        is not None
    ):
        return "already_linked"
    row.pending_issuer, row.pending_subject, row.pending_hint = who.issuer, who.subject, who.hint
    row.recorded_at, row.state = now, "pending"
    db.flush()
    return None


def pending_pairings(db: Session) -> list[tuple[OidcEnrollment, User]]:
    return list(
        db.execute(
            select(OidcEnrollment, User)
            .join(User, User.id == OidcEnrollment.user_id)
            .where(OidcEnrollment.state == "pending")
            .order_by(OidcEnrollment.recorded_at)
        ).all()
    )


def confirm_link(db: Session, enrollment_id, replace: bool, now: datetime) -> OidcLink:
    """The one place a link is created: the operator confirms a recorded pairing for its own account."""
    row = db.scalar(
        select(OidcEnrollment).where(OidcEnrollment.id == enrollment_id).with_for_update()
    )
    if row is None or row.state != "pending":
        raise Refused("pairing_unknown")
    if row.environment != settings.env:
        raise Refused("pairing_environment")
    user = db.scalar(select(User).where(User.id == row.user_id).with_for_update())
    if user is None or not user.is_active:
        raise Refused("user_disabled")
    clash = db.scalar(
        select(OidcLink).where(
            OidcLink.issuer == row.pending_issuer,
            OidcLink.subject == row.pending_subject,
            OidcLink.revoked_at.is_(None),
        )
    )
    if clash is not None:
        raise Refused("subject_already_linked")
    existing = db.scalar(
        select(OidcLink).where(OidcLink.user_id == user.id, OidcLink.revoked_at.is_(None))
    )
    sessions = 0
    if existing is not None:
        if not replace:
            raise Refused("account_already_linked")
        existing.revoked_at = now
        db.flush()
        sessions = revoke_sessions(db, OidcSession.link_id == existing.id, now)
    link = OidcLink(
        user_id=user.id,
        issuer=row.pending_issuer,
        subject=row.pending_subject,
        created_at=now,
    )
    try:
        with db.begin_nested():
            db.add(link)
    except IntegrityError:
        raise Refused("link_conflict") from None
    row.state, row.confirmed_at = "confirmed", now
    db.flush()
    operator_audit(
        db,
        "oidc.link_confirmed",
        user,
        before={"replaced": str(existing.id) if existing else None},
        after={"link": str(link.id)},
        subject=subject_digest(link.issuer, link.subject),
        sessions_revoked=sessions,
    )
    return link


def revoke_link(db: Session, user: User, now: datetime) -> int:
    link = db.scalar(
        select(OidcLink)
        .where(OidcLink.user_id == user.id, OidcLink.revoked_at.is_(None))
        .with_for_update()
    )
    if link is None:
        raise Refused("link_unknown")
    link.revoked_at = now
    db.flush()
    revoked = revoke_sessions(db, OidcSession.link_id == link.id, now)
    operator_audit(
        db,
        "oidc.link_revoked",
        user,
        link=str(link.id),
        subject=subject_digest(link.issuer, link.subject),
        sessions_revoked=revoked,
    )
    return revoked


# --- sign-in (runtime) --------------------------------------------------------------------------------------


def decide_login(
    db: Session, who: Identity, browser_id, now: datetime
) -> tuple[User, OidcLink, OidcBrowser] | str:
    """Resolve a verified identity to a session owner, or a fixed refusal code. Never creates anything."""
    link = db.scalar(
        select(OidcLink).where(
            OidcLink.issuer == who.issuer,
            OidcLink.subject == who.subject,
            OidcLink.revoked_at.is_(None),
        )
    )
    if link is None:
        return "unlinked"
    user = db.get(User, link.user_id)
    if user is None or not user.is_active:
        return "user_disabled"
    browser = db.get(OidcBrowser, browser_id) if browser_id else None
    if browser is None or browser.state != "approved":
        return "browser_unapproved"
    if not browser_is_approved(browser, now):
        return "browser_expired"
    if browser.user_id != user.id:
        return "browser_account"
    return user, link, browser


def open_session(
    db: Session,
    user: User,
    link: OidcLink,
    browser: OidcBrowser,
    old_token: str | None,
    prior_session_hash: str | None,
    now: datetime,
    mfa: dict | None = None,
) -> str:
    """Open the session and end every older one this browser could still be holding.

    Three older sessions are revoked, all in the same transaction as the new one: the session whose cookie reached
    the callback (only when provider and Butler share a site), the session the browser held when it started the
    sign-in (the Strict cookie does not travel on the provider's redirect), and every session earlier opened from
    this approved browser. A refused or failed callback never reaches this function, so it revokes nothing.
    """
    token, _csrf, session = identity.start_session(db, user, now, old_token)
    earlier = select(OidcSession.session_id).where(OidcSession.browser_id == browser.id)
    stale = AuthSession.id.in_(earlier)
    if prior_session_hash:
        stale = stale | (AuthSession.token_hash == prior_session_hash)
    db.execute(
        update(AuthSession)
        .where(stale, AuthSession.id != session.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.add(
        OidcSession(session_id=session.id, link_id=link.id, browser_id=browser.id, created_at=now)
    )
    db.flush()
    identity.audit(
        db,
        "oidc.login",
        "success",
        user=user,
        entity=str(session.id),
        metadata={
            "subject": subject_digest(link.issuer, link.subject),
            **(mfa or {"mfa_reported": False, "acr": None, "amr": []}),
        },
    )
    return token
