"""Spec 121: parent-only childcare journal tables.

Revision ID: 0057_care_journal
Revises: 0056_background_ocr_jobs

Re-threaded after beta Spec 120 (migration 0056) reached main: the former provisional gamma revision
now takes the next free number 0057 on top of 0056, with unchanged schema and grants. The owner's reply
of 22 December 2026 covers synthetic engineering and validation of this schema only; any further grant
and every real or family activation still await the owner, and the migration and grant diff awaits
independent code review. The author could not run PostgreSQL; the hosted CI run 51324781337 at head
724b8df executed the migration and the care PostgreSQL tests (11 tests, 0 skipped in the integration
suite) on a disposable PostgreSQL, which is evidence of behaviour, not owner approval of the migration.

Spec 121 C4 (void and explicit clearing) edits this unmerged migration in place: the source CHECK
gains ``typed_void`` and the revision guard gains the three void rules above. The grants are unchanged.
This change awaits owner approval like the rest of the schema.

Schema only. Five tables (see specs/121-childcare-journal-foundation/storage.md), CHECK constraints in
place of enum types, and four trigger functions:

* ``butler_care_journal_guard``: the journal timezone must be a known IANA name;
* ``butler_care_revision_guard``: a revision belongs to an existing entry, carries the entry's type and
  is exactly the next number; a ``typed_void`` revision (and only that source) is marked ``voided`` in
  its snapshot with a reason of 1 to 200 characters, and a voided entry takes no further revision;
* ``butler_care_pointer_guard`` (deferred constraint trigger on entries and revisions): at commit the
  entry's ``current_revision`` is the greatest revision;
* ``butler_care_receipt_guard``: a receipt lists distinct entry ids that all belong to its journal.

Provisioning of journals and members is not part of the migration. The runtime grants are added in
``app.runtime_role`` (SELECT on journals and members; SELECT, INSERT and UPDATE of ``current_revision``
on entries; SELECT, INSERT on revisions and receipts).

Downgrade refuses, changing nothing, while any of the five tables holds a row; otherwise it drops the
tables and functions.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0057_care_journal"
down_revision = "0056_background_ocr_jobs"
branch_labels = None
depends_on = None

TYPES = (
    "feeding",
    "diaper",
    "sleep",
    "hygiene",
    "medicine",
    "observation",
    "temperature",
    "symptom",
    "mood",
    "growth",
    "milestone",
    "vaccine",
    "appointment",
)
TYPES_SQL = ",".join(f"'{name}'" for name in TYPES)
OCCURRENCE = (
    "(occurrence_precision='exact' AND occurred_at IS NOT NULL AND occurred_on IS NULL) "
    "OR (occurrence_precision='date_only' AND occurred_at IS NULL AND occurred_on IS NOT NULL) "
    "OR (occurrence_precision='unknown' AND occurred_at IS NULL AND occurred_on IS NULL)"
)
TABLES = (
    "care_confirmation_receipts",
    "care_entry_revisions",
    "care_entries",
    "care_journal_members",
    "care_journals",
)
FUNCTIONS = (
    "butler_care_receipt_guard",
    "butler_care_pointer_guard",
    "butler_care_revision_guard",
    "butler_care_journal_guard",
)

JOURNAL_GUARD = """
CREATE FUNCTION public.butler_care_journal_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_timezone_names n WHERE n.name = NEW.timezone) THEN
    RAISE EXCEPTION 'Care journal timezone is not a known IANA name' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$
"""
REVISION_GUARD = """
CREATE FUNCTION public.butler_care_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  head_type text;
  newest integer;
BEGIN
  SELECT e.entry_type INTO head_type FROM public.care_entries e
    WHERE e.journal_id = NEW.journal_id AND e.entry_id = NEW.entry_id;
  IF head_type IS NULL THEN
    RAISE EXCEPTION 'Care revision needs its entry' USING ERRCODE = '23503';
  END IF;
  IF NEW.snapshot ->> 'type' IS DISTINCT FROM head_type THEN
    RAISE EXCEPTION 'Care revision must keep the entry type' USING ERRCODE = '23514';
  END IF;
  SELECT coalesce(max(r.revision), 0) INTO newest FROM public.care_entry_revisions r
    WHERE r.journal_id = NEW.journal_id AND r.entry_id = NEW.entry_id;
  IF NEW.revision <> newest + 1 THEN
    RAISE EXCEPTION 'Care revisions must be consecutive' USING ERRCODE = '23514';
  END IF;
  IF (NEW.source = 'typed_void') IS DISTINCT FROM coalesce(NEW.snapshot -> 'voided' = 'true'::jsonb, false) THEN
    RAISE EXCEPTION 'Only a void revision is marked voided' USING ERRCODE = '23514';
  END IF;
  IF NEW.source = 'typed_void' AND (
       jsonb_typeof(NEW.snapshot -> 'void_reason') IS DISTINCT FROM 'string'
       OR char_length(btrim(NEW.snapshot ->> 'void_reason')) NOT BETWEEN 1 AND 200) THEN
    RAISE EXCEPTION 'A void revision carries a reason' USING ERRCODE = '23514';
  END IF;
  IF EXISTS (SELECT 1 FROM public.care_entry_revisions r
             WHERE r.journal_id = NEW.journal_id AND r.entry_id = NEW.entry_id
               AND r.source = 'typed_void') THEN
    RAISE EXCEPTION 'A voided care entry takes no further revision' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END
