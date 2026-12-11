# Spec 104 — Export the history of one document

CORE-03 / Gate 1, reduced A9. Source: the slice brief (proposed by the A8 planner, reviewed by A1 for MVP scope,
released under the owner's 11 December delegation, which this text does not treat as acceptance of the slice), [history portability](../../docs/HISTORY_PORTABILITY.md) and the current
scoped document-history contract (`POST /api/v1/documents/{id}/history`). Reconciled against main `cf352ac`
(Spec 103 merged in PR #137). Synthetic data only. This text is not a review verdict or acceptance.

## User story

From a document record, its creator takes one clearly named action and gets one file holding every revision of the
document they can read in its history: readable, machine-readable, in order, each with its original reference
(checksum and name). If the history cannot be exported completely, they get no file and a plain reason.

## Requirements

- R1. The selected active document, for its creator only, shows **Export document history**, behind the copy-limits
  acknowledgement shared with the panel's other copy-limits checkboxes. A completed export clears it. Other
  readers (shared-scope viewers) cannot read history today, so they see no action and a one-line reason.
- R2. It reads every page of the existing `POST /api/v1/documents/{id}/history` (25 revisions per page, up to
  50 revisions). Same session, CSRF, Origin, scope grant, creator-only ownership and `documents.history_read`
  audit committed before each page is released. No new route, field, permission or authority.
- R3. The result is one ZIP, `<document id>-history.zip`, with exactly two stored entries:
  - `<document id>-history.json`: `schema_version` 1, `kind` `butler-document-history`, the document id, scope,
    `current_revision`, `revision_count`, `complete: true`, `managed_copy: false`, and `items` in ascending
    revision order. Each item holds revision, operation, UTC time, the snapshot (title, filename, source
    reference, reviewed flag, SHA-256 and size of the original, text origin, line count, extraction summary for
    PDFs, derived-text checksum, extracted/source text) and an `original` reference: SHA-256, the generated
    download name for that revision, and `included: false`.
  - `<document id>-history.md`: the same revisions as readable Markdown. Stored values are inert code spans; text
    sits in a fenced block that no line of the text can close.
- R4. Completeness is checked, not assumed. A file is produced only when every page was read, every page reports
  the same `current_revision` as the open record, the revisions are exactly 1…current, every snapshot is present
  and the last one carries the record's checksum. Otherwise no file is produced and the person is told which
  case applies (changed meanwhile, forgotten, refused or unavailable).
- R5. Nothing else goes in: no original bytes (older or current), no raw upload, other documents, actor or owner
  identifiers, secrets, session data or export time. A forgotten document has no readable snapshot, so nothing is
  exported for it.
- R6. Fail closed. A refusal at any page (wrong user or scope, revoked session, missing or forgotten record,
  failed audit, service error) discards what earlier pages returned. Nothing is written.
- R7. The portability contract text says what the export is, what it omits and how an omitted original is obtained.

## Clarifications

These are the engineer's reading of the slice brief, not owner answers.

- "Machine-readable JSON as applicable" and "readable file" are met with one ZIP holding both, the convention
  Spec 103 chose, so a browser cannot block the second of two downloads.
- Only the creator can read history today, so only the creator can export it. Widening that is an authority
  decision and is not made here.
- The export is composed in the browser from the audited history reads. Each page read is audited
  (`documents.history_read`) before release; there is no separate export event (open question 1).
- Paging is not a snapshot. A change between pages shows as a different `current_revision` and refuses the export.
- The history route returns a snapshot's text, so the export contains it; that is what the creator can already read.
- Originals are referenced, not included. Each earlier version's original can be downloaded one at a time from
  the history view (raw, creator only) **only while it is retained**: the original route answers 404 when the
  stored bytes are missing, so a listed reference does not promise a download. Leaving originals out follows the
  explicit 11 December A1 scope decision for this slice; whether to include them remains open question 3.
- The 50-version cap means at most two pages; the loop stops after three requests and refuses if the end is not
  reached.

## Out of scope

Migrations, database grants, new connector, deployment, restoration procedure, real data, audit-history export
(blocked by an owner decision), bulk or multi-document export, including originals in the package, signing or
encrypting the package, widening history to shared readers, a server-side export route.

No migration or grant is needed. If the owner wants a server-side export or a distinct audit event, that is a
backend change that **awaits owner approval** and is not part of this slice.

## Open questions (not answered by the owner)

1. Should an export have its own audit event in addition to the per-page `documents.history_read` events?
2. Should shared-scope readers ever be able to export the history of a shared document?
3. Should the package include the original of every revision (up to 50 files, up to 6 MiB)?
4. Is one ZIP with JSON and Markdown the preferred form, rather than separate files?
5. Should the export carry the document's creator identifier? It currently does not.
