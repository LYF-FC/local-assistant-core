"""Spec 095: latest heartbeat per resident worker.

One row per worker name from a closed catalogue, so the table never grows past that catalogue. It
holds a name and a database-clock time only: no host, process id, payload or error. The runtime role
is granted SELECT, INSERT and UPDATE by role configuration.

The new ``operations.worker_status`` view is classified as ``operations_read`` in the count-only
audit summary. Downgrade restores the 0041 mapping (0042 and 0043 add no audit events), drops the table and so deletes every recorded heartbeat.
"""

from alembic import context, op

revision = "0044_worker_heartbeats"
down_revision = "0043_routine_delegation"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.worker_heartbeats (
  worker text PRIMARY KEY,
  last_heartbeat_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_worker_heartbeat_worker CHECK (worker IN
    ('routine_worker','reminder_worker','notification_worker','filing_worker','calendar_worker'))
);
REVOKE ALL ON TABLE public.worker_heartbeats FROM PUBLIC;
"""


def audit_mapping():
    return context.script.get_revision("0038_work_status_audit_category").module


def read_events_0041():
    return (*audit_mapping().READ_EVENTS_0038, "operations.recovery_status")


def upgrade():
    op.execute(TABLE)
    audit_mapping().define((*read_events_0041(), "operations.worker_status"))


def downgrade():
    audit_mapping().define(read_events_0041())
    op.execute("DROP TABLE public.worker_heartbeats")
