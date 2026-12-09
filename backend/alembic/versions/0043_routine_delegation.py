"""Spec 094: a routine may name another household member as the assignee of its future tasks.

Recipient eligibility is checked by the application, as for 0042's task assignee. The database
also refuses a delegate on anything but a shared, non-forgotten routine, treats a delegate change
as a counted change (so it always carries its own revision and history row) and requires each
history snapshot to carry the parent's delegate.

Downgrade restores 0027's seals and drops the column. Tasks already generated keep their assignee
until 0042 is downgraded.

Revision ID: 0043_routine_delegation
Revises: 0042_task_delegation
"""

import sqlalchemy as sa

from alembic import op

revision = "0043_routine_delegation"
down_revision = "0042_task_delegation"
branch_labels = None
depends_on = None

ROUTINE_SEAL = """
CREATE OR REPLACE FUNCTION public.butler_seal_routine() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE due timestamptz;
BEGIN
 IF TG_OP IN ('DELETE','TRUNCATE') THEN RAISE EXCEPTION 'Routine deletion is sealed' USING ERRCODE='23514'; END IF;
 IF NEW.state<>'forgotten' THEN
  IF jsonb_typeof(NEW.data) IS DISTINCT FROM 'object' OR jsonb_typeof(NEW.data->'plan') IS DISTINCT FROM 'array'
    OR jsonb_array_length(NEW.data->'plan') NOT BETWEEN 1 AND 366 OR NEW.position>jsonb_array_length(NEW.data->'plan')
    OR octet_length(NEW.data::text)>65000 OR NEW.data->'values'->>'scope' IS DISTINCT FROM NEW.scope_key THEN
   RAISE EXCEPTION 'Invalid routine plan' USING ERRCODE='23514'; END IF;
  SELECT (item->>'due_at')::timestamptz INTO due FROM jsonb_array_elements(NEW.data->'plan') WITH ORDINALITY p(item,n)
    WHERE n>NEW.position AND item->>'due_at' IS NOT NULL ORDER BY n LIMIT 1;
  IF (NEW.state='active' AND NEW.next_at IS DISTINCT FROM due) OR (NEW.state='finished' AND due IS NOT NULL) THEN
   RAISE EXCEPTION 'Routine cursor differs from plan' USING ERRCODE='23514'; END IF;
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.revision<>1 OR NEW.changes<>0 OR NEW.position<>0 OR NEW.state<>'active'
    OR NEW.created_at<>NEW.updated_at OR NEW.next_at<=NEW.created_at THEN
   RAISE EXCEPTION 'Routine must start with explicit future intent' USING ERRCODE='23514'; END IF;
 ELSE
  IF ROW(NEW.id,NEW.owner_id,NEW.scope_key,NEW.created_at) IS DISTINCT FROM ROW(OLD.id,OLD.owner_id,OLD.scope_key,OLD.created_at)
    OR OLD.state='forgotten' OR NEW.revision<>OLD.revision+1 OR NEW.updated_at<OLD.updated_at
    OR NEW.changes NOT IN (OLD.changes,OLD.changes+1)
    OR (NEW.data IS DISTINCT FROM OLD.data AND NEW.changes<>OLD.changes+1)
    OR (NEW.changes=OLD.changes AND NEW.position<OLD.position)
    OR (NEW.changes=OLD.changes AND OLD.state<>'active')
    OR (NEW.changes=OLD.changes AND NEW.state NOT IN ('active','finished','blocked')) THEN
   RAISE EXCEPTION 'Routine identity or progression is sealed' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END; $$;
"""
HISTORY_SEAL = """
CREATE OR REPLACE FUNCTION public.butler_seal_routine_history() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE parent public.routines;
BEGIN
 IF TG_OP='INSERT' THEN
  SELECT * INTO parent FROM public.routines WHERE id=NEW.routine_id;
  IF parent.id IS NULL OR (NEW.actor_id IS NOT NULL AND NEW.actor_id<>parent.owner_id)
    OR NEW.revision<>parent.revision OR NEW.created_at<>parent.updated_at
    OR ((parent.state='forgotten') IS DISTINCT FROM (NEW.snapshot IS NULL)) THEN
   RAISE EXCEPTION 'Routine history mismatches parent' USING ERRCODE='23514'; END IF;
  IF NEW.snapshot IS NOT NULL AND (NEW.snapshot->>'id' IS DISTINCT FROM parent.id::text
    OR NEW.snapshot->>'owner_id' IS DISTINCT FROM parent.owner_id::text OR NEW.snapshot->>'scope' IS DISTINCT FROM parent.scope_key
    OR NEW.snapshot->>'state' IS DISTINCT FROM parent.state OR (NEW.snapshot->>'revision')::int IS DISTINCT FROM parent.revision
    OR (NEW.snapshot->>'changes')::int IS DISTINCT FROM parent.changes OR (NEW.snapshot->>'position')::int IS DISTINCT FROM parent.position
    OR (NEW.snapshot->>'next_at')::timestamptz IS DISTINCT FROM parent.next_at
    OR (NEW.snapshot->>'created_at')::timestamptz IS DISTINCT FROM parent.created_at
    OR (NEW.snapshot->>'updated_at')::timestamptz IS DISTINCT FROM parent.updated_at
    OR NEW.snapshot->'data' IS DISTINCT FROM parent.data) THEN
   RAISE EXCEPTION 'Routine snapshot differs from parent' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 ELSIF TG_OP='UPDATE' THEN
  IF ROW(NEW.id,NEW.routine_id,NEW.revision,NEW.actor_id,NEW.created_at) IS NOT DISTINCT FROM ROW(OLD.id,OLD.routine_id,OLD.revision,OLD.actor_id,OLD.created_at)
    AND NEW.snapshot IS NULL AND EXISTS(SELECT 1 FROM public.routines WHERE id=OLD.routine_id AND state='forgotten') THEN RETURN NEW; END IF;
 END IF;
 RAISE EXCEPTION 'Routine history is sealed' USING ERRCODE='23514';
END; $$;
"""

