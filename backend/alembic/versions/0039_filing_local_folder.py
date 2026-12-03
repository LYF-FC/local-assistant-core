"""Spec 081: durable local-folder destination binding and pre-effect intent for filing executions.

Revision ID: 0039_filing_local_folder
Revises: 0038_work_status_audit_category

Existing rows are all ``synthetic`` and stay so: the destination kind and the root identity are sealed by the
filing trigger, a check constraint forbids folder fields on a synthetic row, and the folder worker selects
only ``local_folder`` rows. The intent (proof, target name, byte identity) is written by the first claim,
before any disk effect, and is sealed. Downgrade is refused while any local-folder filing exists, because the
proofs tie published files to their requests.
"""

from alembic import op

revision = "0039_filing_local_folder"
down_revision = "0038_work_status_audit_category"
branch_labels = None
depends_on = None

UPGRADED = """
ALTER TABLE public.filing_executions
  ADD COLUMN folder_root_id varchar(36),
  ADD COLUMN folder_proof varchar(64),
  ADD COLUMN folder_target varchar(384),
  ADD COLUMN folder_sha256 varchar(64),
  ADD COLUMN folder_size integer;
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_destination;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_destination CHECK (destination IN ('synthetic','local_folder'));
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_folder CHECK (
  (destination='synthetic' AND folder_root_id IS NULL AND folder_proof IS NULL AND folder_target IS NULL
    AND folder_sha256 IS NULL AND folder_size IS NULL)
  OR (destination='local_folder' AND folder_root_id IS NOT NULL AND length(folder_root_id)=36
      AND (folder_proof IS NULL OR length(folder_proof)=64) AND (folder_sha256 IS NULL OR length(folder_sha256)=64)
      AND (folder_size IS NULL OR folder_size BETWEEN 1 AND 131072) AND (attempts=0 OR folder_proof IS NOT NULL)));
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_reason;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_reason CHECK (reason IS NULL OR reason IN ('transient_error','collision','attempts_exhausted','ambiguous_outcome','reconciled_absent','cancelled_by_owner','plan_changed','source_changed','owner_unavailable','scope_unavailable','ownership_unproven'));
"""

ORIGINAL_REASONS = """
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_reason;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_reason CHECK (reason IS NULL OR reason IN ('transient_error','collision','attempts_exhausted','ambiguous_outcome','reconciled_absent','cancelled_by_owner','plan_changed','source_changed','owner_unavailable','scope_unavailable'));
"""

