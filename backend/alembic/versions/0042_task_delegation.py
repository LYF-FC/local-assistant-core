"""Spec 093: delegate an open manual task to another household member.

The assignee may now differ from the owner, but only on a household_shared task (a database check);
recipient eligibility is checked by the application.
History gains the ``delegated`` operation, and its guard also accepts the current assignee as the
actor of a completion or cancellation. The guard is otherwise 0020's own definition.

Downgrade clears cross-user assignees and relabels ``delegated`` history as ``corrected``.

Revision ID: 0042_task_delegation
Revises: 0041_recovery_observations
"""

from alembic import op

revision = "0042_task_delegation"
down_revision = "0041_recovery_observations"
branch_labels = None
depends_on = None

HISTORY_GUARD = """
CREATE OR REPLACE FUNCTION public.butler_seal_manual_task_history() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE parent public.manual_tasks;
BEGIN
  IF TG_OP='INSERT' THEN
    SELECT * INTO parent FROM public.manual_tasks WHERE id=NEW.task_id;
    IF parent.id IS NULL OR {actor} OR NEW.revision<>parent.revision
      OR NEW.created_at<>parent.updated_at
      OR ((parent.state='forgotten') IS DISTINCT FROM (NEW.snapshot IS NULL))
      OR ((NEW.operation='forgotten') IS DISTINCT FROM (parent.state='forgotten'))
      OR (NEW.revision=1 AND NEW.operation<>'created')
      OR (NEW.revision>1 AND NEW.operation='created') THEN
      RAISE EXCEPTION 'Manual task history does not match parent' USING ERRCODE='23514';
    END IF;
    IF parent.state='active' AND (
      NEW.snapshot->>'id' IS DISTINCT FROM parent.id::text
      OR (NEW.snapshot->>'revision')::integer IS DISTINCT FROM parent.revision
      OR NEW.snapshot->>'owner_id' IS DISTINCT FROM parent.owner_id::text
      OR NEW.snapshot->>'scope' IS DISTINCT FROM parent.scope_key
      OR NEW.snapshot->>'state' IS DISTINCT FROM parent.state
      OR NEW.snapshot->>'title' IS DISTINCT FROM parent.title
      OR NEW.snapshot->>'details' IS DISTINCT FROM parent.details
      OR NEW.snapshot->>'source_reference' IS DISTINCT FROM parent.source_reference
      OR NEW.snapshot->>'status' IS DISTINCT FROM parent.status
      OR NEW.snapshot->>'assignee_id' IS DISTINCT FROM parent.assignee_id::text
      OR (NEW.snapshot->>'due_at')::timestamptz IS DISTINCT FROM parent.due_at
      OR (NEW.snapshot->>'completed_at')::timestamptz IS DISTINCT FROM parent.completed_at
      OR (NEW.snapshot->>'cancelled_at')::timestamptz IS DISTINCT FROM parent.cancelled_at
      OR (NEW.snapshot->>'created_at')::timestamptz IS DISTINCT FROM parent.created_at
      OR (NEW.snapshot->>'updated_at')::timestamptz IS DISTINCT FROM parent.updated_at
      OR (NEW.operation='completed' AND parent.status<>'done')
      OR (NEW.operation='cancelled' AND parent.status<>'cancelled')
      OR (NEW.operation='reopened' AND parent.status<>'open'){extra}) THEN
      RAISE EXCEPTION 'Manual task snapshot does not match parent' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF TG_OP='UPDATE' THEN
    IF ROW(NEW.id,NEW.task_id,NEW.revision,NEW.actor_id,NEW.operation,NEW.created_at)
      IS NOT DISTINCT FROM ROW(OLD.id,OLD.task_id,OLD.revision,OLD.actor_id,OLD.operation,OLD.created_at)
      AND NEW.snapshot IS NULL AND EXISTS(SELECT 1 FROM public.manual_tasks WHERE id=OLD.task_id AND state='forgotten') THEN
      RETURN NEW;
    END IF;
  END IF;
  RAISE EXCEPTION 'Manual task history is sealed' USING ERRCODE='23514';
END; $$;
"""
OWNER_ONLY = "NEW.actor_id<>parent.owner_id"
OWNER_OR_CLOSING_ASSIGNEE = (
    "NOT (NEW.actor_id=parent.owner_id OR (NEW.operation IN ('completed','cancelled') "
    "AND NEW.actor_id IS NOT DISTINCT FROM parent.assignee_id))"
)
OPERATIONS = "'created','corrected','completed','cancelled','reopened','forgotten'"


def operation_check(values):
    op.drop_constraint("ck_manual_task_operation", "manual_task_revisions", type_="check")
    op.create_check_constraint(
        "ck_manual_task_operation", "manual_task_revisions", f"operation IN ({values})"
    )


def upgrade():
    op.drop_constraint("ck_manual_task_assignee", "manual_tasks", type_="check")
    op.create_check_constraint(
        "ck_manual_task_assignee",
        "manual_tasks",
        "assignee_id IS NULL OR assignee_id=owner_id OR scope_key='household_shared'",
    )
    operation_check(OPERATIONS + ",'delegated'")
    op.execute(
        HISTORY_GUARD.format(
            actor=OWNER_OR_CLOSING_ASSIGNEE,
            extra=" OR (NEW.operation='delegated' AND parent.status<>'open')",
        )
    )


def downgrade():
    # The seals refuse in-place rewrites, so suspend them inside this migration transaction only.
    op.execute("""
      ALTER TABLE public.manual_tasks DISABLE TRIGGER butler_manual_task_guard;
      UPDATE public.manual_tasks SET assignee_id=NULL WHERE assignee_id<>owner_id;
      ALTER TABLE public.manual_tasks ENABLE TRIGGER butler_manual_task_guard;
      ALTER TABLE public.manual_task_revisions DISABLE TRIGGER butler_manual_task_history_guard;
      UPDATE public.manual_task_revisions SET operation='corrected' WHERE operation='delegated';
      ALTER TABLE public.manual_task_revisions ENABLE TRIGGER butler_manual_task_history_guard;
    """)
    op.drop_constraint("ck_manual_task_assignee", "manual_tasks", type_="check")
    op.create_check_constraint(
        "ck_manual_task_assignee", "manual_tasks", "assignee_id IS NULL OR assignee_id=owner_id"
    )
    operation_check(OPERATIONS)
    op.execute(HISTORY_GUARD.format(actor=OWNER_ONLY, extra=""))
