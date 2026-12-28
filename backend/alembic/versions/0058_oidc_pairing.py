"""Spec 122: OIDC account links, pairing requests, approved browsers and transactions.

Revision ID: 0058_oidc_pairing
Revises: 0057_care_journal

Placed after migration 0057 (Spec 121, merged). The owner approved the design and the grants with conditions on
25 December 2026 (not a final approval); the exact text below, including the two closures described next, is
reviewed with the final head. See spec.md, "Database change". Do not apply to a non-disposable database before
the owner approves that exact head.

Two integrity closures were added when the revision was placed after 0057. (a) An enrollment becomes
``confirmed`` only with a confirmation time and the active link for the same account, issuer and subject, so the
restricted runtime role, which can write ``state`` but cannot write ``confirmed_at`` or insert a link, can no longer
confirm a pairing. (b) A session label is refused unless its link is not revoked, its browser is approved and
unexpired, and the link, the browser and the session belong to one account and the session is not revoked; the
check takes share locks so a concurrent revocation cannot leave a live session behind; a label can never be changed.

Five tables: ``oidc_links`` (issuer and subject linked to one existing account, written only by the privileged
connection), ``oidc_enrollments`` (single-use link requests), ``oidc_browsers`` (device cookie hashes, pending until
approved), ``oidc_transactions`` (one authorization request each) and ``oidc_sessions`` (labels an ordinary session
with its link and browser). None holds a token, password, client secret or provider payload.

Seals (PostgreSQL triggers): links, enrollments and browsers can never be deleted or truncated; a link's identity is
immutable and it can only be revoked, once; enrollment and browser state changes follow a closed set of transitions;
a browser can only be inserted as pending; a transaction can only be consumed once and its verifier only cleared.

Expiry (owner decision O7): an approved browser is valid for 180 days after ``last_signin_at``, which the approval
sets to its own time and each successful sign-in moves forward. The browser trigger refuses to renew a browser
that has already expired, to move the time backwards or more than five minutes ahead, and to change it on
revocation. A trigger on ``oidc_sessions`` refuses to label a session for a browser that is not approved or has
expired, so the database holds the limit even if the application does not. Expired is not a stored state: an
expired browser is approved again by a fresh pending request, never by editing the old row.

Downgrade refuses, changing nothing, while any link, any pending or confirmed pairing, any approved or revoked
browser or any ``oidc_sessions`` row exists (live identity data is never discarded). Otherwise it drops the tables
and trigger functions. Turning the feature flag off is the operational rollback and needs no migration change.
"""

import sqlalchemy as sa

from alembic import op

revision = "0058_oidc_pairing"
down_revision = "0057_care_journal"
branch_labels = None
depends_on = None

