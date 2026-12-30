"""Spec 140: medicine and vitamin plans, and reminders the parents cleared.

Revision ID: 0064_care_medicine_plans
Revises: 0063_care_food_decisions

Two append-only tables. The owner approved them, with SELECT and INSERT for the runtime role, on 29 December 2026.
What is due is worked out on every read and stored nowhere; a dose stays an ordinary journal entry. The author could
not run PostgreSQL: the hosted run is the first execution. The runtime grants are in ``app.runtime_role``.

* ``care_medicine_plans``: one version of a plan. The primary key refuses a second row for the same version; the
  journal lock hands the versions out in order.
* ``care_reminder_marks``: one "cleared" or "restored" of one reminder. It never says that a dose was given.

Downgrade refuses, changing nothing, while either table holds a row.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0064_care_medicine_plans"
down_revision = "0063_care_food_decisions"
branch_labels = None
depends_on = None

REFUSE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.care_medicine_plans)
     OR EXISTS (SELECT 1 FROM public.care_reminder_marks) THEN
    RAISE EXCEPTION 'Refusing to downgrade: medicine plans or reminder marks exist'
      USING ERRCODE = '23514',
            HINT = 'They are append-only. Remove them only through separately authorized '
                   'database access, then downgrade again.';
  END IF;
END
$$
"""


def upgrade():
    uid, ts = sa.Uuid(as_uuid=True), sa.DateTime(timezone=True)
    op.create_table(
        "care_medicine_plans",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("plan_id", uid, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("state", sa.String(8), nullable=False),
        sa.Column("content", JSONB, nullable=False),
        sa.Column("parent_id", uid, nullable=False),
        sa.Column("written_at", ts, nullable=False),
        sa.ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_plan_member",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_care_plan_revision"),
        sa.CheckConstraint("state IN ('active','stopped')", name="ck_care_plan_state"),
    )
    op.create_table(
        "care_reminder_marks",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("number", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("subject", sa.String(8), nullable=False),
        sa.Column("subject_id", uid, nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("slot", sa.String(5), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("parent_id", uid, nullable=False),
        sa.Column("marked_at", ts, nullable=False),
        sa.ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_mark_member",
        ),
        sa.CheckConstraint("number >= 1", name="ck_care_mark_number"),
        sa.CheckConstraint("subject IN ('plan','vaccine')", name="ck_care_mark_subject"),
        sa.CheckConstraint("action IN ('cleared','restored')", name="ck_care_mark_action"),
        sa.CheckConstraint("length(slot) IN (3,5)", name="ck_care_mark_slot"),
    )
    op.create_index("ix_care_mark_day", "care_reminder_marks", ["journal_id", "day"])


def downgrade():
    op.execute(REFUSE)
    op.drop_table("care_reminder_marks")
    op.drop_table("care_medicine_plans")
