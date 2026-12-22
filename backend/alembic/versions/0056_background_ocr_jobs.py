"""Spec 120 (provisional number): restart-safe background OCR jobs, isolated 12-page candidate.

Revision ID: 0056_background_ocr_jobs
Revises: 0055_filing_opaque_original

DRAFT. The owner's 22 December record approves a dedicated restart-safe ``ocr_jobs`` migration with bounded
grants; the concrete table, seal and validator change below are the author's proposal under it and await the
owner's approval (spec.md, "Database change"). Do not apply to a non-disposable database before then.

(a) A new table ``public.ocr_jobs`` holding identifiers, counters and fixed codes only (no text, hash, path or
file name), one queued or running job per document, and a seal trigger: no delete, a fresh queued insert for
an active document of the same owner and scope at exactly the source revision, a revision fence that rises by
exactly one on every update, and a closed set of state transitions. ``durable_jobs`` and the authorization
outbox are not touched. The runtime role gets ``SELECT, INSERT`` and ``UPDATE`` on the mutable columns only,
by role configuration (``runtime_role.py``); there is no DELETE or TRUNCATE.

(b) ``butler_pdf_extraction_valid(jsonb, text)`` (migration 0025) is replaced by the same body with one optional
extra key, ``mode``, that may only be ``background`` on the OCR engine; only a result carrying it may exceed two
pages (to the existing 12). An unmarked OCR receipt keeps the synchronous two-page bound. This change needs the
owner's explicit confirmation.

Downgrade refuses, changing nothing, while any ``ocr_jobs`` row exists or any document or version holds background OCR
extraction metadata; otherwise it drops the trigger, function and table and restores 0025.
"""

import importlib.util
from pathlib import Path

from alembic import op

revision = "0056_background_ocr_jobs"
down_revision = "0055_filing_opaque_original"
branch_labels = None
depends_on = None

SCOPES = "'household_shared','member_a_private','member_b_private'"
STATES = "'queued','running','succeeded','failed','cancelled'"
REASONS = (
    "'worker_unavailable','lease_expired','owner_unavailable','scope_unavailable','source_changed',"
    "'quota','version_limit'"
)
OUTCOMES = "'ready','no_text','encrypted','invalid','resource_limit'"

TABLE = f"""
CREATE TABLE public.ocr_jobs (
  id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES public.document_records (id),
  owner_id uuid NOT NULL REFERENCES public.users (id),
  scope_key varchar(96) NOT NULL,
  source_revision integer NOT NULL,
  state varchar(10) NOT NULL,
  revision integer NOT NULL,
  attempts integer NOT NULL,
  retries integer NOT NULL,
  reason varchar(20),
  outcome varchar(14),
  result_revision integer,
  pages integer,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  next_attempt_at timestamptz,
  lease_expires_at timestamptz,
  started_at timestamptz,
  finished_at timestamptz,
  CONSTRAINT ck_ocr_job_scope CHECK (scope_key IN ({SCOPES})),
  CONSTRAINT ck_ocr_job_state CHECK (state IN ({STATES})),
  CONSTRAINT ck_ocr_job_counters CHECK (
    source_revision >= 1 AND revision >= 1 AND attempts BETWEEN 0 AND 3 AND retries BETWEEN 0 AND 3
    AND (pages IS NULL OR pages BETWEEN 0 AND 12) AND (result_revision IS NULL OR result_revision > source_revision)),
  CONSTRAINT ck_ocr_job_reason CHECK (reason IS NULL OR reason IN ({REASONS})),
  CONSTRAINT ck_ocr_job_outcome CHECK (outcome IS NULL OR outcome IN ({OUTCOMES})),
  CONSTRAINT ck_ocr_job_timing CHECK (
    (state = 'queued' AND next_attempt_at IS NOT NULL AND lease_expires_at IS NULL AND finished_at IS NULL
      AND outcome IS NULL AND result_revision IS NULL AND pages IS NULL AND reason IS NULL)
    OR (state = 'running' AND next_attempt_at IS NULL AND lease_expires_at IS NOT NULL AND started_at IS NOT NULL
      AND finished_at IS NULL AND attempts >= 1 AND outcome IS NULL AND result_revision IS NULL
      AND pages IS NULL AND reason IS NULL)
    OR (state = 'succeeded' AND next_attempt_at IS NULL AND lease_expires_at IS NULL AND finished_at IS NOT NULL
      AND outcome IS NOT NULL AND result_revision IS NOT NULL AND pages IS NOT NULL AND reason IS NULL)
    OR (state IN ('failed','cancelled') AND next_attempt_at IS NULL AND lease_expires_at IS NULL
      AND finished_at IS NOT NULL AND outcome IS NULL AND result_revision IS NULL AND pages IS NULL
      AND reason IS NOT NULL)),
  CONSTRAINT ck_ocr_job_reason_state CHECK (
    state <> 'failed' OR reason IN ('worker_unavailable','lease_expired'))
);
CREATE UNIQUE INDEX uq_ocr_job_active ON public.ocr_jobs (document_id) WHERE state IN ('queued','running');
CREATE INDEX ix_ocr_jobs_due ON public.ocr_jobs (state, next_attempt_at, id);
CREATE INDEX ix_ocr_jobs_document ON public.ocr_jobs (document_id, created_at, id);
REVOKE ALL ON TABLE public.ocr_jobs FROM PUBLIC;
"""

