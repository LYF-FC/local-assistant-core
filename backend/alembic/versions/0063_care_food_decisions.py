"""Spec 134 slice B: the parents' decisions about foods in the childcare journal.

Revision ID: 0063_care_food_decisions
Revises: 0058_oidc_pairing

One append-only table. The owner approved the design (one table, SELECT and INSERT for the runtime role) on
29 December 2026. The numbers 0059 to 0062 are claimed by the document work and are not on main; whichever
change merges second follows the other. The author could not run PostgreSQL: the hosted run is the first execution.

The number is the order of the decisions in a journal; the journal lock hands it out and the primary key refuses
a second use. The compared form of a food is not stored: it is worked out from its name, so a better comparison
also applies to earlier decisions. The runtime grant is in ``app.runtime_role``.

Downgrade refuses, changing nothing, while a decision exists.
"""

import sqlalchemy as sa

from alembic import op

revision = "0063_care_food_decisions"
down_revision = "0058_oidc_pairing"
branch_labels = None
depends_on = None

REFUSE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.care_food_decisions) THEN
    RAISE EXCEPTION 'Refusing to downgrade: food decisions exist'
      USING ERRCODE = '23514',
            HINT = 'Decisions are append-only. Remove them only through separately authorized '
                   'database access, then downgrade again.';
  END IF;
END
$$
"""


def upgrade():
    uid = sa.Uuid(as_uuid=True)
    op.create_table(
        "care_food_decisions",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("number", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("food_name", sa.String(64), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("parent_id", uid, nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symptom_entry_id", uid),
        sa.ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_food_member",
        ),
        sa.ForeignKeyConstraint(
            ["journal_id", "symptom_entry_id"],
            ["care_entries.journal_id", "care_entries.entry_id"],
            name="fk_care_food_symptom",
        ),
        sa.CheckConstraint("number >= 1", name="ck_care_food_number"),
        sa.CheckConstraint("length(food_name) BETWEEN 1 AND 64", name="ck_care_food_name"),
        sa.CheckConstraint(
            "action IN ('paused','resumed','excluded','brought_back')", name="ck_care_food_action"
        ),
    )


def downgrade():
    op.execute(REFUSE)
    op.drop_table("care_food_decisions")
