# Spec 103 — Export a document's original with a checksum

CORE-03 / Gate 1, reduced A9. Source: the slice brief (proposed by the slice planner, reviewed for MVP scope, released by
standing delegation), [history portability](../../docs/HISTORY_PORTABILITY.md) and the existing document/original
contract. Synthetic data only. This text is not a review verdict or acceptance.

## User story

From a document record, an authorized person takes one clearly named action and gets a single file holding the stored
original, byte for byte, plus its SHA-256 checksum in a form standard tools can check.

## Requirements

- R1. The selected active document shows an action **Export original with checksum**, behind a copy-limits
  acknowledgement. The section has its own checkbox, but its state is shared with the panel's other copy-limits
  checkboxes, so ticking any of them enables the export. A completed export clears it.
- R2. The action exports the **current revision** of the selected document only.
- R3. It uses the existing `POST /api/v1/documents/{id}/original` read: same session, CSRF, Origin, scope grant, private
  ownership, `expected_revision` freshness and `documents.original_exported` audit committed before release. No new
  route, field, permission or authority.
- R4. The result is one ZIP file, `<document id>-v<revision>-original-with-checksum.zip`, with exactly two entries:
  - `<document id>-v<revision>.txt` or `.pdf`: the stored bytes, unchanged (stored, not compressed);
  - `SHA256SUMS`: one line, `<sha256 hex>  <that entry name>`, checkable with `shasum -a 256 -c SHA256SUMS`.
- R5. Nothing else goes in the package: no title, uploaded filename, source reference, owner, scope, extracted text or
  export time.
- R6. Fail closed. No file is produced when the server refuses (wrong user or scope, forgotten document, missing stored
  original, stale revision, failed audit), or when the received bytes do not hash to both the version checksum and the
  checksum shown on the record.

## Clarifications

These are the engineer's reading of the slice brief, not owner answers.

- "Package" is read as one downloadable file, so the original and its checksum cannot be separated by a browser blocking
  a second download.
- The "minimum manifest" is the checksum and entry name. The document id and revision are carried by the names.
- Markdown originals keep the existing generated `.txt` download name; the bytes are unchanged.
- Older versions stay downloadable (raw, owner only) from document history; they get no package in this slice.
- A shared-scope reader who may already download the current original may export it. Authority is unchanged.
- The existing **Download current original** button is left as it is.

## Out of scope

Migrations, database grants, new connector, deployment, restoration procedure, inbox journey changes, full history
export (stays an MVP follow-up), bulk or multi-document export, signing or encrypting the package.

No migration or grant is needed, so none awaits approval.

## Open questions (not answered by the owner)

1. Should older versions also be exportable with a checksum?
2. Should a package export have its own audit event, distinct from a plain original download? Today both record
   `documents.original_exported`.
3. Should the package carry the uploaded filename or title? It currently does not, to avoid private leakage.
4. Is a ZIP the preferred form, rather than two separate files?
