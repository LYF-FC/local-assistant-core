"""Spec 148 step B: a key on each phone, and texts that wait to be checked.

Revision ID: 0065_care_capture
Revises: 0064_care_medicine_plans

The owner approved the purpose on 31 December 2026. These tables, the rights in ``app.runtime_role`` and the route that
accepts a key are shown to the owner before a merge. The author could not run PostgreSQL: the hosted run is the first.

* ``care_capture_keys``: one key of one phone, kept as a hash. It can only be ended, never changed or revived.
* ``care_captures``: one text to check. Closing it takes the text away and is final.

Both guards hold for every role, so the right to update these columns cannot rewrite a text or bring a key back.
Downgrade refuses, changing nothing, while either table holds a row.
"""

import sqlalchemy as sa

from alembic import op

revision = "0065_care_capture"
down_revision = "0064_care_medicine_plans"
branch_labels = None
depends_on = None

KEY_GUARD = """
CREATE FUNCTION public.butler_care_capture_key_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.ended_at IS NOT NULL OR NEW.ended_at IS NULL
     OR (to_jsonb(NEW) - 'ended_at') IS DISTINCT FROM (to_jsonb(OLD) - 'ended_at') THEN
    RAISE EXCEPTION 'A capture key can only be ended once' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$
"""
TEXT_GUARD = """
CREATE FUNCTION public.butler_care_capture_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.state <> 'open' OR NEW.state = 'open'
     OR (to_jsonb(NEW) - '{text,state,closed_by,closed_at}'::text[])
        IS DISTINCT FROM (to_jsonb(OLD) - '{text,state,closed_by,closed_at}'::text[]) THEN
    RAISE EXCEPTION 'A captured text can only be closed once' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$
"""
REFUSE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.care_capture_keys)
     OR EXISTS (SELECT 1 FROM public.care_captures) THEN
    RAISE EXCEPTION 'Refusing to downgrade: capture keys or captured texts exist'
      USING ERRCODE = '23514',
            HINT = 'Remove them only through separately authorized database access, then downgrade again.';
  END IF;
END
$$
"""


def upgrade():
    uid, ts = sa.Uuid(as_uuid=True), sa.DateTime(timezone=True)
    op.create_table(
        "care_capture_keys",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("key_id", uid, primary_key=True),
        sa.Column("parent_id", uid, nullable=False),
        sa.Column("label", sa.String(40), nullable=False),
        sa.Column("secret_sha256", sa.CHAR(64), nullable=False),
        sa.Column("stamp", sa.CHAR(64), nullable=False),
        sa.Column("created_at", ts, nullable=False),
        sa.Column("ended_at", ts, nullable=True),
        sa.ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_capture_key_member",
        ),
        sa.UniqueConstraint("secret_sha256", name="uq_care_capture_key_secret"),
        sa.CheckConstraint("length(secret_sha256)=64", name="ck_care_capture_key_secret"),
        sa.CheckConstraint("length(stamp)=64", name="ck_care_capture_key_stamp"),
        sa.CheckConstraint("length(label) BETWEEN 1 AND 40", name="ck_care_capture_key_label"),
    )
    op.create_table(
        "care_captures",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("capture_id", uid, primary_key=True),
        sa.Column("key_id", uid, nullable=False),
        sa.Column("said_at", ts, nullable=False),
        sa.Column("text", sa.String(1000), nullable=True),
        sa.Column("state", sa.String(9), nullable=False),
        sa.Column("closed_by", uid, nullable=True),
        sa.Column("closed_at", ts, nullable=True),
        sa.ForeignKeyConstraint(
            ["journal_id", "key_id"],
            ["care_capture_keys.journal_id", "care_capture_keys.key_id"],
            name="fk_care_capture_key",
        ),
        sa.ForeignKeyConstraint(
            ["journal_id", "closed_by"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_capture_closer",
        ),
        sa.CheckConstraint(
            "state IN ('open','saved','discarded','expired')", name="ck_care_capture_state"
        ),
        sa.CheckConstraint(
            "(state='open' AND text IS NOT NULL AND closed_at IS NULL AND closed_by IS NULL) "
            "OR (state<>'open' AND text IS NULL AND closed_at IS NOT NULL)",
            name="ck_care_capture_closed",
        ),
    )
    op.create_index("ix_care_capture_said", "care_captures", ["journal_id", "said_at"])
    op.execute(KEY_GUARD)
    op.execute(TEXT_GUARD)
    op.execute(
        "CREATE TRIGGER butler_care_capture_key_guard BEFORE UPDATE ON public.care_capture_keys "
        "FOR EACH ROW EXECUTE FUNCTION public.butler_care_capture_key_guard()"
    )
    op.execute(
        "CREATE TRIGGER butler_care_capture_guard BEFORE UPDATE ON public.care_captures "
        "FOR EACH ROW EXECUTE FUNCTION public.butler_care_capture_guard()"
    )


def downgrade():
    op.execute(REFUSE)
    op.drop_table("care_captures")
    op.drop_table("care_capture_keys")
    op.execute("DROP FUNCTION public.butler_care_capture_guard()")
    op.execute("DROP FUNCTION public.butler_care_capture_key_guard()")
