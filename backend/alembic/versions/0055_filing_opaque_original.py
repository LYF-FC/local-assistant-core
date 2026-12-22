"""Spec 119: let the filing seal admit the unchanged original of a copy-restricted PDF.

Revision ID: 0055_filing_opaque_original
Revises: 0054_filing_alpha_consent

The owner approved this migration (A1 thread, after the review of design commit 4ba59dd). Disposable
PostgreSQL evidence is still required before merge; applying it to a non-disposable database is a separate
rollout step.

It replaces one function, ``butler_seal_filing()``, with the 0039 body (still current: 0053 did not touch it)
whose INSERT rule accepts a second kind of request next to the unchanged invoice rule: a family-alpha folder
request for an active document of the same owner and scope, at exactly the request's source revision, whose
extraction status is ``encrypted``, which is not reviewed and has no reviewed invoice review, and whose
destination key is the hash of the path derived from the document id (``invoices/originals/<id>.pdf``).
The UPDATE branch, every other rule and the trigger itself are unchanged. No table, column, role or grant
changes: the runtime role already holds table-level SELECT, INSERT and UPDATE.

Downgrade refuses, changing nothing, while any filing exists that carries a consent value and the derived
original key: the older function would not have admitted it. Rows that were scrubbed (their key is gone)
do not block.
"""

import importlib.util
from pathlib import Path

from alembic import op

revision = "0055_filing_opaque_original"
down_revision = "0054_filing_alpha_consent"
branch_labels = None
depends_on = None


def _previous():
    """The 0039 function text, taken from its migration so the downgrade restores exactly it."""
    path = Path(__file__).with_name("0039_filing_local_folder.py")
    spec = importlib.util.spec_from_file_location("migration_0039_filing_local_folder", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.GUARD


PREVIOUS_GUARD = _previous()

# The key an original's destination must have: the same sha256 over scope, colon and canonical path that
# the application stores. The path is lower case, so the lower-case UUID text needs no further folding.
ORIGINAL_KEY = "encode(sha256(convert_to(NEW.scope_key||':'||'invoices/originals/'||d.id::text||'.pdf','UTF8')),'hex')"

OPAQUE_RULE = f"""OR (NEW.destination='local_folder' AND NEW.folder_consent IS NOT NULL AND EXISTS(
        SELECT 1 FROM public.document_records d
        WHERE d.id=NEW.document_id AND d.owner_id=NEW.owner_id AND d.scope_key=NEW.scope_key
          AND d.state='active' AND d.revision=NEW.source_revision AND d.reviewed IS NOT TRUE
          AND d.extraction_json->>'status'='encrypted'
          AND NOT EXISTS(SELECT 1 FROM public.invoice_reviews r WHERE r.document_id=d.id AND r.state='reviewed')
          AND {ORIGINAL_KEY}=NEW.destination_key))"""

OLD_HEAD = "IF NOT EXISTS(SELECT 1 FROM public.invoice_reviews r"
NEW_HEAD = "IF NOT (EXISTS(SELECT 1 FROM public.invoice_reviews r"
OLD_TAIL = "AND (r.data->'filing_plan'->>'approved_revision')::int=NEW.plan_revision) THEN"
NEW_TAIL = (
    "AND (r.data->'filing_plan'->>'approved_revision')::int=NEW.plan_revision)\n      "
    + OPAQUE_RULE
)
NEW_TAIL += ") THEN"

assert PREVIOUS_GUARD.count(OLD_HEAD) == 1 and PREVIOUS_GUARD.count(OLD_TAIL) == 1
GUARD = PREVIOUS_GUARD.replace(OLD_HEAD, NEW_HEAD).replace(OLD_TAIL, NEW_TAIL)

REFUSE = """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.filing_executions f
      WHERE f.destination='local_folder' AND f.folder_consent IS NOT NULL
        AND f.destination_key=encode(sha256(convert_to(f.scope_key||':'||'invoices/originals/'||f.document_id::text||'.pdf','UTF8')),'hex')) THEN
    RAISE EXCEPTION 'Refusing to downgrade: original-filing requests exist'
      USING ERRCODE = '23514',
            HINT = 'The older seal would not have admitted them. Forget the documents through the product '
                   'so their requests are scrubbed.';
  END IF;
END $$;
"""


def upgrade():
    op.execute(GUARD)


def downgrade():
    op.execute(REFUSE)
    op.execute(PREVIOUS_GUARD)
