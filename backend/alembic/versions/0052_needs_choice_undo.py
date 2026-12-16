"""Spec 111: let ``needs_candidate_states`` hold a neutral row after an undo.

Only the choice constraint changes: it also permits ``state IS NULL AND snoozed_until IS NULL``.
No table, column, role or grant changes, and no row is deleted. Downgrade refuses, changing
nothing, while a neutral row exists, because the earlier constraint cannot hold it and a choice
must not be lost silently. Audit events are never touched.
"""

from alembic import op

revision = "0052_needs_choice_undo"
down_revision = "0051_asset_version_catalogue"
branch_labels = None
depends_on = None

OLD = """
    (state IS NOT NULL AND state IN ('confirmed','dismissed') AND snoozed_until IS NULL)
    OR (state IS NULL AND snoozed_until IS NOT NULL)"""
NEUTRAL = """
    OR (state IS NULL AND snoozed_until IS NULL)"""


def _constrain(condition):
    op.execute(
        "ALTER TABLE public.needs_candidate_states DROP CONSTRAINT ck_needs_candidate_choice, "
        f"ADD CONSTRAINT ck_needs_candidate_choice CHECK ({condition})"
    )


def upgrade():
    _constrain(OLD + NEUTRAL)


def downgrade():
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1 FROM public.needs_candidate_states
            WHERE state IS NULL AND snoozed_until IS NULL
          ) THEN
            RAISE EXCEPTION 'Refusing to downgrade: undone briefing choices exist'
              USING HINT = 'Record a new choice on those rows or remove them with '
                           'separately authorized database access, then downgrade again.';
          END IF;
        END
        $$
        """
    )
    _constrain(OLD)
