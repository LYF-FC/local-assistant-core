# Proposal (not implemented, awaiting owner approval): keeping the original note source

Nothing below is a migration, a grant or code. The import slice of [spec.md](spec.md) keeps no copy of the uploaded file. This is the smallest change that would let a parent-only, immutable source exist next to the five reviewed tables. It needs an Alembic revision after `0057_care_journal` and a new runtime grant, so it is the owner's decision (spec question Q9), followed by independent review.

## Schema

| Item | Definition |
|---|---|
| `care_import_sources` | Primary key `(journal_id, source_id)`; `source_sha256 CHAR(64)`, unique per journal; `byte_size` 1..2097152; `original BYTEA` (the `.docx` bytes); `extracted_text TEXT`; `uploaded_by` FK users; `uploaded_at`. Foreign key to `care_journals`. |
| `care_entry_revisions.source` CHECK | Add `'note_import'` and `'note_merge'`. The migration drops and recreates the CHECK; existing rows are unaffected. |
| Trigger | `butler_care_source_guard BEFORE INSERT`: the uploader is an active member of the journal at insert time. |
| Provenance | `snapshot.provenance.source_sha256` already carries the join key; a deferred check that it names a stored source is optional. |

## Grants (runtime role)

| Table | Privilege | Reason |
|---|---|---|
| `care_import_sources` | SELECT, INSERT | Store once, read back for the parent-only view. No UPDATE, no DELETE, no TRUNCATE. |

No function grant and no change to existing grants. The runtime role must remain unable to alter or delete a stored source.

## Negative tests the proposal would require (disposable PostgreSQL, real restricted login)

1. Runtime `UPDATE`, `DELETE` and `TRUNCATE` on `care_import_sources` each fail; so does an `INSERT` for a journal the uploader is not an active member of.
2. A duplicate `(journal_id, source_sha256)` insert fails and the confirmation answers as a replay, not an error.
3. A household-only user, a `technical_admin`-only user, a member of another journal and a revoked member each get the same 403 on any route that returns source metadata; counts and sizes are not revealed.
4. The source and its text are absent from search, memory, answers, audit metadata and any export (extend the existing isolation tests).
5. A `byte_size` that does not match `original`, an empty file and a file over the cap are refused by CHECK.
6. Downgrade refuses while the table holds a row, as for the five existing tables; the restoration rehearsal reconciles with current identity authority so a revoked parent does not regain access.
7. Revision `source='note_import'` is accepted only with a snapshot carrying `provenance.kind='note_import'`.

## Request size (spec question Q16)

Today the file travels twice (preview and confirmation) inside a JSON body, and the general proxy bound is 64 KB. The fix slice since gave the two import routes a dedicated 1 MiB bound (a 512 KiB file), see spec item 8 and Q16. With the table above, the file would be uploaded once to a source row and the confirmation would name the source id, which removes the repeat. If the owner prefers to keep the stateless design instead, the alternative is a dedicated proxy handle like the Spec 112 upload route, scoped to the two `POST /api/v1/care/import/` routes. That alternative is what the fix slice implemented in the proxy configuration file, with a 1 MiB bound rather than 3 MiB; the table above still awaits owner approval and is not applied.

## Open points for the owner

Retention and forgetting (the table would be append-only for the application), whether the extracted text may exist next to the original, backup and restore handling, and the family provisioning procedure.
