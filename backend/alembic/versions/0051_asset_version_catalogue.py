"""Spec 110: synthetic asset/version catalogue (observations and owner-approved targets).

Two tables share one closed asset catalogue. ``asset_version_targets`` holds the owner-approved
target version per asset and is read-only to the runtime role (role configuration grants it SELECT
only). ``asset_version_observations`` holds the latest stated version per asset and is granted
SELECT, INSERT and UPDATE to the runtime role; nobody gets DELETE or TRUNCATE. The asset is the
primary key of both tables, and an observation references its target with RESTRICT, so a second
statement overwrites the one row, a target cannot disappear while an observation points at it, and
a trigger refuses any update that would move an observation to another asset. A trigger on each
table sets its time to the database transaction time, so no role can backdate or postdate a row.

The new ``operations.asset_version_status`` view is classified as ``operations_read`` in the
count-only audit summary. Downgrade restores the 0050 mapping and drops both tables and their
trigger functions, so it deletes every observation and every target.
"""

from alembic import context, op

revision = "0051_asset_version_catalogue"
down_revision = "0050_cert_model_observations"
branch_labels = None
depends_on = None

VERSION = "~ '^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$'"

TABLES = f"""
CREATE TABLE public.asset_version_targets (
  asset text PRIMARY KEY,
  approved_at timestamptz NOT NULL DEFAULT now(),
  target_version text NOT NULL,
  CONSTRAINT ck_asset_version_target_key CHECK (asset IN
    ('application_backend','application_frontend','database_engine','local_answer_model')),
  CONSTRAINT ck_asset_version_target_version CHECK (target_version {VERSION})
);
REVOKE ALL ON TABLE public.asset_version_targets FROM PUBLIC;

CREATE TABLE public.asset_version_observations (
  asset text PRIMARY KEY,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  status text NOT NULL,
  observed_version text,
  CONSTRAINT fk_asset_version_observation_target FOREIGN KEY (asset)
    REFERENCES public.asset_version_targets (asset) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT ck_asset_version_observation_key CHECK (asset IN
    ('application_backend','application_frontend','database_engine','local_answer_model')),
  CONSTRAINT ck_asset_version_observation_status CHECK (status IN
    ('reported','absent','unreadable')),
  CONSTRAINT ck_asset_version_observation_version CHECK (
    observed_version IS NULL OR observed_version {VERSION}),
  CONSTRAINT ck_asset_version_observation_shape CHECK (
    (status = 'reported' AND observed_version IS NOT NULL)
    OR (status IN ('absent','unreadable') AND observed_version IS NULL))
);
REVOKE ALL ON TABLE public.asset_version_observations FROM PUBLIC;

CREATE FUNCTION public.butler_asset_version_targets_clock() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  NEW.approved_at := transaction_timestamp();
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_asset_version_targets_clock BEFORE INSERT OR UPDATE
  ON public.asset_version_targets
  FOR EACH ROW EXECUTE FUNCTION public.butler_asset_version_targets_clock();

CREATE FUNCTION public.butler_asset_version_observations_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.asset IS DISTINCT FROM OLD.asset THEN
    RAISE EXCEPTION 'asset identity is fixed' USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  NEW.recorded_at := transaction_timestamp();
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_asset_version_observations_guard BEFORE INSERT OR UPDATE
  ON public.asset_version_observations
  FOR EACH ROW EXECUTE FUNCTION public.butler_asset_version_observations_guard();
"""


def audit_mapping():
    return context.script.get_revision("0038_work_status_audit_category").module


def read_events_0050():
    previous = context.script.get_revision("0050_cert_model_observations").module
    return (
        *previous.read_events_0045(),
        "operations.certificate_status",
        "operations.model_status",
    )


def upgrade():
    op.execute(TABLES)
    audit_mapping().define((*read_events_0050(), "operations.asset_version_status"))


def downgrade():
    audit_mapping().define(read_events_0050())
    op.execute("DROP TABLE public.asset_version_observations")
    op.execute("DROP TABLE public.asset_version_targets")
    op.execute("DROP FUNCTION public.butler_asset_version_observations_guard()")
    op.execute("DROP FUNCTION public.butler_asset_version_targets_clock()")
