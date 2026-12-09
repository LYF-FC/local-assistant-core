"""Spec 096: latest recorded capacity sample per closed category.

One row per category, so the table never grows past the catalogue. It holds a category, a
database-clock time and a byte count only: no host, path, mount, payload or error. The runtime role
is granted SELECT, INSERT and UPDATE by role configuration. A trigger sets the time to the database
transaction time on every insert and update, so no role can record a backdated or future sample.

The new ``operations.capacity_status`` view is classified as ``operations_read`` in the count-only
audit summary. Downgrade restores the 0044 mapping (recovery and worker status stay classified),
drops the table and its trigger function, and so deletes every recorded sample.
"""

from alembic import context, op

revision = "0045_capacity_observations"
down_revision = "0044_worker_heartbeats"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.capacity_observations (
  category text PRIMARY KEY,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  value_bytes bigint NOT NULL,
  CONSTRAINT ck_capacity_observation_category CHECK (category IN
    ('database_storage','disk_headroom')),
  CONSTRAINT ck_capacity_observation_value CHECK (value_bytes BETWEEN 0 AND 9007199254740991)
);
REVOKE ALL ON TABLE public.capacity_observations FROM PUBLIC;

CREATE FUNCTION public.butler_capacity_observations_clock() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  NEW.recorded_at := transaction_timestamp();
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_capacity_observations_clock BEFORE INSERT OR UPDATE
  ON public.capacity_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_capacity_observations_clock();
"""


def audit_mapping():
    return context.script.get_revision("0038_work_status_audit_category").module


def read_events_0044():
    return (
        *audit_mapping().READ_EVENTS_0038,
        "operations.recovery_status",
        "operations.worker_status",
    )


def upgrade():
    op.execute(TABLE)
    audit_mapping().define((*read_events_0044(), "operations.capacity_status"))


def downgrade():
    audit_mapping().define(read_events_0044())
    op.execute("DROP TABLE public.capacity_observations")
    op.execute("DROP FUNCTION public.butler_capacity_observations_clock()")
