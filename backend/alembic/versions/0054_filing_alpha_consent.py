"""Spec 114: record which consent a local-folder filing request was made under.

Revision ID: 0054_filing_alpha_consent
Revises: 0053_pdf_upload_limits

The owner has approved this migration (DECISIONS.md, Spec 114). Disposable PostgreSQL evidence is
still required before merge; applying it to a non-disposable database is a separate rollout step.

It changes only ``filing_executions``: one nullable column ``folder_consent`` (a SHA-256 over the
family-alpha consent; NULL means the request was made under the allow-list pilot guard, which is what
every existing row is), the CHECK ``ck_filing_consent``, and the trigger function
``butler_filing_folder_binding`` (same trigger, no new one), which keeps the 0040 rules and adds one:
the value is sealed at insert and may only become NULL in the update that scrubs the row. No grant
changes: the runtime role already holds table-level SELECT, INSERT and UPDATE.

Downgrade refuses, changing nothing, while any value is set: dropping the column would turn a
consented request into one that looks like a pilot request.
"""

from alembic import op

revision = "0054_filing_alpha_consent"
down_revision = "0053_pdf_upload_limits"
branch_labels = None
depends_on = None

# The 0040 body, verbatim, with the consent rule between the epoch seal and the claim rule.
BINDING_HEAD = """
CREATE OR REPLACE FUNCTION public.butler_filing_folder_binding() RETURNS trigger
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
"""
CONSENT_RULE = """
  -- The consent binding is sealed; it is cleared only by the update that scrubs the row.
  IF NEW.folder_consent IS DISTINCT FROM OLD.folder_consent AND NOT (
      NEW.folder_consent IS NULL AND OLD.scrubbed_at IS NULL AND NEW.scrubbed_at IS NOT NULL) THEN
    RAISE EXCEPTION 'Filing consent binding is sealed' USING ERRCODE = '23514';
  END IF;
"""
BINDING_TAIL = """
  -- No attempt is ever claimed for a request whose authority is not the current one.
  IF NEW.destination = 'local_folder' AND NEW.attempts > OLD.attempts
      AND (NEW.folder_epoch IS NULL OR NEW.folder_epoch IS DISTINCT FROM public.butler_folder_epoch()) THEN
    RAISE EXCEPTION 'Folder filing requires the current write authority' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END; $$;
"""

UPGRADE = """
ALTER TABLE public.filing_executions ADD COLUMN folder_consent varchar(64);
ALTER TABLE public.filing_executions ADD CONSTRAINT ck_filing_consent CHECK (
  folder_consent IS NULL OR (destination = 'local_folder' AND length(folder_consent) = 64));
"""

REFUSE = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.filing_executions WHERE folder_consent IS NOT NULL) THEN
    RAISE EXCEPTION 'Refusing to downgrade: family-alpha filing requests exist'
      USING ERRCODE = '23514',
            HINT = 'Dropping the consent column would make them look like pilot requests. '
                   'Forget the documents through the product so their consent values are scrubbed.';
  END IF;
END $$;
"""


def upgrade():
    op.execute(UPGRADE)
    op.execute(BINDING_HEAD + CONSENT_RULE + BINDING_TAIL)


def downgrade():
    op.execute(REFUSE)
    op.execute(BINDING_HEAD + BINDING_TAIL)
    op.execute("""
ALTER TABLE public.filing_executions DROP CONSTRAINT ck_filing_consent;
ALTER TABLE public.filing_executions DROP COLUMN folder_consent;
""")
