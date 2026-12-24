"""Trusted local administration of OIDC links and approved browsers (spec 122, provisional number).

No public endpoint. Run it on the privileged table-owning connection, as `app.manage`: the restricted runtime
role has no privilege to create a link or approve a browser. `family_alpha` additionally needs the exact
`--database` and the owner connection. Nothing here prints a token, a secret or a session value; the single-use
enrolment code is shown once, because the person must be given it.
"""

import argparse
import sys
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import identity, oidc_pairing
from app.config import settings
from app.db import SessionLocal
from app.manage import require_owner_connection
from app.models import OidcBrowser, User

ACTIONS = (
    "enroll",
    "pairings",
    "confirm-link",
    "revoke-link",
    "browsers",
    "approve-browser",
    "revoke-browser",
    "clear-pending",
)


def account(db: Session, slug: str) -> User:
    user = db.scalar(select(User).where(User.slug == slug).with_for_update())
    if user is None:
        raise oidc_pairing.Refused("user_unknown")
    return user


def run(db: Session, args: argparse.Namespace, out) -> None:
    now = identity.now_utc()
    if args.action == "enroll":
        code, row = oidc_pairing.create_enrollment(db, account(db, args.slug), now)
        out(f"enrollment {row.id} expires {row.expires_at:%Y-%m-%d %H:%M} UTC")
        out(f"code {code}")
    elif args.action == "pairings":
        for row, user in oidc_pairing.pending_pairings(db):
            out(
                f"enrollment {row.id} account {user.slug} hint {row.pending_hint or '-'} "
                f"issuer {row.pending_issuer} subject-digest "
                f"{oidc_pairing.subject_digest(row.pending_issuer, row.pending_subject)}"
            )
    elif args.action == "confirm-link":
        link = oidc_pairing.confirm_link(db, UUID(args.enrollment), args.replace, now)
        out(f"link {link.id} confirmed")
    elif args.action == "revoke-link":
        count = oidc_pairing.revoke_link(db, account(db, args.slug), now)
        out(f"link revoked; {count} sessions revoked")
    elif args.action == "browsers":
        for row in db.scalars(select(OidcBrowser).order_by(OidcBrowser.created_at)):
            owner = db.get(User, row.user_id) if row.user_id else None
            expires = oidc_pairing.browser_expires_at(row)
            out(
                f"browser {row.id} {oidc_pairing.browser_status(row, now)} code {row.pairing_code} "
                f"account {owner.slug if owner else '-'} label {row.label or '-'} "
                f"expires {expires.date().isoformat() if expires else '-'}"
            )
    elif args.action == "approve-browser":
        row = oidc_pairing.approve_browser(
            db, args.code, account(db, args.slug), args.label or "", now
        )
        out(f"browser {row.id} approved")
    elif args.action == "clear-pending":
        out(f"{oidc_pairing.clear_pending(db, now)} pending requests cleared")
    else:
        count = oidc_pairing.revoke_browser(db, UUID(args.id), now)
        out(f"browser revoked; {count} sessions revoked")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--environment", required=True, choices=["development", "test", "family_alpha"])
    p.add_argument("action", choices=ACTIONS)
    p.add_argument("--database", help="family_alpha only: the exact dedicated database name")
    p.add_argument("--slug")
    p.add_argument("--enrollment")
    p.add_argument("--replace", action="store_true")
    p.add_argument("--code")
    p.add_argument("--label")
    p.add_argument("--id")
    return p


REQUIRED = {
    "enroll": ("slug",),
    "confirm-link": ("enrollment",),
    "revoke-link": ("slug",),
    "approve-browser": ("code", "slug", "label"),
    "revoke-browser": ("id",),
}


def main(argv: list[str] | None = None, out=print) -> int:
    p = parser()
    args = p.parse_args(argv)
    if settings.env != args.environment:
        p.error("Environment does not match the configured target")
    for name in REQUIRED.get(args.action, ()):
        if not getattr(args, name):
            p.error(f"--{name} is required")
    for name in ("enrollment", "id"):
        value = getattr(args, name)
        if value:
            try:
                UUID(value)
            except ValueError:
                p.error(f"--{name} must be an identifier")
    family = args.environment == "family_alpha"
    if family:
        if args.database != settings.postgres_db:
            p.error("family_alpha requires --database equal to the configured database")
        with SessionLocal() as db:  # refuse before anything is read
            require_owner_connection(db, args.database)
    elif args.database is not None:
        p.error("--database applies to family_alpha only")
    try:
        with SessionLocal.begin() as db:
            if family:
                require_owner_connection(db, args.database)
            run(db, args, out)
    except oidc_pairing.Refused as error:
        out(f"refused: {error.reason}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
