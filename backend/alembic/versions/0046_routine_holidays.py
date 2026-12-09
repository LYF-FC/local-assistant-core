"""Spec 097: household holiday dates for routines and the ``holiday`` receipt outcome.

``routine_holidays`` holds one row per scope and date (unique), at most 64 rows per scope, enforced
by a trigger that serializes concurrent inserts for one scope with a transaction advisory lock. The
runtime role is granted SELECT, INSERT and DELETE on that table by role configuration; it gets no
UPDATE and no TRUNCATE. Every change is also written to the audit trail by the application.

A skipped holiday is recorded as a routine receipt with outcome ``holiday`` (no task). The outcome
check widens accordingly. Downgrade restores the previous check, which the database refuses while any
``holiday`` receipt exists (receipts are sealed and cannot be deleted), then drops the holiday table
and so deletes every declared holiday.
"""

from alembic import op

revision = "0046_routine_holidays"
down_revision = "0045_capacity_observations"
branch_labels = None
depends_on = None

OUTCOME_0027 = (
    "(outcome='created' AND task_id IS NOT NULL AND due_at IS NOT NULL) "
    "OR (outcome='missed' AND task_id IS NULL AND due_at IS NOT NULL) "
    "OR (outcome='dst_gap' AND task_id IS NULL AND due_at IS NULL)"
)
OUTCOME_0046 = OUTCOME_0027 + " OR (outcome='holiday' AND task_id IS NULL)"

TABLE = """
CREATE TABLE public.routine_holidays (
  id uuid PRIMARY KEY,
  scope_key varchar(96) NOT NULL,
  holiday_date date NOT NULL,
  created_by uuid NOT NULL REFERENCES public.users (id),
  created_at timestamptz NOT NULL,
  CONSTRAINT uq_routine_holiday UNIQUE (scope_key, holiday_date),
  CONSTRAINT ck_routine_holiday_scope
    CHECK (scope_key IN ('household_shared','member_a_private','member_b_private'))
);
REVOKE ALL ON TABLE public.routine_holidays FROM PUBLIC;
CREATE FUNCTION public.butler_cap_routine_holidays() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended('routine_holidays:' || NEW.scope_key, 0));
  IF (SELECT count(*) FROM public.routine_holidays WHERE scope_key = NEW.scope_key) >= 64 THEN
    RAISE EXCEPTION 'Routine holiday limit reached' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_routine_holiday_cap BEFORE INSERT ON public.routine_holidays
  FOR EACH ROW EXECUTE FUNCTION public.butler_cap_routine_holidays();
"""


def replace_outcome(check):
    op.execute("ALTER TABLE public.routine_occurrences DROP CONSTRAINT ck_routine_outcome")
    op.execute(
        f"ALTER TABLE public.routine_occurrences ADD CONSTRAINT ck_routine_outcome CHECK ({check})"
    )


def upgrade():
    op.execute(TABLE)
    replace_outcome(OUTCOME_0046)


def downgrade():
    replace_outcome(OUTCOME_0027)
    op.execute("DROP TABLE public.routine_holidays")
    op.execute("DROP FUNCTION public.butler_cap_routine_holidays()")