$$
"""
POINTER_GUARD = """
CREATE FUNCTION public.butler_care_pointer_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  pointer integer;
  newest integer;
BEGIN
  SELECT e.current_revision INTO pointer FROM public.care_entries e
    WHERE e.journal_id = NEW.journal_id AND e.entry_id = NEW.entry_id;
  SELECT max(r.revision) INTO newest FROM public.care_entry_revisions r
    WHERE r.journal_id = NEW.journal_id AND r.entry_id = NEW.entry_id;
  IF pointer IS DISTINCT FROM newest THEN
    RAISE EXCEPTION 'Care entry must point at its newest revision' USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END
$$
"""
RECEIPT_GUARD = """
CREATE FUNCTION public.butler_care_receipt_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF jsonb_typeof(NEW.entry_ids) IS DISTINCT FROM 'array' OR jsonb_array_length(NEW.entry_ids) = 0 THEN
    RAISE EXCEPTION 'A care receipt lists its confirmed entries' USING ERRCODE = '23514';
  END IF;
  IF EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.entry_ids) AS x(v)
             WHERE jsonb_typeof(x.v) IS DISTINCT FROM 'string') THEN
    RAISE EXCEPTION 'Care receipt entry ids must be strings' USING ERRCODE = '23514';
  END IF;
  IF (SELECT count(DISTINCT x.v) FROM jsonb_array_elements_text(NEW.entry_ids) AS x(v))
       <> jsonb_array_length(NEW.entry_ids) THEN
    RAISE EXCEPTION 'Care receipt entry ids must be distinct' USING ERRCODE = '23514';
  END IF;
  IF EXISTS (SELECT 1 FROM jsonb_array_elements_text(NEW.entry_ids) AS x(v)
             WHERE NOT EXISTS (SELECT 1 FROM public.care_entries e
                               WHERE e.journal_id = NEW.journal_id AND e.entry_id = x.v::uuid)) THEN
    RAISE EXCEPTION 'Care receipt entries must belong to its journal' USING ERRCODE = '23503';
  END IF;
  RETURN NEW;
END
$$
"""
REFUSE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.care_journals)
     OR EXISTS (SELECT 1 FROM public.care_journal_members)
     OR EXISTS (SELECT 1 FROM public.care_entries)
     OR EXISTS (SELECT 1 FROM public.care_entry_revisions)
     OR EXISTS (SELECT 1 FROM public.care_confirmation_receipts) THEN
    RAISE EXCEPTION 'Refusing to downgrade: childcare journal rows exist'
      USING ERRCODE = '23514',
            HINT = 'Journal records are append-only. Remove them only through separately authorized '
                   'database access, then downgrade again.';
  END IF;
END
$$
"""


