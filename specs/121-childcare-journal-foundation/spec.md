# Spec 121 — Parent-only childcare journal foundation (v0.0.3γ)

Draft based on the owner's γ briefing. Base: `c677e5c488c26c80e04f1d4c11ab7923288632da`. Related register entries: CARE-01 through CARE-05. Use synthetic data for engineering. Preserve the existing `parents_child` boundary.

## First implementation slice

The owner approved synthetic implementation and validation of the dedicated journal schema and parent-only access rules on 22 December 2026. Implement the typed phone journey first. One screen contains the daily timeline, latest entry, one text input and inline review for proposed events. Confirm or resolve possible duplicates before saving, preserve optional values and explicit times, and make both confirmed parent contributions visible to the permitted parents. Use the existing identity and audit mechanisms and the minimum grants in [storage.md](storage.md).

This authorization covers the first migration and narrowly scoped grants for this design. Use isolated synthetic data and exercise the real restricted PostgreSQL role and mobile browser. Voice, the historical note, shared reminders and family deployment have their own implementation and activation checks.

## Parent journey

Both parents use the same mobile web journal over the VPN. A parent writes or speaks in the selected language (French, Spanish or English). Butler proposes one or more structured events, asks short event-specific follow-ups where useful, and shows a quick review before the parent saves. Detail fields are optional. A missing value stays unknown. The occurrence time defaults to entry time and an explicit time or correction overrides it. Record both occurrence and entry times with provenance.

The landing view shows today's timeline and the last logged event. Include feeding and milk, foods and ingredients, diaper changes, sleep, hygiene and skin care, vitamins and medicine, observations, temperature and symptoms, mood, growth, milestones, vaccines and appointments. A compact visual summary can provide a second view over the same timeline; it uses the same underlying records.

When the second parent saves a likely duplicate, ask whether it is the same event. If confirmed, complete the existing event using the supplied details and preserve both contributions. If it is different, retain both events. Show conflicting values for review before merging. Corrections preserve history.

## One-screen phone experience

Daily use happens on one phone screen over VPN. Keep today's timeline, the latest event, shared reminders, one text input and one voice control together. Parents can describe several events in one entry. Butler fills the structured details in the draft and shows a compact inline review with one Save action for confirmed entries. Optional detail fields stay out of the default flow and are editable inline when needed. A concise report with no ambiguity can be saved without filling a form or choosing event categories.

Ask a short inline question when the answer would clarify an event, resolve a likely duplicate, or let the parent safely confirm a medicine instruction. Optional follow-ups are easy to skip and the missing details remain unknown. If one item in a batch needs a decision, the parent can save the clear items and leave the unresolved item in review. Show correction, duplicate choices and reminder actions inline. Open history, archive review and product instruction management on demand without replacing the daily capture flow.

## Private historical import

Support the entire supplied note. Keep the original in the parent-only archive and place clearly child-related entries on the historical timeline. Queue ambiguous entries for parent review, including uncertain subject, date, time or meaning. Parent-only entries stay in the original. Confirmed historical food entries count toward food history. Never use historical medicine entries to create or activate a new reminder without a parent-confirmed instruction and a current applicable event.

## Shared reminders and health records

Reminders are in-app and visible to both parents. Clearing a reminder clears it for both and is distinct from recording an administration. A confirmed vitamin administration clears that day's reminder for both. When a medicine lacks a verified product instruction, record the reported administration and ask the parent to create the instruction. Both parents can manage and verify instructions. A saved verified default amount is shown in review with its provenance. Missing values stay unknown. Present a next eligible time only from the applicable verified instruction and confirmed last administration. This is a timing display, with no autonomous prescribing, dose changes, or administration. Keep instruction edits, administration events and reminder actions auditable and distinct.

## Food follow-ups

A new food at lunch is due again at the second lunch after the first offer. Recognize lunch from a proper meal with protein after breakfast and ask when unclear. Mixed dishes count by ingredient. Offering counts as tasting in both follow-ups and food history, preserving an explicit quantity or observation when supplied. A possible reaction pauses follow-ups until either parent explicitly resumes them. Show up to five previously eaten foods ordered by oldest recorded serving. An exclusion lasts until a parent brings that food back.

## Slice brief: typed one-screen journal foundation

The slice brief comes from the slice planner and was released by standing delegation. The owner's reply of 22 December 2026 ("I approve", recorded in the planner receipt `spec121/owner-approval-2026-12-22.md`) covers synthetic engineering and validation of this slice only. This section is the implementation contract for that slice; the sections above remain the wider γ intent.

