"""Spec 099: one viewer's confirm, dismiss or snooze choice for a needs candidate.

``needs_candidate_states`` holds identifiers and a choice only: no title, text or other record
content. One row per viewer, scope, rule and source record. The runtime role is granted SELECT,
INSERT and UPDATE on it by role configuration; it gets no DELETE and no TRUNCATE. Downgrade drops
the table and so forgets every choice.
"""

from alembic import op

revision = "0047_needs_candidate_states"
down_revision = "0046_routine_holidays"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.needs_candidate_states (
  id uuid PRIMARY KEY,
  owner_id uuid NOT NULL REFERENCES public.users (id),
  scope_key varchar(96) NOT NULL,
  rule varchar(32) NOT NULL,
  source_type varchar(32) NOT NULL,
  source_id uuid NOT NULL,
  state varchar(16),
  snoozed_until timestamptz,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  CONSTRAINT uq_needs_candidate_state
    UNIQUE (owner_id, scope_key, rule, source_type, source_id),
  CONSTRAINT ck_needs_candidate_scope
    CHECK (scope_key IN ('household_shared','member_a_private','member_b_private')),
  CONSTRAINT ck_needs_candidate_rule CHECK (
    (rule IN ('task_due','task_overdue') AND source_type='manual_task')
    OR (rule='routine_window_ending' AND source_type='routine')
    OR (rule='document_review' AND source_type='document')
    OR (rule='filing_failed' AND source_type='filing_execution')
    OR (rule='notification_failed' AND source_type='notification_delivery')
    OR (rule='approval_pending' AND source_type='approval')),
  CONSTRAINT ck_needs_candidate_choice CHECK (
    (state IS NOT NULL AND state IN ('confirmed','dismissed') AND snoozed_until IS NULL)
    OR (state IS NULL AND snoozed_until IS NOT NULL))
);
REVOKE ALL ON TABLE public.needs_candidate_states FROM PUBLIC;
"""


def upgrade():
    op.execute(TABLE)


def downgrade():
    op.execute("DROP TABLE public.needs_candidate_states")
