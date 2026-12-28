# Spec 121 S1 — Parent-only journal export

Slice of the childcare journal ([../121-childcare-journal-foundation/spec.md](../121-childcare-journal-foundation/spec.md)). Source: the slice brief for task t_e920266a, taken from the slice planner's plan for Q5 (S1 only), released under the owner's standing delegation. This text does not treat that as owner acceptance. Based on `main` at `21bd513`. Synthetic data only; no family data.

## What the slice brief asks for

One export action in the existing journal screen; a deterministic, authenticated download; the existing parent-membership and CSRF gates; a content-free audit row; an explicit refusal after a parent's access is revoked. Coverage for refused access, for exclusion of draft text and for deterministic output. No migration, no grants, no delete, no deployment, no push.

Not in this slice: erase (S2), the recovery guard (S3), retention, any import. The runtime role still cannot delete anything.

## Clarifications

- Q: who may export? A: exactly who may already read the journal. `member_allowed` (the `parents_child` scope **and** an active membership of that journal) through the same `authority` gate as every other care route: session cookie, `X-CSRF-Token`, exact Origin, `unsafe=True`. Household access and `technical_admin` give nothing. Every refusal is the same 403 `{"detail":"Access denied"}`.
- Q: what is in the file? A: the journal id and timezone; every confirmed entry (voided ones included, marked) with its full revision history exactly as the history route shows it (source, author display name, time, occurrence, values, note, void reason); and the confirmation receipts (submission key, parent display name, confirmation time, entry ids). The receipt payload digest is left out. A draft is stateless and never stored, so draft text cannot be in the file; a test confirms it with a reviewed-but-unsaved marker.
- Q: voided entries? A: included, marked `voided`, with their void reason, because the history routes already show them to either parent. Open question Q9 of the foundation spec (how voided data is exported or erased) is not answered by this; it is a consequence of the reading rule above.
- Q: deterministic? A: yes. Canonical JSON (sorted keys, no spaces, UTF-8, one trailing newline), entries ordered by confirmation time then id, revisions by number, receipts by time, parent, key. The file carries no export time, so two exports of unchanged data are byte-identical, whichever parent asks and whenever. Any new confirmed entry or correction changes it.
- Q: how does it behave next to a revocation? A: the export takes the same per-journal lock as a confirmation (`authority(write=True)`), so on PostgreSQL a revocation committed first makes a waiting export a 403. Reads such as the timeline do not take the lock; the export does because it is the one action that hands out the whole journal. On SQLite the lock is a no-op (single writer).
- Q: audit? A: one `care.journal_exported` row on success: journal id as entity, scope `parents_child`, counts of entries, revisions and receipts, and the SHA-256 of the file. No entry ids, values, notes, names or text. It is written in the request transaction and committed before the file is released; a failed audit write returns 503 and no file. Refusals use the existing `care.access_denied` / session / CSRF rows.
- Q: file name and headers? A: `Content-Disposition: attachment; filename="butler-care-journal-<journal id>.json"`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `application/json`. The browser builds its own file name from the validated journal id and does not trust the header.
- Q: size? A: not capped; one journal of two parents is small. A cap or paging is a later decision if a journal ever grows large (see open questions).

## Requirements

- R1. `POST /api/v1/care/export` with body `{"journal_id": <uuid>}` and no other field (extra fields are a 422).
- R2. Gate, audit and failure behaviour as in the clarifications; the response is the file or the usual refusal.
- R3. File content as above; nothing outside the five existing `care_*` tables and the user display names already shown on the timeline.
- R4. The journal screen has one "Export journal" button that downloads the file and says it holds no unsaved text. The client keeps the exact bytes, checks only the format and the journal id, and stores nothing in browser storage.
- R5. The new route is listed in the route inventory (`tests/mvp_leakage_inventory.py`) with the access tests that cover it, and in the history/portability matrix as outside the spec 089 registry.
- R6. No migration, no change to `app/runtime_role.py`, no new grant, no DELETE, no change to the operator functions.

## Database changes and grants

None. No migration and no grant is made or proposed, so nothing awaits owner approval for this slice. The export only SELECTs from the five tables the runtime role already reads, and writes one `audit_events` row like every other care route. The erase path (S2) and the recovery guard (S3) are a different matter: their mechanism and marker location are owner decisions that have not been made (below); nothing for them is built here.

## Open questions (not answered by the owner)

1. Erase mechanism, durable erase marker location and who runs operator erase commands (S2/S3 and the runbook): unanswered; not built here.
2. Whether the export should name the parents (display names are included now, because the history already shows them to both parents).
3. Whether voided entries and their reasons belong in the export (included now; foundation Q9).
4. Where the exported file may be kept and for how long: this application does not manage the downloaded copy; the screen only says to keep it private. Retention of the journal itself (Q5) is unanswered.
5. A size limit or paging, should a journal ever become large.
6. Whether an export should be limited to one parent at a time or require a recent sign-in: not asked for; not done.
7. The foundation questions Q1–Q4, Q6–Q8 stay open; none blocks this slice.