In the slice:

- one mobile screen: today's timeline, the latest entry, one text input, an inline review of the proposed events and one Save action;
- typed capture with a deterministic local proposer (no model call, no network, no audio), producing proposals that the server treats as untrusted until the parent confirms;
- confirmed events with typed, optional values; omitted values stay unknown; explicit times and date-only or unknown occurrence are preserved;
- parent-only access: an active `parents_child` grant **and** an active membership of the specific journal, rechecked inside the confirming transaction; neither household access nor `technical_admin` gives visibility;
- duplicate handling bound to a candidate id and revision (same → merge supplied fields, different → keep both, stale → ask again), with conflict review before a merge;
- corrections that append revisions and keep history, guarded by an expected revision;
- idempotent confirmation by submission key with a payload digest;
- the five tables, constraints and minimum runtime grants of [storage.md](storage.md), plus operator provisioning and revocation functions that are not reachable from the web API.

Not in the slice: voice, the historical note and any import, shared or in-app reminders, product instructions and administration timing, food follow-ups, the visual summary view, search or answer integration (journal content must stay out of both), model-assisted proposals, real family data, deployment and any installation activation.

## Clarifications (this slice)

Settled by the slice brief or the design documents:

1. **Who may read or write.** Session, CSRF and exact Origin as in the other routes; then `parents_child` in the caller's current scopes and an active row in `care_journal_members`. Every denial is the same 403 `Access denied`; an unknown or foreign entry id is a 404 only after access to the named journal has been proved.
2. **Revocation.** Operator revocation and runtime confirmation take the same exclusive transaction advisory lock (namespace `1508311`, second key from SHA-256 of the journal UUID). After the lock is held the confirmation re-reads membership and the `parents_child` grant, so a revocation committed first always wins. Reads re-check on each request without the lock.
3. **Time.** `entered_at` is the server's confirmation time. Occurrence defaults to it (source `entry_time`); an explicit time or a correction overrides it (`explicit`, `correction`). Date-only and unknown occurrence are explicit precisions; no instant is invented. Only appointments may lie in the future (more than 5 minutes ahead is refused for other types).
4. **Timeline.** The day is the journal timezone's local day. Exact entries are listed by occurrence time, date-only entries on their date, and unknown-precision entries on the local date of confirmation in their own group. "Latest" is the entry with the greatest confirmation time, whatever its occurrence time.
5. **Idempotency.** Unique `(journal, parent, submission_key)`. A retry with the same canonical payload returns the stored receipt (HTTP 200, `replayed: true`); a different payload under the same key is a 409 `submission_key_payload_changed`. A request refused for a pending decision stores nothing and its key stays unused.
6. **Values.** Each event type has a closed set of optional fields. Unknown fields, `null`, empty strings and incomplete amount/unit pairs are refused. Free text is never put in audit metadata.
7. **Capture text.** The draft endpoint is stateless and the typed text is not stored; only confirmed structured values are.

Not answered by the owner (open; each has a provisional engineering choice that a reviewer or the owner may change):

- **Q1 Duplicate window and rule.** Provisional: a likely duplicate is an entry **by the other parent** of the same type whose current occurrence is within 30 minutes (exact precision) or on the same date (date-only). Not answered: the window, whether the same parent's near-repeat should also ask, per-type windows.
- **Q2 Proposer.** Provisional: a small deterministic keyword proposer (English, French, Spanish) with explicit unresolved items. Not answered: whether a local model should later propose, and the required language coverage.
- **Q3 `parents_child` revocation race.** The runtime role may not row-lock `user_scopes`; closing the race between an administrator removing the scope and an in-flight confirmation would need a new `SECURITY DEFINER` function, which is a grant beyond the reviewed five-table design. Provisional: not added; the window is one READ COMMITTED statement after the journal lock. Needs an owner decision.
- **Q4 Occurrence columns on revisions.** The head row is updatable only through its revision pointer, so the current occurrence lives in each revision (`occurrence_precision`, `occurred_at`, `occurred_on`, `occurrence_source`) beside the typed snapshot. This is a column-level addition to the reviewed table list, not a grant change; it needs reviewer confirmation.
- **Q5 Retention, export and forgetting** of journal entries (revisions are append-only, so the application can delete nothing).
- **Q6 Family provisioning procedure** (who runs the operator functions, with which account and runbook) and the real parent accounts.
- **Q7 Replay content.** A replay returns the stored receipt and the entries' current revisions, not their revisions at first confirmation.
- **Q8 Correction retries** have no submission key; a repeated correction fails on the expected revision instead.

