"""Spec 084: bounded, append-only recorded backup and restore observations.

The table holds closed categories and a database-clock time only: no payload, path, key material,
operator or free text. This revision adds no application write path: the runtime role is granted
SELECT only (by role configuration). A row is a recorded statement, not proof that a backup exists
or that a restore works.

Following 0038, the new ``operations.recovery_status`` view is classified as ``operations_read`` in
the count-only audit summary. The function body is 0038's own definition with that one literal added.
Downgrade restores the 0038 mapping and drops the table, including any recorded observations.
"""

from alembic import context, op

revision = "0041_recovery_observations"
down_revision = "0040_filing_folder_authority"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.recovery_observations (
  id uuid PRIMARY KEY,
  kind text NOT NULL,
  outcome text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_recovery_observation_kind CHECK (kind IN ('backup_recorded','restore_recorded')),
  CONSTRAINT ck_recovery_observation_outcome CHECK (outcome IN ('succeeded','failed','quarantined')),
  CONSTRAINT uq_recovery_observation_kind_time UNIQUE (kind, recorded_at)
);

-- Refuse rather than overwrite: a data-only restore must not re-date an old backup to now.
CREATE FUNCTION public.butler_recovery_observations_database_clock() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF NEW.recorded_at IS DISTINCT FROM transaction_timestamp() THEN
    RAISE EXCEPTION 'Recovery observation time is set by the database' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_recovery_observations_clock BEFORE INSERT
  ON public.recovery_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_recovery_observations_database_clock();

CREATE FUNCTION public.butler_recovery_observations_append_only() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  RAISE EXCEPTION 'Recovery observations are append-only' USING ERRCODE = '23514';
END; $$;
CREATE TRIGGER butler_recovery_observations_guard BEFORE UPDATE OR DELETE
  ON public.recovery_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_recovery_observations_append_only();
CREATE TRIGGER butler_recovery_observations_truncate BEFORE TRUNCATE
  ON public.recovery_observations
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_recovery_observations_append_only();
REVOKE ALL ON TABLE public.recovery_observations FROM PUBLIC;
"""


def audit_mapping():
    return context.script.get_revision("0038_work_status_audit_category").module


def upgrade():
    op.execute(TABLE)
    previous = audit_mapping()
    previous.define((*previous.READ_EVENTS_0038, "operations.recovery_status"))


def downgrade():
    previous = audit_mapping()
    previous.define(previous.READ_EVENTS_0038)
    op.execute("DROP TABLE public.recovery_observations")
    op.execute("DROP FUNCTION public.butler_recovery_observations_append_only()")
    op.execute("DROP FUNCTION public.butler_recovery_observations_database_clock()")