SEAL = r"""
CREATE OR REPLACE FUNCTION public.butler_seal_ocr_job() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF TG_OP IN ('DELETE','TRUNCATE') THEN
    RAISE EXCEPTION 'OCR jobs are sealed' USING ERRCODE = '23514';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'queued' OR NEW.revision <> 1 OR NEW.attempts <> 0 OR NEW.retries <> 0
       OR NOT EXISTS (
         SELECT 1 FROM public.document_records d
         WHERE d.id = NEW.document_id AND d.owner_id = NEW.owner_id AND d.scope_key = NEW.scope_key
           AND d.state = 'active' AND d.revision = NEW.source_revision AND d.extraction_json IS NOT NULL) THEN
      RAISE EXCEPTION 'An OCR job must start queued for a current PDF of the same owner and scope'
        USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.id <> OLD.id OR NEW.document_id <> OLD.document_id OR NEW.owner_id <> OLD.owner_id
     OR NEW.scope_key <> OLD.scope_key OR NEW.source_revision <> OLD.source_revision
     OR NEW.created_at <> OLD.created_at THEN
    RAISE EXCEPTION 'OCR job identity is immutable' USING ERRCODE = '23514';
  END IF;
  IF NEW.revision <> OLD.revision + 1 THEN
    RAISE EXCEPTION 'OCR job revision must rise by one' USING ERRCODE = '23514';
  END IF;
  IF NOT (
       (OLD.state = 'queued' AND NEW.state IN ('running','cancelled'))
    OR (OLD.state = 'running' AND NEW.state IN ('queued','succeeded','failed','cancelled'))
    OR (OLD.state = 'failed' AND NEW.state = 'queued')) THEN
    RAISE EXCEPTION 'OCR job transition refused' USING ERRCODE = '23514';
  END IF;
  IF OLD.state = 'queued' AND NEW.state = 'running' THEN
    IF NEW.attempts <> OLD.attempts + 1 OR NEW.retries <> OLD.retries THEN
      RAISE EXCEPTION 'A claim adds exactly one attempt' USING ERRCODE = '23514';
    END IF;
  ELSIF OLD.state = 'failed' THEN
    IF NEW.attempts <> 0 OR NEW.retries <> OLD.retries + 1 THEN
      RAISE EXCEPTION 'A retry resets attempts and adds one retry' USING ERRCODE = '23514';
    END IF;
  ELSIF NEW.attempts <> OLD.attempts OR NEW.retries <> OLD.retries THEN
    RAISE EXCEPTION 'Attempts and retries change only by claim or retry' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER butler_seal_ocr_job BEFORE INSERT OR UPDATE OR DELETE ON public.ocr_jobs
  FOR EACH ROW EXECUTE FUNCTION public.butler_seal_ocr_job();
CREATE TRIGGER butler_seal_ocr_job_truncate BEFORE TRUNCATE ON public.ocr_jobs
  FOR EACH STATEMENT EXECUTE FUNCTION public.butler_seal_ocr_job();
"""

REFUSE = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.ocr_jobs)
    OR EXISTS (SELECT 1 FROM public.document_records
               WHERE extraction_json->>'engine'='poppler-tesseract-v1'
                 AND ((extraction_json->>'pages')::integer > 2 OR extraction_json ? 'mode'))
    OR EXISTS (SELECT 1 FROM public.document_versions
               WHERE snapshot->'extraction'->>'engine'='poppler-tesseract-v1'
                 AND ((snapshot->'extraction'->>'pages')::integer > 2 OR snapshot->'extraction' ? 'mode')) THEN
    RAISE EXCEPTION 'Refusing to downgrade: background OCR jobs or background OCR results exist'
      USING ERRCODE = '23514',
            HINT = 'Jobs are sealed and OCR results are history; neither is removed to bypass this guard.';
  END IF;
END $$;
"""


def _earlier():
    """The 0025 validator text, taken from its module so the downgrade restores exactly it."""
    path = Path(__file__).with_name("0025_pdf_ocr.py")
    spec = importlib.util.spec_from_file_location("migration_0025_pdf_ocr", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.VALIDATION


EARLIER_VALIDATION = _earlier()
KEYS = "info-ARRAY['engine','version','status','pages','page_spans','empty_pages']<>'{}'::jsonb"
CEILING = " OR (info->>'engine'='poppler-tesseract-v1' AND pages>2)"
assert EARLIER_VALIDATION.count(KEYS) == 1 and EARLIER_VALIDATION.count(CEILING) == 1
# Only a result marked ``mode: background`` (set by the background job alone, OCR engine only) may pass two pages;
# an unmarked OCR receipt keeps the synchronous two-page bound, and no other extra key is allowed.
VALIDATION = EARLIER_VALIDATION.replace(
    KEYS,
    "info-ARRAY['engine','version','status','pages','page_spans','empty_pages','mode']<>'{}'::jsonb",
).replace(
    CEILING,
    " OR (info->>'engine'='poppler-tesseract-v1' AND pages>2 AND NOT info ? 'mode')"
    " OR (info ? 'mode' AND (info->>'engine'<>'poppler-tesseract-v1' OR jsonb_typeof(info->'mode')<>'string'"
    " OR info->>'mode'<>'background'))",
)


def upgrade():
    op.execute(TABLE)
    op.execute(SEAL)
    op.execute(VALIDATION)


def downgrade():
    op.execute(REFUSE)
    op.execute("DROP TRIGGER butler_seal_ocr_job_truncate ON public.ocr_jobs")
    op.execute("DROP TRIGGER butler_seal_ocr_job ON public.ocr_jobs")
    op.execute("DROP FUNCTION public.butler_seal_ocr_job()")
    op.execute("DROP TABLE public.ocr_jobs")
    op.execute(EARLIER_VALIDATION)