## Database and grants

The slice adds one Alembic revision, `0057_care_journal`, on top of `0056_background_ocr_jobs` (β Spec 120, merged to main with PR #167 as `423f0ec`). It was first written with a provisional gamma identifier on `0055`; after main was merged into this branch it was re-threaded onto 0056 and takes the next free number 0057, with unchanged schema and grants. The number, the migration and every grant below await owner approval; the owner's reply of 22 December 2026 covers synthetic engineering and validation only. The upgrade and downgrade round trip on top of 0056 has not been run on PostgreSQL by the author.

The migration is schema-only: the five `care_*` tables of [storage.md](storage.md), CHECK constraints instead of database enum types, four small trigger functions (timezone validity, sequential revision with matching type, pointer equals the greatest revision at commit, receipt entry ids belong to the journal) and indexes for the day view. Downgrade refuses while any of the five tables holds a row, then drops triggers, functions and tables.

Runtime grants, added to the privileged role setup and nowhere else:

| Table | Runtime privilege |
|---|---|
| `care_journals`, `care_journal_members` | SELECT |
| `care_entries` | SELECT, INSERT, UPDATE (`current_revision`) |
| `care_entry_revisions`, `care_confirmation_receipts` | SELECT, INSERT |

No other grant, no function grant and no change to existing grants. The owner reply covers this reviewed set for synthetic validation. The migration number, any further grant and every real or family activation still await owner approval, and the migration and grant diff awaits the independent code review.

## Slice API contract

All routes are POST with JSON, the session cookie and `X-CSRF-Token`, under `/api/v1/care`. Request bodies reject unknown fields.

| Route | Purpose |
|---|---|
| `/journals` | Journals the caller may use (id, timezone). |
| `/timeline` | Day view and latest entry for one journal. |
| `/draft` | Typed text → proposals, optional follow-ups, possible duplicates. Writes nothing. |
| `/confirm` | Save clear items atomically with a submission key and optional per-item duplicate decisions. |
| `/entries/{id}/read`, `/entries/{id}/history` | Current entry; revisions with authors. |
| `/entries/{id}/correct` | Append a revision from an expected revision. |

Outcomes: 201 saved, 200 replay or read, 409 with `code` `decision_required`, `stale_decision`, `conflicts_require_review`, `submission_key_payload_changed` or `revision_conflict`, 403 denied, 404 unknown entry in an accessible journal, 422 invalid, 503 unavailable (including a non-READ-COMMITTED session or a lock timeout).

## Slice brief 2: repeatable parent-only note import (DOCX)

The slice brief comes from the slice planner (task t_7dd2faa3) and was released by standing delegation. It records that the owner asked to start reusable private import, separate from natural capture discovery. It is not an owner approval of any schema, grant, real note, family install or activation. The planner's validation plan (task t_4d9cae2b) is used as a list of test ideas only: it names `python-docx`, a `journal/receipts/<id>.json` file and a PostgreSQL role that do not exist in this repository, so the contract below is bound to the delivered code instead.

In the slice:

- one Word `.docx` file, synthetic only, chosen on the existing journal Home screen (`CarePanel`), previewed, reviewed inline and confirmed with one action;
- a bounded, hardened local parser (standard library only; no new dependency, no network, no model): size limit, member and expanded-size limits, no DTD or entity declaration, encrypted files refused, only the text of `word/document.xml` is read;
- date headings and timed lines are read with a deterministic rule set; the existing local proposer decides the event type and typed values; nothing is invented;
- the server never trusts the preview: the confirm request carries the file again, the server parses it again inside the locked transaction and accepts only choices that match a line of that file;
- repeatable import of updated full-note snapshots: each imported entry's revision carries a provenance record (`kind`, source SHA-256, line key, paragraph number, date reading) inside its snapshot; a line already imported is recognised by its line key in any revision of the journal and is never written again; lines removed from the note delete nothing;
- possible duplicates against any saved entry (either parent, earlier import or typed), including an edited line that no longer matches its old key, reuse the existing same/different decision bound to candidate id and revision, with conflict review; nothing is merged silently;
- food values stay typed (`foods`, amounts), so a confirmed historical feeding keeps its ingredients; an existing saved food entry is never overwritten without conflict review;
- medicine lines import as history only; no reminder, task or administration timing is created, and a test counts rows in the reminder and task tables;
- the same access rule as every journal route: session, CSRF, exact Origin, `parents_child` scope **and** active membership, rechecked after the journal lock; every denial is the same 403;
- idempotent confirmation through the existing receipt table (submission key plus a digest of the whole request including the source digest).

Not in the slice: preserving the original `.docx` file or the extracted note text (needs storage that is not in the reviewed five-table design, see below), a review queue that survives leaving the screen, voice, PDF or other formats, reminders of any kind (historical medicine lines never activate one), cloud or outbound AI, a real note, family installation, and any search, answer or export surface for imported content.

### Clarifications (this slice)

Settled by the brief or by the existing design:

1. **Original source.** "Immutable parent-only source" cannot be met inside the five reviewed tables: the file bytes and the extracted text have nowhere to live, and the `care_entry_revisions.source` CHECK admits only `typed_entry`, `typed_merge` and `typed_correction`. This slice therefore keeps **no copy of the original file or of the note**: the upload is processed in memory and discarded, and the screen says so. What is kept is the confirmed structured entry, the verbatim line it came from (as the entry note, at most 500 characters) and the provenance record in the snapshot. The exact schema proposal that would close the gap is in [import-storage-proposal.md](import-storage-proposal.md) and **awaits owner approval**; nothing in it is implemented, migrated or granted.
2. **Revision `source` of an imported entry** reads `typed_entry` (or `typed_merge`) because the CHECK admits nothing else; the snapshot's `provenance.kind` is `note_import` and is the authoritative marker. The history view shows it.
3. **Line identity.** A line key is the SHA-256 over: journal id, the date (ISO when the heading is clear, otherwise the folded heading text), the time, the folded line text with whitespace collapsed, the fragment index within the line and the ordinal among identical lines of the same date and time. Reordering lines, appending lines or rewriting a clear date heading in another layout does not change keys. Editing a line's words or time changes its key.
4. **Updated snapshots.** For each line, in this order: key already imported → `already_imported`, never written; needs an answer (item 6) → `review`; a saved entry of the same type close in time (30 minutes for exact times, same date for date-only; either parent; any origin) → `possible_duplicate` with the existing decision flow; otherwise `new`. An edited line whose old key is gone therefore surfaces as a possible duplicate of the entry its old version created, if the edit stayed inside the window. Outside the window it is a new entry and the old one stays. Both are stated limits.
5. **Deleted source lines** never delete or change a saved entry. They are only counted ("kept, no longer in this note").
6. **Needs an answer (review kinds):** `ambiguous_date` (day-first and month-first readings are both valid, e.g. 05/06/2026: the parent chooses, never guessed), `no_date` (a line before any heading), `unreadable_date`, `unrecognized` (no event type found: import as an observation holding the line, or leave it), `repeated_line` (identical line, date and time again: import again or leave it), `future` (later than five minutes from now, other than an appointment: left out), `too_long` (over 500 characters: left out). A line left out is simply not in the confirm request.
7. **Time.** A heading date plus an `HH:MM` prefix (or a clock time the local proposer finds in the line) is an exact occurrence in the journal timezone, source `explicit`. A line with no time is `date_only`. `entered_at` is the server's confirmation time, so an imported entry may become the "latest entry"; see Q10.
8. **Caps.** The server accepts a file of at most **512 KiB** (524,288 bytes; `care_docx.MAX_FILE_BYTES`, with the request schema bound `care_types.MAX_BASE64` of 700,000 base64 characters, which is 699,052 for the cap plus slack), an expanded `word/document.xml` of at most 8 MiB (unchanged; an archive that inflates past it is refused without being fully inflated), at most 600 recognised lines and at most 600 choices per confirmation. The file is sent as base64 in both the preview and the confirmation. The reverse proxy in `infra/core/Caddyfile` keeps its general bound of 64 KB for every route and gives **only** `POST /api/v1/care/import/preview` and `POST /api/v1/care/import/confirm` a body bound of **1 MiB** (the base64 file is about 683 KiB, leaving about 340 KiB for the envelope and up to 600 choices). The screen refuses a file over 512 KiB, and a confirmation whose file plus choices exceed 1,000,000 characters, with a plain message before sending anything; a 413 from the proxy gets the same plain "too large" message. The three bounds (proxy, server, client) are checked against each other by `tests/test_care_import_limits.py`. This replaces the earlier 2 MiB server cap and 40 KiB screen cap of this same unmerged slice. See Q16.
9. **Audit.** Preview and confirm record counts and the entry ids written, never text, file digest or file name; the file name is not read at all.

Not answered by the owner (open; each has a provisional engineering choice that a reviewer or the owner may change):

- **Q9 Source preservation and storage.** Whether and how to keep the original file and extracted text (append-only tables, retention, export, forgetting, backup). Needs a migration and grants: see [import-storage-proposal.md](import-storage-proposal.md). Until decided, nothing is kept.
- **Q10 Latest entry after an import.** Provisional: imported entries are confirmed now, so they count as the latest activity. Alternative: exclude imports from "latest".
- **Q11 Duplicate window for import.** Provisional: the same 30-minute window as typed capture, and any actor (including the importing parent's own earlier entries). A dense note may ask more questions than wanted.
- **Q12 Real note shape.** The synthetic format (date heading lines, optional `HH:MM` prefix, one event per line, English/French/Spanish keywords) is an assumption. The real note's layout is unknown and was not read; tables, lists, two-digit years and mixed subjects may need parser changes.
- **Q13 Parent-only lines.** The spec says parent-only entries stay in the original. With no original kept, lines not about the child can only be left out by the parent in review; the parser cannot tell the subject from the text.
- **Q14 Caps and chunking** (item 8), and whether a note beyond them should be split by the parent or by Butler.
- **Q16 Request size.** With the general proxy bound of 64 KB a note larger than about 40 KiB could not be previewed. A local metadata-only preflight reported by the coordinator found the real note to be roughly 200 KiB (the file itself was not read by this slice). This fix slice implements the first option: a dedicated proxy handle for exactly the two import routes with a 1 MiB body bound and a 512 KiB file cap (item 8), in the style of the Spec 112 upload route. The 512 KiB figure is an engineering estimate for typical shared-note updates; whether it is right, and whether the infrastructure change itself is acceptable, awaits owner review. The alternative, the stored-source design of [import-storage-proposal.md](import-storage-proposal.md) (upload once, confirm by source id), is not implemented. The change is in the proxy configuration file only; it has not been applied to any running installation and no family deployment was touched.
- **Q15 Food history.** Food follow-up reminders and "food history" counting are not built (Spec 121 task 6). Imported feedings keep typed foods so that a later food-history feature can count them; no historical line triggers anything.

### Clarification: the import preview is a named region (fix slice 3)

A recorded browser run at d2fab60b (typed setup 2 passed; import 1 passed, 2 failed) showed that the two mobile import tests never saw the preview: `getByRole("region", { name: "Import preview", exact: true })` found nothing although the preview request returned HTTP 200 and the screenshots showed entries. Cause: the preview was a `div` with only an `aria-label`, which has no landmark role. Decision for this slice, a markup change with no behaviour, API, migration or grant change: the preview is a `section` with the accessible name "Import preview", so it is exposed as a region. The tests keep their exact-name role selector; no selector was loosened. Everything the recorded run did not reach after that first failure (answers, import, repeat, history and the 413 steps) is still unobserved in a browser; see convergence.md.

### Slice API addition

Both routes are POST JSON under `/api/v1/care`, with the session cookie and `X-CSRF-Token`; unknown fields are refused.

| Route | Purpose |
|---|---|
| `/import/preview` | `{journal_id, content_base64}` → counts and one item per recognised line with state `new`, `already_imported`, `possible_duplicate` or `review`, plus the number of saved lines no longer in the note. Writes nothing apart from an audit row of counts. |
| `/import/confirm` | `{journal_id, submission_key, content_base64, choices[]}` → writes the chosen lines atomically with a receipt. A choice names a line key and, where needed, a date reading, `as_observation`, `allow_repeat` and an existing duplicate decision. |

Outcomes as in the typed slice (201, 200 replay, 409 `decision_required` / `stale_decision` / `conflicts_require_review` / `submission_key_payload_changed`, 403, 422, 503) plus 422 codes `not_docx`, `too_large`, `unsafe_document`, `no_text`, `too_many_lines`, `invalid_choice`. A confirm whose chosen lines are all already imported returns 200 with `imported: 0` and writes nothing.

### Database and grants for this slice

None. The slice adds no migration, no table, no column, no function and no grant. It writes only the five reviewed tables, through the runtime privileges of the typed slice (SELECT, INSERT on revisions and receipts; SELECT, INSERT and UPDATE of the pointer on entries). The provenance record is an additional key inside the existing `snapshot` JSON; the revision trigger checks only `snapshot->>'type'`, so no schema rule changes. Any storage for the original source awaits owner approval and is only proposed in [import-storage-proposal.md](import-storage-proposal.md).
