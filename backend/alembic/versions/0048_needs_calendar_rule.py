"""Spec 100: let ``needs_candidate_states`` hold a choice for the calendar rule.

Only the rule constraint changes: no table, column, role or grant. Downgrade deletes the choices
stored for ``calendar_overload_day``, which the older constraint refuses.
"""

from alembic import op

revision = "0048_needs_calendar_rule"
down_revision = "0047_needs_candidate_states"
branch_labels = None
depends_on = None

BASE = """
    (rule IN ('task_due','task_overdue') AND source_type='manual_task')
    OR (rule='routine_window_ending' AND source_type='routine')
    OR (rule='document_review' AND source_type='document')
    OR (rule='filing_failed' AND source_type='filing_execution')
    OR (rule='notification_failed' AND source_type='notification_delivery')
    OR (rule='approval_pending' AND source_type='approval')"""
CALENDAR = """
    OR (rule='calendar_overload_day' AND source_type='calendar_source')"""


def _constrain(condition):
    op.execute(
        "ALTER TABLE public.needs_candidate_states DROP CONSTRAINT ck_needs_candidate_rule, "
        f"ADD CONSTRAINT ck_needs_candidate_rule CHECK ({condition})"
    )


def upgrade():
    _constrain(BASE + CALENDAR)


def downgrade():
    op.execute("DELETE FROM public.needs_candidate_states WHERE rule='calendar_overload_day'")
    _constrain(BASE)