GUARD = """
CREATE OR REPLACE FUNCTION public.butler_seal_filing() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'Filing deletion is sealed' USING ERRCODE='23514';
  END IF;
  IF TG_OP='INSERT' THEN
    -- Only an approved, current, owner-reviewed plan for the same path, revision and source may be filed.
    IF NOT EXISTS(SELECT 1 FROM public.invoice_reviews r
        JOIN public.document_records d ON d.id=r.document_id
        WHERE r.document_id=NEW.document_id AND r.owner_id=NEW.owner_id AND r.scope_key=NEW.scope_key
          AND d.owner_id=NEW.owner_id AND d.scope_key=NEW.scope_key AND d.state='active'
          AND d.revision=NEW.source_revision
          AND r.state='reviewed' AND r.revision=NEW.plan_revision AND r.source_revision=NEW.source_revision
          AND r.data->'filing_plan'->>'state'='approved'
          AND encode(sha256(convert_to(NEW.scope_key||':'||lower(rtrim(regexp_replace(normalize(r.data->'filing_plan'->>'relative_path',NFC),'/+','/','g'),'/')),'UTF8')),'hex')=NEW.destination_key
          AND (r.data->'filing_plan'->>'approved_revision')::int=NEW.plan_revision) THEN
      RAISE EXCEPTION 'Filing requires a current approved plan' USING ERRCODE='23514';
    END IF;
    IF NEW.revision<>1 OR NEW.state<>'pending' OR NEW.attempts<>0 OR NEW.reason IS NOT NULL
      OR NEW.attempt_started_at IS NOT NULL OR NEW.created_at<>NEW.updated_at
      OR NEW.authorization_consumed_at IS NOT NULL OR NEW.scrubbed_at IS NOT NULL
      OR NEW.folder_proof IS NOT NULL OR NEW.folder_target IS NOT NULL OR NEW.folder_sha256 IS NOT NULL OR NEW.folder_size IS NOT NULL THEN
      RAISE EXCEPTION 'Filing must start pending' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF ROW(NEW.id,NEW.document_id,NEW.owner_id,NEW.scope_key,NEW.plan_revision,NEW.source_revision,NEW.destination,NEW.folder_root_id,NEW.created_at)
    IS DISTINCT FROM ROW(OLD.id,OLD.document_id,OLD.owner_id,OLD.scope_key,OLD.plan_revision,OLD.source_revision,OLD.destination,OLD.folder_root_id,OLD.created_at)
    OR NEW.revision<>OLD.revision+1 OR NEW.updated_at<OLD.updated_at
    OR NEW.attempts<OLD.attempts OR NEW.attempts>OLD.attempts+1 THEN
    RAISE EXCEPTION 'Filing identity or revision is sealed' USING ERRCODE='23514';
  END IF;
  IF NEW.destination_key IS DISTINCT FROM OLD.destination_key AND NOT (
      NEW.destination_key IS NULL AND OLD.destination_key IS NOT NULL AND (
        EXISTS(SELECT 1 FROM public.document_records d WHERE d.id=NEW.document_id AND d.state='forgotten')
        OR EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=NEW.document_id AND r.state='forgotten'))) THEN
    RAISE EXCEPTION 'Filing destination is sealed' USING ERRCODE='23514';
  END IF;
  -- The folder intent (proof, target name, byte identity) is chosen by the first claim, in the same update,
  -- and never changes; only the target name may be dropped, once, when its source is forgotten.
  IF (NEW.folder_proof,NEW.folder_target,NEW.folder_sha256,NEW.folder_size)
      IS DISTINCT FROM (OLD.folder_proof,OLD.folder_target,OLD.folder_sha256,OLD.folder_size) AND NOT (
      (OLD.folder_proof IS NULL AND NEW.destination='local_folder' AND OLD.attempts=0 AND NEW.attempts=1
        AND NEW.folder_proof IS NOT NULL AND NEW.folder_target IS NOT NULL
        AND NEW.folder_sha256 IS NOT NULL AND NEW.folder_size IS NOT NULL)
      OR (NEW.folder_proof IS NOT DISTINCT FROM OLD.folder_proof AND NEW.folder_sha256 IS NOT DISTINCT FROM OLD.folder_sha256
        AND NEW.folder_size IS NOT DISTINCT FROM OLD.folder_size AND NEW.folder_target IS NULL AND OLD.folder_target IS NOT NULL AND (
          EXISTS(SELECT 1 FROM public.document_records d WHERE d.id=NEW.document_id AND d.state='forgotten')
          OR EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=NEW.document_id AND r.state='forgotten')))) THEN
    RAISE EXCEPTION 'Filing proof is sealed' USING ERRCODE='23514';
  END IF;
  -- The authorization is consumed exactly once, by the same update that records the first attempt.
  IF OLD.attempts=0 AND NEW.attempts=1 THEN
    IF OLD.authorization_consumed_at IS NOT NULL OR NEW.authorization_consumed_at IS DISTINCT FROM NEW.updated_at THEN
      RAISE EXCEPTION 'Filing authorization is consumed by the first claim' USING ERRCODE='23514';
    END IF;
  ELSIF NEW.authorization_consumed_at IS DISTINCT FROM OLD.authorization_consumed_at THEN
    RAISE EXCEPTION 'Filing authorization is single-use' USING ERRCODE='23514';
  END IF;
  IF NEW.scrubbed_at IS DISTINCT FROM OLD.scrubbed_at AND NOT (
      OLD.scrubbed_at IS NULL AND NEW.scrubbed_at=NEW.updated_at AND OLD.state IN ('filed','failed','cancelled') AND (
        EXISTS(SELECT 1 FROM public.document_records d WHERE d.id=NEW.document_id AND d.state='forgotten')
        OR EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=NEW.document_id AND r.state='forgotten'))) THEN
    RAISE EXCEPTION 'Filing scrub marker is sealed' USING ERRCODE='23514';
  END IF;
  IF OLD.state IN ('filed','failed','cancelled') THEN
    -- Terminal rows may only lose their opaque destination key or gain the scrub marker, once.
    IF NEW.state<>OLD.state OR NEW.destination_key IS NOT NULL
      OR NEW.attempts<>OLD.attempts OR NEW.reason IS DISTINCT FROM OLD.reason
      OR NEW.resolved_at IS DISTINCT FROM OLD.resolved_at
      OR NEW.next_attempt_at IS NOT NULL OR NEW.attempt_started_at IS NOT NULL
      OR (NEW.destination_key IS NOT DISTINCT FROM OLD.destination_key AND NEW.scrubbed_at IS NOT DISTINCT FROM OLD.scrubbed_at) THEN
      RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NOT ((OLD.state='pending' AND NEW.state IN ('pending','filed','failed','unknown','cancelled'))
    OR (OLD.state='unknown' AND NEW.state IN ('unknown','pending','filed','failed','cancelled'))) THEN
    RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
  END IF;
  -- An outcome can only follow a claim: never filed, failed or unknown for an unclaimed attempt.
  IF NEW.state IN ('filed','failed','unknown') AND (
      NEW.attempts=0 OR (OLD.state='pending' AND OLD.attempt_started_at IS NULL)) THEN
    RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
  END IF;
  IF NEW.state='filed' AND (NEW.reason IS NOT NULL OR NEW.resolved_at IS DISTINCT FROM NEW.updated_at)
    OR NEW.state IN ('failed','cancelled') AND (NEW.reason IS NULL OR NEW.resolved_at IS DISTINCT FROM NEW.updated_at) THEN
    RAISE EXCEPTION 'Invalid filing timing' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END; $$;
"""