SEAL = r"""
CREATE OR REPLACE FUNCTION public.butler_seal_oidc_link() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'OIDC links are sealed' USING ERRCODE = '23514';
  END IF;
  IF NEW.id <> OLD.id OR NEW.user_id <> OLD.user_id OR NEW.issuer <> OLD.issuer
     OR NEW.subject <> OLD.subject OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'OIDC link identity is immutable' USING ERRCODE = '23514';
  END IF;
  IF OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL THEN
    RAISE EXCEPTION 'An OIDC link can only be revoked, once' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_oidc_link BEFORE UPDATE OR DELETE ON public.oidc_links
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_oidc_link();
CREATE TRIGGER butler_seal_oidc_link_truncate BEFORE TRUNCATE ON public.oidc_links
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_seal_oidc_link();

CREATE OR REPLACE FUNCTION public.butler_seal_oidc_enrollment() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'OIDC enrollments are sealed' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'open' OR NEW.confirmed_at IS NOT NULL THEN
      RAISE EXCEPTION 'An OIDC enrollment starts open' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.id <> OLD.id OR NEW.user_id <> OLD.user_id OR NEW.environment <> OLD.environment
     OR NEW.code_hash <> OLD.code_hash OR NEW.created_at <> OLD.created_at
     OR NEW.expires_at <> OLD.expires_at THEN
    RAISE EXCEPTION 'OIDC enrollment identity is immutable' USING ERRCODE = '23514';
  END IF;
  IF NOT (
       (OLD.state = 'open' AND NEW.state IN ('started','cancelled'))
    OR (OLD.state = 'started' AND NEW.state IN ('pending','cancelled'))
    OR (OLD.state = 'pending' AND NEW.state IN ('confirmed','cancelled'))) THEN
    RAISE EXCEPTION 'OIDC enrollment transition refused' USING ERRCODE = '23514';
  END IF;
  IF OLD.state IN ('pending') AND (
       NEW.pending_issuer IS DISTINCT FROM OLD.pending_issuer
    OR NEW.pending_subject IS DISTINCT FROM OLD.pending_subject
    OR NEW.pending_hint IS DISTINCT FROM OLD.pending_hint
    OR NEW.recorded_at IS DISTINCT FROM OLD.recorded_at) THEN
    RAISE EXCEPTION 'A recorded pairing is immutable' USING ERRCODE = '23514';
  END IF;
  -- Confirmation belongs to the local operator: it needs a confirmation time (a column the restricted runtime
  -- role has no privilege to write) and the active link for exactly this account, issuer and subject, which
  -- only the operator connection can insert. Either condition alone refuses the runtime role.
  IF NEW.state = 'confirmed' THEN
    IF NEW.confirmed_at IS NULL OR NOT EXISTS (
         SELECT 1 FROM public.oidc_links l
         WHERE l.user_id = NEW.user_id AND l.issuer = NEW.pending_issuer
           AND l.subject = NEW.pending_subject AND l.revoked_at IS NULL) THEN
      RAISE EXCEPTION 'An OIDC pairing is confirmed only together with its link' USING ERRCODE = '23514';
    END IF;
  ELSIF NEW.confirmed_at IS NOT NULL THEN
    RAISE EXCEPTION 'Only a confirmed OIDC pairing has a confirmation time' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_oidc_enrollment BEFORE INSERT OR UPDATE OR DELETE ON public.oidc_enrollments
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_oidc_enrollment();
CREATE TRIGGER butler_seal_oidc_enrollment_truncate BEFORE TRUNCATE ON public.oidc_enrollments
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_seal_oidc_enrollment();

CREATE OR REPLACE FUNCTION public.butler_seal_oidc_browser() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'OIDC browsers are sealed' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'pending' OR NEW.user_id IS NOT NULL THEN
      RAISE EXCEPTION 'An OIDC browser starts pending, without an account' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.id <> OLD.id OR NEW.cookie_hash <> OLD.cookie_hash OR NEW.pairing_code <> OLD.pairing_code
     OR NEW.created_at <> OLD.created_at OR NEW.expires_at <> OLD.expires_at THEN
    RAISE EXCEPTION 'OIDC browser identity is immutable' USING ERRCODE = '23514';
  END IF;
  IF NOT (
       (OLD.state = 'pending' AND NEW.state IN ('approved','revoked'))
    OR (OLD.state = 'approved' AND NEW.state IN ('approved','revoked'))) THEN
    RAISE EXCEPTION 'OIDC browser transition refused' USING ERRCODE = '23514';
  END IF;
  IF OLD.state = 'pending' AND NEW.state = 'approved'
     AND NEW.last_signin_at IS DISTINCT FROM NEW.approved_at THEN
    RAISE EXCEPTION 'An approval starts the sign-in clock at its own time' USING ERRCODE = '23514';
  END IF;
  IF NEW.state = 'revoked' AND NEW.last_signin_at IS DISTINCT FROM OLD.last_signin_at THEN
    RAISE EXCEPTION 'A revocation keeps the last sign-in' USING ERRCODE = '23514';
  END IF;
  IF OLD.state = 'approved' AND NEW.state = 'approved' AND (
       NEW.last_signin_at < OLD.last_signin_at
    OR NEW.last_signin_at > pg_catalog.now() + interval '5 minutes'
    OR OLD.last_signin_at + interval '180 days' <= pg_catalog.now()) THEN
    RAISE EXCEPTION 'An OIDC browser is renewed only forward, and only before it expires'
      USING ERRCODE = '23514';
  END IF;
  IF OLD.state = 'approved' AND (
       NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.label IS DISTINCT FROM OLD.label
    OR NEW.approved_at IS DISTINCT FROM OLD.approved_at) THEN
    RAISE EXCEPTION 'An approved OIDC browser keeps its account and label' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_oidc_browser BEFORE INSERT OR UPDATE OR DELETE ON public.oidc_browsers
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_oidc_browser();
CREATE TRIGGER butler_seal_oidc_browser_truncate BEFORE TRUNCATE ON public.oidc_browsers
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_seal_oidc_browser();

CREATE OR REPLACE FUNCTION public.butler_seal_oidc_transaction() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF NEW.id <> OLD.id OR NEW.state_hash <> OLD.state_hash OR NEW.nonce_hash <> OLD.nonce_hash
     OR NEW.binding_hash <> OLD.binding_hash OR NEW.purpose <> OLD.purpose
     OR NEW.environment <> OLD.environment OR NEW.enrollment_id IS DISTINCT FROM OLD.enrollment_id
     OR NEW.browser_id IS DISTINCT FROM OLD.browser_id
     OR NEW.prior_session_hash IS DISTINCT FROM OLD.prior_session_hash OR NEW.created_at <> OLD.created_at
     OR NEW.expires_at <> OLD.expires_at THEN
    RAISE EXCEPTION 'OIDC transaction identity is immutable' USING ERRCODE = '23514';
  END IF;
  IF OLD.consumed_at IS NOT NULL OR NEW.consumed_at IS NULL OR NEW.code_verifier IS NOT NULL THEN
    RAISE EXCEPTION 'An OIDC transaction is consumed once and its verifier cleared' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_oidc_transaction BEFORE UPDATE ON public.oidc_transactions
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_oidc_transaction();

-- SECURITY DEFINER only so that the check can take a share lock on the link and browser rows, which the
-- restricted runtime role has no privilege to lock. The lock makes a concurrent revocation (an update of
-- that row) wait until this insert has committed, so the revoking transaction then sees and revokes the new
-- session; and once a revocation has committed the re-check below no longer finds the row. The search path
-- holds only pg_catalog and every name is schema-qualified.
CREATE OR REPLACE FUNCTION public.butler_seal_oidc_session() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
  browser_user uuid;
  link_user uuid;
  session_user_id uuid;
  session_revoked timestamptz;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.session_id <> OLD.session_id OR NEW.link_id <> OLD.link_id
       OR NEW.browser_id <> OLD.browser_id OR NEW.created_at <> OLD.created_at THEN
      RAISE EXCEPTION 'An OIDC session label is immutable' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  SELECT b.user_id INTO browser_user FROM public.oidc_browsers b
    WHERE b.id = NEW.browser_id AND b.state = 'approved'
      AND b.last_signin_at + interval '180 days' > pg_catalog.now()
    FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'A session needs an approved browser that has not expired' USING ERRCODE = '23514';
  END IF;
  SELECT l.user_id INTO link_user FROM public.oidc_links l
    WHERE l.id = NEW.link_id AND l.revoked_at IS NULL
    FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'A session needs a link that has not been revoked' USING ERRCODE = '23514';
  END IF;
  SELECT s.user_id, s.revoked_at INTO session_user_id, session_revoked FROM public.auth_sessions s
    WHERE s.id = NEW.session_id;
  IF NOT FOUND OR browser_user IS DISTINCT FROM link_user OR session_user_id IS DISTINCT FROM link_user THEN
    RAISE EXCEPTION 'A session, its link and its browser must belong to one account' USING ERRCODE = '23514';
  END IF;
  IF session_revoked IS NOT NULL THEN
    RAISE EXCEPTION 'A revoked session cannot be labelled' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_oidc_session BEFORE INSERT OR UPDATE ON public.oidc_sessions
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_oidc_session();
"""

