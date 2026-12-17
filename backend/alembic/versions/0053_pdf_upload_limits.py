"""Spec 112: let a PDF original and its local-folder filing be larger than 128 KiB, up to 8 MiB.

DRAFT. This migration awaits the owner's migration decision; it must not be applied to a
non-disposable database or merged before that decision.

Only two CHECK constraints change, each in exactly one number (131072 becomes 8388608):
``document_records.ck_document_content`` (``byte_size``) and ``filing_executions.ck_filing_folder``
(``folder_size``). No table, column, trigger, function, role or grant changes, and no row is touched:
every existing row is at most 131072 bytes and satisfies the wider constraints.

Downgrade refuses, changing nothing, while any document size, stored original or folder filing size
exceeds 131072, because the earlier constraints cannot hold those rows and they must not be deleted
or truncated silently. Filing deletion is sealed, so a large filing keeps the downgrade refused.
"""

from alembic import op

revision = "0053_pdf_upload_limits"
down_revision = "0052_needs_choice_undo"
branch_labels = None
depends_on = None

OLD = 131072
NEW = 8388608

# The exact expressions of 0052 (backend/app/models.py), with the bound written as @LIMIT@.
DOCUMENT = "(state='active' AND title IS NOT NULL AND length(trim(title)) BETWEEN 1 AND 160 AND filename IS NOT NULL AND source_reference IS NOT NULL AND length(trim(source_reference)) BETWEEN 1 AND 512 AND content_text IS NOT NULL AND length(content_text) BETWEEN 0 AND 32000 AND sha256 IS NOT NULL AND length(sha256)=64 AND byte_size IS NOT NULL AND byte_size BETWEEN 1 AND @LIMIT@ AND reviewed IS NOT NULL AND ((extraction_json IS NULL AND length(content_text)>=1) OR (extraction_json IS NOT NULL AND (reviewed=false OR extraction_json ->> 'status'='ready'))) AND ((ingest_key IS NULL AND ingest_hash IS NULL) OR (ingest_key IS NOT NULL AND ingest_hash IS NOT NULL AND length(ingest_hash)=64))) OR (state='forgotten' AND title IS NULL AND filename IS NULL AND source_reference IS NULL AND content_text IS NULL AND sha256 IS NULL AND byte_size IS NULL AND reviewed IS NULL AND extraction_json IS NULL AND ingest_hash IS NULL)"
FOLDER = "(destination='synthetic' AND folder_root_id IS NULL AND folder_proof IS NULL AND folder_target IS NULL AND folder_sha256 IS NULL AND folder_size IS NULL) OR (destination='local_folder' AND folder_root_id IS NOT NULL AND length(folder_root_id)=36 AND (folder_proof IS NULL OR length(folder_proof)=64) AND (folder_sha256 IS NULL OR length(folder_sha256)=64) AND (folder_size IS NULL OR folder_size BETWEEN 1 AND @LIMIT@) AND (attempts=0 OR folder_proof IS NOT NULL))"


def _constrain(limit):
    op.drop_constraint("ck_document_content", "document_records")
    op.create_check_constraint(
        "ck_document_content", "document_records", DOCUMENT.replace("@LIMIT@", str(limit))
    )
    op.drop_constraint("ck_filing_folder", "filing_executions")
    op.create_check_constraint(
        "ck_filing_folder", "filing_executions", FOLDER.replace("@LIMIT@", str(limit))
    )


def upgrade():
    _constrain(NEW)


def downgrade():
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM public.document_records WHERE byte_size > 131072)
            OR EXISTS (
              SELECT 1 FROM public.document_versions WHERE octet_length(original_bytes) > 131072
            )
            OR EXISTS (SELECT 1 FROM public.filing_executions WHERE folder_size > 131072) THEN
            RAISE EXCEPTION 'Refusing to downgrade: originals or filings above 128 KiB exist'
              USING HINT = 'Forget those documents through the product so their sizes and originals '
                           'are cleared. A filing above 128 KiB is sealed and cannot be removed.';
          END IF;
        END
        $$
        """
    )
    _constrain(OLD)