ORIGINAL_GUARD = """
CREATE OR REPLACE FUNCTION public.butler_seal_filing() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'Filing deletion is sealed' USING ERRCODE='23514';
  END IF;
  IF TG_OP='INSERT' THEN
    -- Only an approved, current, owner-reviewed plan for the same path, revision and source may be filed.
    IF NOT EXISTS(SELECT 1 FROM public.invoice_reviews r
        JOIN public.document_records d ON d.id=r.document_id
        WHERE r.document_id=NEW.document_id AND r.owner_id=NEW.owner_id AND r.scope_key=NEW.scope_key
          AND d.owner_id=NEW.owner_id AND d.scope_key=NEW.scope_key AND d.state='active'
          AND d.revision=NEW.source_revision
          AND r.state='reviewed' AND r.revision=NEW.plan_revision AND r.source_revision=NEW.source_revision
          AND r.data->'filing_plan'->>'state'='approved'
          AND encode(sha256(convert_to(NEW.scope_key||':'||lower(rtrim(regexp_replace(normalize(r.data->'filing_plan'->>'relative_path',NFC),'/+','/','g'),'/')),'UTF8')),'hex')=NEW.destination_key
          AND (r.data->'filing_plan'->>'approved_revision')::int=NEW.plan_revision) THEN
      RAISE EXCEPTION 'Filing requires a current approved plan' USING ERRCODE='23514';
    END IF;
    IF NEW.revision<>1 OR NEW.state<>'pending' OR NEW.attempts<>0 OR NEW.reason IS NOT NULL
      OR NEW.attempt_started_at IS NOT NULL OR NEW.created_at<>NEW.updated_at
      OR NEW.authorization_consumed_at IS NOT NULL OR NEW.scrubbed_at IS NOT NULL THEN
      RAISE EXCEPTION 'Filing must start pending' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF ROW(NEW.id,NEW.document_id,NEW.owner_id,NEW.scope_key,NEW.plan_revision,NEW.source_revision,NEW.destination,NEW.created_at)
    IS DISTINCT FROM ROW(OLD.id,OLD.document_id,OLD.owner_id,OLD.scope_key,OLD.plan_revision,OLD.source_revision,OLD.destination,OLD.created_at)
    OR NEW.revision<>OLD.revision+1 OR NEW.updated_at<OLD.updated_at
    OR NEW.attempts<OLD.attempts OR NEW.attempts>OLD.attempts+1 THEN
    RAISE EXCEPTION 'Filing identity or revision is sealed' USING ERRCODE='23514';
  END IF;
  IF NEW.destination_key IS DISTINCT FROM OLD.destination_key AND NOT (
      NEW.destination_key IS NULL AND OLD.destination_key IS NOT NULL AND (
        EXISTS(SELECT 1 FROM public.document_records d WHERE d.id=NEW.document_id AND d.state='forgotten')
        OR EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=NEW.document_id AND r.state='forgotten'))) THEN
    RAISE EXCEPTION 'Filing destination is sealed' USING ERRCODE='23514';
  END IF;
  -- The authorization is consumed exactly once, by the same update that records the first attempt.
  IF OLD.attempts=0 AND NEW.attempts=1 THEN
    IF OLD.authorization_consumed_at IS NOT NULL OR NEW.authorization_consumed_at IS DISTINCT FROM NEW.updated_at THEN
      RAISE EXCEPTION 'Filing authorization is consumed by the first claim' USING ERRCODE='23514';
    END IF;
  ELSIF NEW.authorization_consumed_at IS DISTINCT FROM OLD.authorization_consumed_at THEN
    RAISE EXCEPTION 'Filing authorization is single-use' USING ERRCODE='23514';
  END IF;
  IF NEW.scrubbed_at IS DISTINCT FROM OLD.scrubbed_at AND NOT (
      OLD.scrubbed_at IS NULL AND NEW.scrubbed_at=NEW.updated_at AND OLD.state IN ('filed','failed','cancelled') AND (
        EXISTS(SELECT 1 FROM public.document_records d WHERE d.id=NEW.document_id AND d.state='forgotten')
        OR EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=NEW.document_id AND r.state='forgotten'))) THEN
    RAISE EXCEPTION 'Filing scrub marker is sealed' USING ERRCODE='23514';
  END IF;
  IF OLD.state IN ('filed','failed','cancelled') THEN
    -- Terminal rows may only lose their opaque destination key or gain the scrub marker, once.
    IF NEW.state<>OLD.state OR NEW.destination_key IS NOT NULL
      OR NEW.attempts<>OLD.attempts OR NEW.reason IS DISTINCT FROM OLD.reason
      OR NEW.resolved_at IS DISTINCT FROM OLD.resolved_at
      OR NEW.next_attempt_at IS NOT NULL OR NEW.attempt_started_at IS NOT NULL
      OR (NEW.destination_key IS NOT DISTINCT FROM OLD.destination_key AND NEW.scrubbed_at IS NOT DISTINCT FROM OLD.scrubbed_at) THEN
      RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NOT ((OLD.state='pending' AND NEW.state IN ('pending','filed','failed','unknown','cancelled'))
    OR (OLD.state='unknown' AND NEW.state IN ('unknown','pending','filed','failed','cancelled'))) THEN
    RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
  END IF;
  -- An outcome can only follow a claim: never filed, failed or unknown for an unclaimed attempt.
  IF NEW.state IN ('filed','failed','unknown') AND (
      NEW.attempts=0 OR (OLD.state='pending' AND OLD.attempt_started_at IS NULL)) THEN
    RAISE EXCEPTION 'Invalid filing transition' USING ERRCODE='23514';
  END IF;
  IF NEW.state='filed' AND (NEW.reason IS NOT NULL OR NEW.resolved_at IS DISTINCT FROM NEW.updated_at)
    OR NEW.state IN ('failed','cancelled') AND (NEW.reason IS NULL OR NEW.resolved_at IS DISTINCT FROM NEW.updated_at) THEN
    RAISE EXCEPTION 'Invalid filing timing' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END; $$;
"""


def upgrade():
    op.execute(UPGRADED)
    op.execute(GUARD)


def downgrade():
    op.execute("""
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.filing_executions WHERE destination='local_folder') THEN
    RAISE EXCEPTION 'Downgrade refused: local-folder filings exist and their proofs must not be lost' USING ERRCODE='23514';
  END IF;
END $$;
""")
    op.execute(ORIGINAL_GUARD)
    op.execute("""
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_folder;
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_destination;
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_destination CHECK (destination IN ('synthetic'));
""")
    op.execute(ORIGINAL_REASONS)
    op.execute("""
ALTER TABLE public.filing_executions
  DROP COLUMN folder_size, DROP COLUMN folder_sha256, DROP COLUMN folder_target,
  DROP COLUMN folder_proof, DROP COLUMN folder_root_id
""")