REFUSE = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.oidc_links)
    OR EXISTS (SELECT 1 FROM public.oidc_enrollments WHERE state IN ('pending','confirmed'))
    OR EXISTS (SELECT 1 FROM public.oidc_browsers WHERE state <> 'pending')
    OR EXISTS (SELECT 1 FROM public.oidc_sessions) THEN
    RAISE EXCEPTION 'Refusing to downgrade: OIDC links, pairings, approved browsers or sessions exist'
      USING ERRCODE = '23514',
            HINT = 'Links and approvals are identity records and are never removed to bypass this guard. Turn the feature off instead.';
  END IF;
END $$;
"""


def uuid_pk():
    return sa.Column("id", sa.Uuid(), primary_key=True)


def upgrade():
    op.create_table(
        "oidc_links",
        uuid_pk(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("issuer", sa.String(512), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    for name, columns in (
        ("uq_oidc_link_subject", ["issuer", "subject"]),
        ("uq_oidc_link_user", ["user_id"]),
    ):
        op.create_index(
            name,
            "oidc_links",
            columns,
            unique=True,
            postgresql_where=sa.text("revoked_at IS NULL"),
        )
    op.create_table(
        "oidc_enrollments",
        uuid_pk(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("environment", sa.String(32), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("pending_issuer", sa.String(512), nullable=True),
        sa.Column("pending_subject", sa.String(255), nullable=True),
        sa.Column("pending_hint", sa.String(64), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("code_hash"),
        sa.CheckConstraint(
            "state IN ('open','started','pending','confirmed','cancelled')",
            name="ck_oidc_enrollment_state",
        ),
        sa.CheckConstraint(
            "(state IN ('pending','confirmed') AND pending_issuer IS NOT NULL AND pending_subject IS NOT NULL AND recorded_at IS NOT NULL) OR (state NOT IN ('pending','confirmed') AND pending_issuer IS NULL AND pending_subject IS NULL AND pending_hint IS NULL AND recorded_at IS NULL) OR state = 'cancelled'",
            name="ck_oidc_enrollment_pending",
        ),
        sa.CheckConstraint("length(code_hash) = 64", name="ck_oidc_enrollment_code"),
    )
    op.create_index("ix_oidc_enrollments_user_id", "oidc_enrollments", ["user_id"])
    op.create_table(
        "oidc_browsers",
        uuid_pk(),
        sa.Column("cookie_hash", sa.String(64), nullable=False),
        sa.Column("pairing_code", sa.String(12), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("label", sa.String(64), nullable=True),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_signin_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("cookie_hash"),
        sa.UniqueConstraint("pairing_code"),
        sa.CheckConstraint(
            "state IN ('pending','approved','revoked')", name="ck_oidc_browser_state"
        ),
        sa.CheckConstraint(
            "(state = 'pending' AND user_id IS NULL AND approved_at IS NULL AND revoked_at IS NULL AND label IS NULL AND last_signin_at IS NULL) OR (state = 'approved' AND user_id IS NOT NULL AND approved_at IS NOT NULL AND revoked_at IS NULL AND label IS NOT NULL AND last_signin_at IS NOT NULL AND last_signin_at >= approved_at) OR (state = 'revoked' AND revoked_at IS NOT NULL)",
            name="ck_oidc_browser_shape",
        ),
    )
    op.create_index("ix_oidc_browsers_user_id", "oidc_browsers", ["user_id"])
    op.create_table(
        "oidc_transactions",
        uuid_pk(),
        sa.Column("state_hash", sa.String(64), nullable=False),
        sa.Column("nonce_hash", sa.String(64), nullable=False),
        sa.Column("binding_hash", sa.String(64), nullable=False),
        sa.Column("code_verifier", sa.String(128), nullable=True),
        sa.Column("purpose", sa.String(8), nullable=False),
        sa.Column("environment", sa.String(32), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), sa.ForeignKey("oidc_enrollments.id"), nullable=True),
        sa.Column("browser_id", sa.Uuid(), sa.ForeignKey("oidc_browsers.id"), nullable=True),
        sa.Column("prior_session_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("state_hash"),
        sa.CheckConstraint("purpose IN ('login','enroll')", name="ck_oidc_transaction_purpose"),
        sa.CheckConstraint(
            "(purpose = 'login' AND browser_id IS NOT NULL AND enrollment_id IS NULL) OR (purpose = 'enroll' AND enrollment_id IS NOT NULL AND browser_id IS NULL)",
            name="ck_oidc_transaction_shape",
        ),
    )
    op.create_table(
        "oidc_sessions",
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("auth_sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("link_id", sa.Uuid(), sa.ForeignKey("oidc_links.id"), nullable=False),
        sa.Column("browser_id", sa.Uuid(), sa.ForeignKey("oidc_browsers.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_oidc_sessions_link_id", "oidc_sessions", ["link_id"])
    op.create_index("ix_oidc_sessions_browser_id", "oidc_sessions", ["browser_id"])
    for table in (
        "oidc_links",
        "oidc_enrollments",
        "oidc_browsers",
        "oidc_transactions",
        "oidc_sessions",
    ):
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC")
    op.execute(SEAL)


def downgrade():
    op.execute(REFUSE)
    op.drop_table("oidc_sessions")
    op.drop_table("oidc_transactions")
    op.drop_table("oidc_browsers")
    op.drop_table("oidc_enrollments")
    op.drop_table("oidc_links")
    for function in ("link", "enrollment", "browser", "transaction", "session"):
        op.execute(f"DROP FUNCTION public.butler_seal_oidc_{function}()")