COUNTED = "    OR (NEW.data IS DISTINCT FROM OLD.data AND NEW.changes<>OLD.changes+1)\n"
SNAPSHOT = "    OR NEW.snapshot->'data' IS DISTINCT FROM parent.data) THEN\n"


def with_delegate(routine, history):
    assert COUNTED in routine and SNAPSHOT in history
    return (
        routine.replace(
            COUNTED,
            COUNTED
            + "    OR (NEW.delegate_id IS DISTINCT FROM OLD.delegate_id AND NEW.changes=OLD.changes)\n",
        ),
        history.replace(
            SNAPSHOT,
            "    OR NEW.snapshot->>'delegate_id' IS DISTINCT FROM parent.delegate_id::text\n"
            + SNAPSHOT,
        ),
    )


def upgrade():
    op.add_column("routines", sa.Column("delegate_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("routines_delegate_id_fkey", "routines", "users", ["delegate_id"], ["id"])
    op.create_check_constraint(
        "ck_routine_delegate_scope",
        "routines",
        "delegate_id IS NULL OR scope_key='household_shared'",
    )
    op.create_check_constraint(
        "ck_routine_delegate_state", "routines", "delegate_id IS NULL OR state<>'forgotten'"
    )
    routine, history = with_delegate(ROUTINE_SEAL, HISTORY_SEAL)
    op.execute(routine)
    op.execute(history)


def downgrade():
    op.execute(ROUTINE_SEAL)
    op.execute(HISTORY_SEAL)
    op.drop_constraint("ck_routine_delegate_state", "routines", type_="check")
    op.drop_constraint("ck_routine_delegate_scope", "routines", type_="check")
    op.drop_column("routines", "delegate_id")
