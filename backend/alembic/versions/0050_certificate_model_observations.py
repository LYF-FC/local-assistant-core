"""Spec 109: latest recorded certificate-validity and model-availability statements.

One row per key from a closed catalogue in each table, so neither table grows past its catalogue.
A row holds a key, a database-clock time and one stated value (a certificate expiry, or
``available``/``unavailable``): no host, path, subject, issuer, payload or error. The runtime role
is granted SELECT, INSERT and UPDATE by role configuration, and gets no DELETE and no TRUNCATE. A
trigger per table sets the time to the database transaction time on every insert and update, so no
role can record a backdated or future observation.

The new ``operations.certificate_status`` and ``operations.model_status`` views are classified as
``operations_read`` in the count-only audit summary. Downgrade restores the 0045 mapping (recovery,
worker and capacity status stay classified), drops both tables and their trigger functions, and so
deletes every recorded observation.
"""

from alembic import context, op

revision = "0050_cert_model_observations"
down_revision = "0049_connector_policy"
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE public.certificate_observations (
  certificate text PRIMARY KEY,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  CONSTRAINT ck_certificate_observation_key CHECK (certificate IN
    ('local_https','remote_access')),
  CONSTRAINT ck_certificate_observation_expiry CHECK (
    expires_at BETWEEN '2000-01-01T00:00:00Z' AND '2100-01-01T00:00:00Z')
);
REVOKE ALL ON TABLE public.certificate_observations FROM PUBLIC;

CREATE TABLE public.model_availability_observations (
  model text PRIMARY KEY,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  availability text NOT NULL,
  CONSTRAINT ck_model_observation_key CHECK (model IN
    ('local_answer_model','embedding_model')),
  CONSTRAINT ck_model_observation_availability CHECK (
    availability IN ('available','unavailable'))
);
REVOKE ALL ON TABLE public.model_availability_observations FROM PUBLIC;

CREATE FUNCTION public.butler_certificate_observations_clock() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  NEW.recorded_at := transaction_timestamp();
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_certificate_observations_clock BEFORE INSERT OR UPDATE
  ON public.certificate_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_certificate_observations_clock();

CREATE FUNCTION public.butler_model_observations_clock() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  NEW.recorded_at := transaction_timestamp();
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_model_observations_clock BEFORE INSERT OR UPDATE
  ON public.model_availability_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_model_observations_clock();
"""


def audit_mapping():
    return context.script.get_revision("0038_work_status_audit_category").module


def read_events_0045():
    return (
        *audit_mapping().READ_EVENTS_0038,
        "operations.recovery_status",
        "operations.worker_status",
        "operations.capacity_status",
    )


def upgrade():
    op.execute(TABLES)
    audit_mapping().define(
        (*read_events_0045(), "operations.certificate_status", "operations.model_status")
    )


def downgrade():
    audit_mapping().define(read_events_0045())
    op.execute("DROP TABLE public.certificate_observations")
    op.execute("DROP TABLE public.model_availability_observations")
    op.execute("DROP FUNCTION public.butler_certificate_observations_clock()")
    op.execute("DROP FUNCTION public.butler_model_observations_clock()")
