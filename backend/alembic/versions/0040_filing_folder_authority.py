"""Spec 081: folder write authority that a restored database cannot carry over.

Revision ID: 0040_filing_folder_authority
Revises: 0039_filing_local_folder

Writing to the pilot folder needs an activation bound to this database as it physically exists: the cluster
identifier, the database and filing-table object ids, and the transaction that inserted the activation row.
A logical restore re-creates or re-inserts those, so the restored activation is not current. Every folder
request is bound to the activation that was current when it was made and is sealed to it; a later activation
never revives an older request. Rows that exist before this migration have no binding and can never be claimed.
Downgrade is refused while any local-folder filing exists: the previous revision would write them again.
"""

from alembic import op

revision = "0040_filing_folder_authority"
down_revision = "0039_filing_local_folder"
branch_labels = None
depends_on = None

TABLE = """
CREATE TABLE public.filing_folder_authority (
  sequence integer PRIMARY KEY,
  kind varchar(16) NOT NULL,
  epoch varchar(64) UNIQUE,
  root_id varchar(36) NOT NULL,
  operator_id uuid NOT NULL REFERENCES public.users(id),
  system_identifier varchar(32),
  database_oid bigint,
  filing_oid bigint,
  activation_xid xid,
  recorded_at timestamptz NOT NULL,
  CONSTRAINT ck_folder_authority CHECK (sequence >= 1 AND length(root_id) = 36 AND (
    (kind = 'activated' AND epoch IS NOT NULL AND length(epoch) = 64 AND system_identifier IS NOT NULL
      AND database_oid IS NOT NULL AND filing_oid IS NOT NULL AND activation_xid IS NOT NULL)
    OR (kind = 'revoked' AND epoch IS NULL AND system_identifier IS NULL AND database_oid IS NULL
      AND filing_oid IS NULL AND activation_xid IS NULL)))
);
ALTER TABLE public.filing_executions ADD COLUMN folder_epoch varchar(64);
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_epoch CHECK (
  folder_epoch IS NULL OR (destination = 'local_folder' AND length(folder_epoch) = 64));
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_reason;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_reason CHECK (reason IS NULL OR reason IN ('transient_error','collision','attempts_exhausted','ambiguous_outcome','reconciled_absent','cancelled_by_owner','plan_changed','source_changed','owner_unavailable','scope_unavailable','ownership_unproven','authority_expired'));
"""

FUNCTIONS = """
CREATE FUNCTION public.butler_folder_epoch() RETURNS varchar
LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
  SELECT a.epoch
  FROM (SELECT f.*, f.xmin AS inserted_by FROM public.filing_folder_authority f ORDER BY f.sequence DESC LIMIT 1) a
  WHERE a.kind = 'activated'
    AND a.system_identifier = (SELECT c.system_identifier::text FROM pg_control_system() c)
    AND a.database_oid = (SELECT d.oid::bigint FROM pg_database d WHERE d.datname = current_database())
    AND a.filing_oid = 'public.filing_executions'::regclass::oid::bigint
    AND a.inserted_by = a.activation_xid
$$;

-- Never rewrites a value: a re-inserted old activation (data-only restore) is refused, not re-bound.
CREATE FUNCTION public.butler_seal_folder_authority() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Folder authority history is append-only' USING ERRCODE = '23514';
  END IF;
  IF NEW.sequence IS DISTINCT FROM (SELECT COALESCE(max(f.sequence), 0) + 1 FROM public.filing_folder_authority f) THEN
    RAISE EXCEPTION 'Folder authority history is append-only' USING ERRCODE = '23514';
  END IF;
  IF NEW.kind = 'activated' AND (
      NEW.system_identifier IS DISTINCT FROM (SELECT c.system_identifier::text FROM pg_control_system() c)
      OR NEW.database_oid IS DISTINCT FROM (SELECT d.oid::bigint FROM pg_database d WHERE d.datname = current_database())
      OR NEW.filing_oid IS DISTINCT FROM 'public.filing_executions'::regclass::oid::bigint
      OR NEW.activation_xid IS DISTINCT FROM pg_current_xact_id()::xid) THEN
    RAISE EXCEPTION 'Folder activation must bind the database it is made in' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;

CREATE TRIGGER butler_folder_authority_guard BEFORE INSERT OR UPDATE OR DELETE ON public.filing_folder_authority
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_folder_authority();
CREATE TRIGGER butler_folder_authority_truncate BEFORE TRUNCATE ON public.filing_folder_authority
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_seal_folder_authority();

CREATE FUNCTION public.butler_filing_folder_binding() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.destination = 'local_folder'
        AND (NEW.folder_epoch IS NULL OR NEW.folder_epoch IS DISTINCT FROM public.butler_folder_epoch()) THEN
      RAISE EXCEPTION 'Folder filing requires the current write authority' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.folder_epoch IS DISTINCT FROM OLD.folder_epoch THEN
    RAISE EXCEPTION 'Filing authority binding is sealed' USING ERRCODE = '23514';
  END IF;
  -- No attempt is ever claimed for a request whose authority is not the current one.
  IF NEW.destination = 'local_folder' AND NEW.attempts > OLD.attempts
      AND (NEW.folder_epoch IS NULL OR NEW.folder_epoch IS DISTINCT FROM public.butler_folder_epoch()) THEN
    RAISE EXCEPTION 'Folder filing requires the current write authority' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;

CREATE TRIGGER butler_filing_folder_binding BEFORE INSERT OR UPDATE ON public.filing_executions
  FOR EACH ROW EXECUTE FUNCTION public.butler_filing_folder_binding();
REVOKE ALL ON FUNCTION public.butler_folder_epoch() FROM PUBLIC;
"""


def upgrade():
    op.execute(TABLE)
    op.execute(FUNCTIONS)


def downgrade():
    op.execute("""
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.filing_executions WHERE destination='local_folder') THEN
    RAISE EXCEPTION 'Downgrade refused: local-folder filings exist and would regain write authority' USING ERRCODE='23514';
  END IF;
END $$;
""")
    op.execute("""
DROP TRIGGER butler_filing_folder_binding ON public.filing_executions;
DROP FUNCTION public.butler_filing_folder_binding();
DROP FUNCTION public.butler_folder_epoch();
DROP TABLE public.filing_folder_authority;
DROP FUNCTION public.butler_seal_folder_authority();
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_epoch;
ALTER TABLE public.filing_executions DROP COLUMN folder_epoch;
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_reason;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_reason CHECK (reason IS NULL OR reason IN ('transient_error','collision','attempts_exhausted','ambiguous_outcome','reconciled_absent','cancelled_by_owner','plan_changed','source_changed','owner_unavailable','scope_unavailable','ownership_unproven'));
""")
