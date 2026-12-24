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
3. **Time.** `entered_at` is the server's confirmation time. Occurrence defaults to it (source `entry_time`); an explicit time or a correction overrides it (`explicit`, `correction`). Date-only and unknown occurrence are explicit precisions; no instant is invented. Only appointments may lie in the future: an exact time more than 5 minutes ahead is refused for other types, and so is a date-only occurrence later than today in the journal's timezone (confirm and correction alike). Occurrence times and dates, and the timeline day, are bounded to 1 January 2000 through 31 December 2100; outside that the request is a 422, never a 500.
4. **Timeline.** The day is the journal timezone's local day. Exact entries are listed by occurrence time, date-only entries on their date, and unknown-precision entries on the local date of confirmation in their own group. "Latest" is the entry with the greatest confirmation time, whatever its occurrence time.
5. **Idempotency.** Unique `(journal, parent, submission_key)`. A retry with the same canonical payload returns the stored receipt (HTTP 200, `replayed: true`); a different payload under the same key is a 409 `submission_key_payload_changed`. A request refused for a pending decision stores nothing and its key stays unused.
6. **Values.** Each event type has a closed set of optional fields. Unknown fields, `null`, empty strings and incomplete amount/unit pairs are refused. Free text is never put in audit metadata.
7. **Audit of review responses.** Every response that releases entry content is audited in the same transaction, ids only (never values or notes): a confirm 409 for `decision_required`, `stale_decision` or `conflicts_require_review` (`care.confirm_review_read`, with the candidate entry ids and the codes), a confirm replay 200 (`care.confirm_replayed`, with the receipt's entry ids) and a correction 409 `revision_conflict` (`care.revision_conflict_read`). If the audit write fails the request is a 503, nothing is released and nothing is stored.
8. **Capture text.** The draft endpoint is stateless and the typed text is not stored; only confirmed structured values are.
9. **Proposer, time (review item C1).** The proposer reads relative days (`yesterday`, `hier`, `ayer`, the day before yesterday), "ago" expressions (`2 hours ago`, `il y a 1 h 30`, `hace 20 minutos`, and days) and numeric dates (`20/12`, `20/12/2026`, `2026-12-20`; day/month first, `12/20` can only be month/day) in English, French and Spanish. A day or date without a clock time becomes a `date_only` occurrence; with a clock time it is exact; "N hours/minutes ago" is exact. A date with no year that would lie in the future asks, last year's date first; `03/04` has two readings and asks with both. Any time-like word or number that no rule understands (`at 8`, `noon`, `ce matin`, `9h30` outside a sleep duration, `31/02`, a month name, two conflicting times) is never `clear`: the item becomes `needs_decision` with a question that names it ("Not understood: ...") and offers "Now (entry time)" or "Time unknown". Part-of-day words such as `night`, `soir` and `noche` are treated the same way, so "slept 8 hours last night" now asks where it used to be saved as now.
10. **Proposer, negation (C2).** A negation word in a fragment (`no`, `not`, `n't`, `never`, `without`, `pas`, `ne`, `n'`, `sans`, `jamais`, `sin`, `nunca`, and similar) always gives `needs_decision` with no type chosen and "observation" first, then the types the words matched. `premier(s) pas` is not a negation.
11. **Proposer, durations and unused numbers (C3).** Hours and minutes combine for sleep (`1 h 30 min`, `2 heures 15 minutes`, `1h30`, `1 hora 20 minutos`). A number that no value used, or whose value was refused as implausible (for example `38.5 F`), is shown as "Not understood: “N”" in a question the parent answers before saving. Types whose text is kept whole (milestone, observation, appointment) are exempt.
12. **Proposer, unknown text and brands (C7).** Text that matches no type offers every entry type, observation first. A short list of common French, Spanish and English medicine brand names (Doliprane, Efferalgan, Dafalgan, Calpol, Nurofen, Advil, Tylenol, Motrin, Panadol, Dalsy, Apiretal, Junifen) is recognised as medicine; the name itself is not stored.
13. **Proposer, temperature without a unit (C8).** A number from 30 to 45 is proposed as °C and needs a visible confirmation; any other unitless number is not kept as a value, and the item asks for the value and the unit with two follow-up fields.
14. **Wire shape.** The review screen and its client accept only `choose_type` and `choose_occurrence` questions and a `null` proposal note, so every new doubt above is expressed as a `choose_occurrence` question (or `choose_type` for negation and unknown text). Items 9 to 14 changed the proposer only; item 15 onward (C4) changes the API, the frontend and the unmerged migration.
15. **Void (C4, review finding F4).** Either parent may void an entry: `POST /entries/{id}/void` with `journal_id`, `expected_revision` and a `reason` (1 to 200 characters after trimming). It appends one final revision with source `typed_void`; nothing is deleted or updated. The void revision carries the withdrawn values and note, the same occurrence and a snapshot marked `voided` with the `void_reason`. A voided entry is left out of the day view groups, of "latest", of duplicate search (confirm and draft) and of `/read`; it is listed apart in the timeline's `voided` list (on the day it was recorded) so either parent can open it, and `/history` still returns every revision, the void included, with `voided` and `void_reason`. A voided entry takes no further revision: a later `void` or `correct` is a 409 `entry_voided`. A stale `expected_revision` is the usual 409 `revision_conflict`. There is no un-void; a parent who voided by mistake saves the entry again.
16. **Explicit clearing and adding (C4).** `correct` still merges only supplied values. It gains `clear_values` (a list of 1 to 12 distinct field names of the entry's type) and `clear_note` (`true`). Clearing a name that is not a field of the type, naming a field both in `values` and `clear_values`, `note` with `clear_note`, an empty list or `clear_note: false` is a 422. After clearing, the values must still be valid for the type, so a required value (observation or milestone text) or one half of an amount/unit pair cannot be cleared on its own. Clearing a field that is already absent changes nothing, so if nothing else changed it is `no_change`. Adding a value that was missing already worked through `values`; at the starting commit only the phone screen could not do it.
17. **Phone screen (C4).** Opening an entry shows every correctable field of its type (a choice list with "Not recorded", or a text or number box), the time, the note, a form to void with a required reason, and the history button. Emptying a field or the note clears it; filling an empty one adds it. A voided entry opens read-only with its reason and history, from a "Voided entries" list under the day's timeline. Lists such as `foods` are shown but not edited here.
18. **Audit of C4.** A void writes `care.entry_voided` with the entry id and the new revision number only; the reason, values and notes never enter audit metadata. A correction that clears something writes the existing `care.entry_corrected`, ids only.

Not answered by the owner (open; each has a provisional engineering choice that a reviewer or the owner may change):

- **Q1 Duplicate window and rule.** Provisional: a likely duplicate is an entry **by the other parent** of the same type whose current occurrence is within 30 minutes (exact precision) or on the same date (date-only). Not answered: the window, whether the same parent's near-repeat should also ask, per-type windows.
- **Q2 Proposer.** Provisional: a small deterministic keyword proposer (English, French, Spanish) with explicit unresolved items. Not answered: whether a local model should later propose, and the required language coverage.
- **Q2b Proposer choices the owner has not answered.** Provisional: unitless 30–45 read as °C; day/month order for numeric dates with both readings offered when ambiguous; part-of-day words always ask; the brand list above; negation words in any fragment always ask. Not answered: whether any of these should be looser or stricter, and whether the brand name should be stored as the medicine name.
- **Q3 `parents_child` revocation race.** The runtime role may not row-lock `user_scopes`; closing the race between an administrator removing the scope and an in-flight confirmation would need a new `SECURITY DEFINER` function, which is a grant beyond the reviewed five-table design. Provisional: not added; the window is one READ COMMITTED statement after the journal lock. Needs an owner decision.
- **Q4 Occurrence columns on revisions.** The head row is updatable only through its revision pointer, so the current occurrence lives in each revision (`occurrence_precision`, `occurred_at`, `occurred_on`, `occurrence_source`) beside the typed snapshot. This is a column-level addition to the reviewed table list, not a grant change; it needs reviewer confirmation.
- **Q5 Retention, export and forgetting** of journal entries (revisions are append-only, so the application can delete nothing).
- **Q6 Family provisioning procedure** (who runs the operator functions, with which account and runbook) and the real parent accounts.
- **Q7 Replay content.** A replay returns the stored receipt and the entries' current revisions, not their revisions at first confirmation.
- **Q8 Correction retries** have no submission key; a repeated correction fails on the expected revision instead.
- **Q9 Void rules.** Provisional: either member parent may void any entry; the reason is free text up to 200 characters kept in the revision snapshot (journal data, not audit); there is no un-void; a void keeps the withdrawn values and note in its own snapshot; a replayed confirmation after a void returns the receipt without the voided entry. Not answered: who may void, whether a reason is mandatory, whether a void can be reversed, and how voided data is exported or erased (see Q5).

## Database and grants

The slice adds one Alembic revision, `0057_care_journal`, on top of `0056_background_ocr_jobs` (β Spec 120, merged to main with PR #167 as `423f0ec`). It was first written with a provisional gamma identifier on `0055`; after main was merged into this branch it was re-threaded onto 0056 and takes the next free number 0057, with unchanged schema and grants. The number, the migration and every grant below await owner approval; the owner's reply of 22 December 2026 covers synthetic engineering and validation only. The author could not run PostgreSQL; hosted CI run 51324781337 at head 724b8df ran the migration and the care PostgreSQL tests, which is evidence of behaviour and not owner approval of the migration or grants.

The migration is schema-only: the five `care_*` tables of [storage.md](storage.md), CHECK constraints instead of database enum types, four small trigger functions (timezone validity, sequential revision with matching type, pointer equals the greatest revision at commit, receipt entry ids belong to the journal) and indexes for the day view. Downgrade refuses while any of the five tables holds a row, then drops triggers, functions and tables.

**Schema change for C4, awaiting owner approval.** Migration `0057_care_journal` is unmerged, so it was edited in place (no new number). Two constraint changes, no grant change: (1) `ck_care_revision_source` also allows `typed_void`; (2) `butler_care_revision_guard` gains three rules: a revision is marked voided (`snapshot.voided` true) exactly when its source is `typed_void`; a void revision carries a `void_reason` string of 1 to 200 characters after trimming; and an entry that already has a void revision takes no further revision. `app/models.py` carries the same CHECK. Runtime privileges stay exactly as in the table above (INSERT on revisions, UPDATE of `current_revision` only): a void is an insert plus the same pointer move a correction makes, and the application role still cannot update or delete a revision. The two constraint changes, like the rest of 0057, await the owner's approval, and the author could not run them on PostgreSQL (see convergence.md).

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
| `/entries/{id}/correct` | Append a revision from an expected revision; may clear values (`clear_values`) or the note (`clear_note`). |
| `/entries/{id}/void` | Append a final `typed_void` revision with a reason, from an expected revision. |

Outcomes: 201 saved, 200 replay or read, 409 with `code` `decision_required`, `stale_decision`, `conflicts_require_review`, `submission_key_payload_changed`, `revision_conflict` or `entry_voided`, 403 denied, 404 unknown entry in an accessible journal, 422 invalid, 503 unavailable (including a non-READ-COMMITTED session or a lock timeout).