def upgrade():
    uid, ts = sa.Uuid(as_uuid=True), sa.DateTime(timezone=True)
    op.create_table(
        "care_journals",
        sa.Column("id", uid, primary_key=True),
        sa.Column("subject_id", uid, nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("created_at", ts, nullable=False),
        sa.CheckConstraint("length(timezone) BETWEEN 1 AND 64", name="ck_care_journal_timezone"),
    )
    op.create_table(
        "care_journal_members",
        sa.Column("journal_id", uid, sa.ForeignKey("care_journals.id"), primary_key=True),
        sa.Column("user_id", uid, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("granted_at", ts, nullable=False),
        sa.Column("ended_at", ts),
        sa.CheckConstraint(
            "(active AND ended_at IS NULL) OR (NOT active AND ended_at IS NOT NULL)",
            name="ck_care_member_state",
        ),
    )
    op.create_table(
        "care_entries",
        sa.Column("journal_id", uid, sa.ForeignKey("care_journals.id"), primary_key=True),
        sa.Column("entry_id", uid, primary_key=True),
        sa.Column("entry_type", sa.String(16), nullable=False),
        sa.Column("occurrence_precision", sa.String(12), nullable=False),
        sa.Column("occurred_at", ts),
        sa.Column("occurred_on", sa.Date),
        sa.Column("actor_id", uid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("confirmed_at", ts, nullable=False),
        sa.Column("current_revision", sa.Integer, nullable=False),
        sa.CheckConstraint(f"entry_type IN ({TYPES_SQL})", name="ck_care_entry_type"),
        sa.CheckConstraint(OCCURRENCE, name="ck_care_entry_occurrence"),
        sa.CheckConstraint("current_revision >= 1", name="ck_care_entry_revision"),
    )
    op.create_index("ix_care_entry_confirmed", "care_entries", ["journal_id", "confirmed_at"])
    op.create_table(
        "care_entry_revisions",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("entry_id", uid, primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("actor_id", uid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("revised_at", ts, nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("occurrence_precision", sa.String(12), nullable=False),
        sa.Column("occurred_at", ts),
        sa.Column("occurred_on", sa.Date),
        sa.Column("occurrence_source", sa.String(12), nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.ForeignKeyConstraint(
            ["journal_id", "entry_id"],
            ["care_entries.journal_id", "care_entries.entry_id"],
            name="fk_care_revision_entry",
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.CheckConstraint("revision >= 1", name="ck_care_revision_positive"),
        sa.CheckConstraint(
            "source IN ('typed_entry','typed_merge','typed_correction','typed_void')",
            name="ck_care_revision_source",
        ),
        sa.CheckConstraint(
            "occurrence_source IN ('entry_time','explicit','correction')",
            name="ck_care_revision_occurrence_source",
        ),
        sa.CheckConstraint(OCCURRENCE, name="ck_care_revision_occurrence"),
    )
    op.create_index(
        "ix_care_revision_occurred_at", "care_entry_revisions", ["journal_id", "occurred_at"]
    )
    op.create_index(
        "ix_care_revision_occurred_on", "care_entry_revisions", ["journal_id", "occurred_on"]
    )
    op.create_foreign_key(
        "fk_care_entry_current_revision",
        "care_entries",
        "care_entry_revisions",
        ["journal_id", "entry_id", "current_revision"],
        ["journal_id", "entry_id", "revision"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_table(
        "care_confirmation_receipts",
        sa.Column("journal_id", uid, primary_key=True),
        sa.Column("parent_id", uid, primary_key=True),
        sa.Column("submission_key", sa.String(64), primary_key=True),
        sa.Column("payload_digest", sa.CHAR(64), nullable=False),
        sa.Column("entry_ids", JSONB, nullable=False),
        sa.Column("confirmed_at", ts, nullable=False),
        sa.ForeignKeyConstraint(
            ["journal_id", "parent_id"],
            ["care_journal_members.journal_id", "care_journal_members.user_id"],
            name="fk_care_receipt_member",
        ),
        sa.CheckConstraint("length(submission_key) BETWEEN 8 AND 64", name="ck_care_receipt_key"),
        sa.CheckConstraint("length(payload_digest)=64", name="ck_care_receipt_digest"),
    )
    for statement in (JOURNAL_GUARD, REVISION_GUARD, POINTER_GUARD, RECEIPT_GUARD):
        op.execute(statement)
    op.execute(
        "CREATE TRIGGER butler_care_journal_guard BEFORE INSERT OR UPDATE OF timezone "
        "ON public.care_journals FOR EACH ROW EXECUTE FUNCTION public.butler_care_journal_guard()"
    )
    op.execute(
        "CREATE TRIGGER butler_care_revision_guard BEFORE INSERT ON public.care_entry_revisions "
        "FOR EACH ROW EXECUTE FUNCTION public.butler_care_revision_guard()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER butler_care_pointer_entries AFTER INSERT OR UPDATE "
        "ON public.care_entries DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION public.butler_care_pointer_guard()"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER butler_care_pointer_revisions AFTER INSERT "
        "ON public.care_entry_revisions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION public.butler_care_pointer_guard()"
    )
    op.execute(
        "CREATE TRIGGER butler_care_receipt_guard BEFORE INSERT ON public.care_confirmation_receipts "
        "FOR EACH ROW EXECUTE FUNCTION public.butler_care_receipt_guard()"
    )


def downgrade():
    op.execute(REFUSE)
    op.drop_constraint("fk_care_entry_current_revision", "care_entries", type_="foreignkey")
    for table in TABLES:
        op.drop_table(table)
    for function in FUNCTIONS:
        op.execute(f"DROP FUNCTION public.{function}()")
