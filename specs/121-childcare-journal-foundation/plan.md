# Plan — Childcare journal foundation

Keep the FastAPI/PostgreSQL/React boundary. Separate transcript proposals, confirmed structured events, verified product instructions and shared reminders. Use server-side scope checks for reading, writing, review, archive, search, summary and reminder flows. Reuse the repository's authenticated identity, audit and in-app reminder patterns where they fit. Keep voice/transcription on the locally deployed path. The model proposes structured values and can ask for clarification; only deterministic application rules and a parent confirmation can persist them.

First foundation slice: explicit parent access, typed proposals, review, audit, duplicate resolution and the mobile daily timeline. Define stable identities and time semantics before schema selection. Follow with local voice, historical import and food reminders, then product-instruction and administration linkage. The order is an engineering plan within γ; it does not reduce release scope. The design phase selected no migration number and created no grant; the typed slice below does so provisionally and for synthetic validation only. No family installation is activated.

Use a distinct private archive/import lane with stable source pointers and idempotent imports. Do not index private raw journal entries across other app surfaces. Design exact-revision concurrency for simultaneous parent saves and excludes/resumes. Treat reminder acknowledgement as a shared durable state, separate from the event it references.

The proposed first-slice tables, parent authorization and transaction boundaries are described in [storage.md](storage.md). The slice contract and its open questions are in [spec.md](spec.md).

## Review fixes (PR #168 findings F1, F2, F6, F3)

- F1: `care_journal.confirm` and `correct` call the existing `audit()` helper (ids only) before returning the confirm 409, the replay 200 and the correction `revision_conflict` 409. The audit row shares the request transaction in `auth_routes.run`, so a failed audit write is a 503 with nothing released or stored. No new table, column or grant.
- F2: `care_types.future_problem` takes today's date in the journal timezone and refuses a date-only occurrence after it for every type except appointment; both routes compute that date from the journal's timezone.
- F6: `OccurrenceInput` and `TimelineRequest.day` bound dates and instants to 2000-01-01 through 2100-12-31, so extreme values are a 422.
- C1, C2, C3, C7, C8 (owner handoff of 24 December 2026, text proposer only): `app/care_proposals.py` gains `read_when` (clock, relative day, "ago", numeric date, unparsed time words), a negation check before type matching, combined hour and minute durations, a leftover pass that reports time words and numbers nothing used, the full type list for unmatched text, medicine brand names and the unitless temperature rule. Every extraction runs on the same text with understood time words blanked, so `2 hours ago` is never also read as a sleep duration. Questions reuse the two shapes the review screen already accepts; no frontend, migration, grant or API change. Tests were written first in `tests/test_care_proposals.py` and failed at c1fd4d7.
- F3: stale "not run" statements in convergence.md, the 0057 docstring and the PostgreSQL test header now cite hosted run 51324781337 at 724b8df. Owner-approval statements are unchanged in substance.

## Void and explicit clearing (C4, review finding F4)

Design, smallest change that meets the handoff item:

- Schema (migration 0057 edited in place, owner approval pending): `typed_void` joins the revision source CHECK; the revision guard checks the void marker and reason and refuses any revision after a void. Grants unchanged. A void is an ordinary revision insert plus the existing pointer update, so the table stays append-only for the runtime role.
- `care_journal.pairs()` hides voided entries by default (so timeline groups, latest, duplicate search, read and the receipt replay never see them); history, void and correct ask for them explicitly. The timeline adds a `voided` list so a voided entry can be opened from the phone.
- `CorrectRequest` gains `clear_values` and `clear_note`; `correct` removes the named values before merging, then validates as before. New `VoidRequest` and `care_journal.void`; route `/entries/{id}/void`.
- Audit: `care.entry_voided` with ids and revision only.
- Frontend: `care-api.ts` gets `voidEntry`, the per-type `correctable` field list and `diffValues` (what to set, what to clear); `CarePanel.tsx` shows every field of the type, a void form and a read-only voided view reached from a "Voided entries" list.
- Tests, written first and confirmed failing at c2d889f (the four void/clear route tests; the missing-value API test passed, so adding a value was never an API gap): SQLite route tests; PostgreSQL test of the trigger rules and the routes on the restricted role (fresh database); vitest for the client; a phone-viewport Playwright case in the existing, already switched-on `care-journal.spec.ts`; the fixture `check` step now expects exactly one voided entry and no void reason in the audit trail.

## Correcting the day, same-parent medicine, last happened, truncation (C5, C9, C10, C11)

Design, smallest change per item (handoff of 24 December 2026; C9 window from the owner-decisions note of the same date). No migration, grant, route or dependency change.

- C10: `care_journal.last_happened` reads, per entry type that has live entries, the latest exact entry (not later than now plus the 5-minute tolerance) and the latest date-only entry (not after today), keeps the later of the two by `rank_of` (the instant, or the start of the day in the journal's zone) and returns them by type; `timeline` returns `latest` (the greatest of those) and `latest_by_type`. The old "greatest confirmation time" query is removed.
- C11: `care_journal.cap` reads `LIST_LIMIT + 1` rows, returns the first `LIST_LIMIT` and whether it cut; `timeline` returns `truncated` with one boolean per list.
- C9: `care_types.SAME_PARENT_MEDICINE_WINDOW_HOURS = 4`. `find_candidate` takes the item's values; for medicine and an exact time it also reads the same parent's live exact medicine entries within 4 hours and keeps those whose name matches or where either name is missing; the closest candidate overall wins. `draft` and `confirm` pass the values. The 30-minute other-parent rule and the date-only rule are unchanged.
- C5 and review time: `care-api.ts` gains `occurrenceFields` (date and time boxes of an occurrence) and `editedOccurrence` (what the boxes mean). The correction form gets a Date box and a Time box for every precision and sends an occurrence only when a box changed and the result is a date or a full time; the review step gets the same two boxes per settled item.
- Phone wording for C9: `duplicateQuestion` asks "same entry, or a separate dose?" for the same parent's medicine and keeps "same event?" for the other parent. It carries no dosing advice.
- Frontend for C10 and C11: "Latest entry" shows `latest` and a "Last of each kind" list; a visible note names any list that was cut. `parseTimeline` refuses a response without `latest_by_type` and `truncated`, so a missing flag cannot pass for "not truncated".
- Tests, written first and confirmed failing at de2ecb1: 14 SQLite route tests (C9 eight, C10 three, C11 two, and the changed backdated-entry test; the "after four hours" case passed at the start as a control) and 3 vitest tests (the C5 helpers and the timeline fields). Added after the code: PostgreSQL assertions inside two existing fresh-database tests and a phone-viewport Playwright case in the existing, already switched-on `care-journal.spec.ts`.

## Family scope and operator command (C6)

Smallest change, no migration, grant, route or dependency change (spec item 24). `manage.FAMILY_SCOPES` gains `parents_child`. `care_provisioning.py` gains `describe` (read-only listing) and `main`, which copies the argument and guard order of `manage.main` and reuses `manage.require_owner_connection` rather than a second copy of the owner check; the existing create/add/revoke functions are called unchanged. Tests, written first and confirmed failing at 90a1c3b (26 of 28 new SQLite tests failed; the two that passed guard the scopes that must stay refused): `tests/test_care_provisioning_cli.py` (SQLite: scope, the whole action cycle, bad input writes nothing, environment and database guards for every action, non-PostgreSQL refused before any write); `tests/integration/test_care_provisioning_family_postgres.py` and an added case in `test_manage_family_postgres.py` (PostgreSQL, fresh-database `ws` fixture only: owner connection works and audits, runtime role and a non-owner login are refused, wrong or missing database, staging and production). The old PostgreSQL test that expected `parents_child` to be refused now expects it accepted.

## Refused, forgotten, weekday and worded-duration gaps (C1, C2, C3 second pass)

Smallest change, `app/care_proposals.py` and its tests only (spec item 25). `NOT_DONE` and `GIVEN_BACK` feed the existing negation branch of `propose`, so no new question shape is needed. `read_when` gains a weekday source beside clock, relative day, "ago" and date: it resolves to the most recent past day and always asks through `choose_when`; `next`/`this`, appointments and conflicts fall through to the existing "Not understood" path. `worded_duration` reads number-word and half or quarter hours before the digit patterns; `TIME_HINT` gains weekday names and stray hour, half and `media` words so nothing is dropped silently. Tests, written first and confirmed failing at the starting commit (62 of the 154 tests in `tests/test_care_proposals.py` failed, the rest were the existing ones): refusal and spat-out wording in three languages, controls that must stay clear, weekday resolution and its refusals, worded durations and their not-understood cases.

## Worded durations and the time of a type-question item (D1, D2)

## Clock minutes with am/pm, day-parts, unread sleep length (F1)

Smallest change, `app/care_proposals.py` and tests only (spec item 27). `CLOCK` gets an am/pm alternative first, with optional `:`/`.` minutes, an optional leading `at`/`à`/`a las` (so the preposition does not win the leftmost match and strand the marker) and `a.m.`/`p.m.` spellings; `read_when` validates it (hour 1 to 12, minute under 60) and, when invalid, eats nothing so `TIME_HINT` (widened the same way) reports it. `SPLITTERS` no longer splits after `a.m`/`p.m`. `DAY_PART` finds the day-part words in the folded text; `hour_for_part` applies one to a 24-hour or am/pm hour or returns None, in which case the clock and the day-part words are left in place to be shown as not understood. `HOUR_BEFORE_PART` reads `at 7 in the evening` only when a day-part follows directly. Sleep: `propose` detects a duration unit in a sleep where no `duration_min` was read, moves the length words and unread numbers out of the time question into a length sentence (button "Save without the length", follow-up field `duration_min`); this reuses `ask_question` with a `keep_label` argument and the follow-up list, with no new question kind and no frontend change (follow-ups already show once the question is answered). Tests, written first and confirmed failing at 47c1958 (121 of 133 in the new file failed; the 12 that passed are controls): `tests/test_care_proposals_clock.py` covers the spellings, the 12 am/pm edges, earlier and later today, impossible times, applied and asked day-part sentences in three languages, every entry type, type-asked items and the unread sleep length.

Smallest change, no migration, grant, route or dependency change (spec item 26). **D1:** `worded_duration` gains exact readers for quarters (`QUARTER_HOUR`, `LESS_QUARTER`, a three-quarters branch in `WORD_HOURS_PART`) and a guard, `quantity_beside`, applied to every duration match, worded or numeric: a quantity word or number directly before or after the match (`QUANTITY_BEFORE`, `QUANTITY_AFTER`) means no value is set and the words stay in the text, where `TIME_HINT` and the unused-number rule already show them as "Not understood". No new question shape. **D2:** the type-question branch of `propose` calls `read_when` with no type and `unclear_parts`, returns the read `occurrence` instead of the placeholder, and puts any time doubt through `ask_question` into a new `when_question` field (`null` on every other proposal). The wire stays two question shapes; `when_question` is always `choose_occurrence`. Frontend: the item state and its pure rules move from `CarePanel.tsx` to `care-review.ts` (`toItem`, `ready`, `chooseType`, `answerWhen`, `editWhen`) so they can be unit tested, because the repository has no component-test tooling; `Item` gains `whenOpen`, and `ready` is false while it is set. `care-api.ts` parses `when_question` and rejects any other shape. Also fixed in `read_when`: `is_future` no longer reads `at` from an exact occurrence that has none (`wet diaper today` raised `KeyError`). Tests, written before the code: `tests/test_care_proposals_duration_time.py` (quarter durations in three languages, 24 sentences that must ask, plain durations that must stay clear, carried and asked times, `today`) and `src/care-review.test.ts` (the item is not ready after a type is chosen while a time question is open; the carried time survives the choice; answering by button or by typing the time closes the question; parsing). The browser test was not extended.

## Moved time drops the duplicate question (spec item 28)

`editWhen` and `answerWhen` in `care-review.ts` add `candidate: null, decision: null, resolutions: {}, conflicts: []`. No server change: the server already re-checks on `/confirm` and the panel already puts the candidate back on a refusal. A backend test proves the refusal (409, nothing stored) and the save at a far time. The browser test keeps asking the question it should not ask no more; it is not weakened. The first failed test was a test mistake: the unit menu always lists "ml", so the test now reads the amount and unit fields.

## Implementation plan for the typed slice

| Unit | Responsibility |
|---|---|
| `app/models.py` (addition) | Five `care_*` ORM tables matching the migration, so `alembic check` and the SQLite unit tests see the same shape. |
| `alembic/versions/0057_care_journal.py` | Schema, constraints, four trigger functions, indexes; refusing downgrade. Revision `0057_care_journal` on `0056_background_ocr_jobs`; the number awaits owner approval. |
| `app/runtime_role.py` (addition) | The five-table minimum grants of the spec. |
| `app/care_types.py` | Pure code: event types with optional typed values, occurrence rules, canonical JSON, payload digest, advisory-lock key. |
| `app/care_proposals.py` | Pure code: deterministic EN/FR/ES proposer producing untrusted proposals, unresolved items and optional follow-ups. |
| `app/care_journal.py` | Authority (session, CSRF, `parents_child`, active membership, journal lock, isolation check), timeline, duplicate search, confirmation, correction, history, audit. |
| `app/care_provisioning.py` | Operator-only create journal, add member, revoke member under the same lock. Not imported by routes. |
| `app/care_routes.py`, `app/main.py` | Router registration. |
| `frontend/src/care-api.ts`, `CarePanel.tsx`, `RecordsWorkspace.tsx`, `styles.css` | Validated client, one-screen panel, navigation entry for accounts holding `parents_child`. |
| `frontend/e2e/care-journal.spec.ts`, `scripts/care-browser-fixtures.py`, `scripts/test-containers.sh` | Two-parent mobile browser test in a fresh synthetic stack phase, written and wired here. |

Order of work: these documents; models, migration and grants; pure modules with unit tests; service and routes with SQLite route tests; PostgreSQL integration tests for the fresh-database `ws` fixture; frontend client, panel and tests; browser spec, fixture and CI wiring; checks; convergence.

Test levels and what each can prove:

1. Unit, pure functions: validation, canonicalisation, digest stability, proposer, lock key.
2. SQLite route tests through the real FastAPI app and real login: access matrix, idempotency, duplicates, conflicts, corrections, timeline. SQLite cannot prove locking, grants, triggers or isolation level.
3. PostgreSQL integration tests on fresh `ws` databases only, because receipts and revisions can never be deleted.
4. Frontend unit tests, type-check and build.
5. Browser test in Chromium over the real stack.

Residual design risks for review: Q3 (scope-revocation race), Q4 (occurrence columns on revisions), PL/pgSQL trigger text that only PostgreSQL can verify, and the re-threading of the revision onto 0056, which was done by hand and still needs the PostgreSQL round trip.

## Implementation plan for the note import slice (Spec 121 task 5, first part)

No migration, no table, no grant and no new dependency. Everything is application code over the five reviewed tables. The source-preservation question is a proposal only ([import-storage-proposal.md](import-storage-proposal.md)).

| Unit | Responsibility |
|---|---|
| `app/care_docx.py` | Pure: bounded, hardened `.docx` bytes → list of paragraph strings, with closed error codes. |
| `app/care_note.py` | Pure: paragraphs → dated lines. Date headings (clear, ambiguous, unreadable), time prefix, the local proposer for type and values, line keys, review kinds. |
| `app/care_types.py` (addition) | Request models for preview and confirm (base64 content, choices). |
| `app/care_journal.py` (refactor; typed capture behaviour unchanged) | Split `confirm` into a replay check and an apply step that takes optional per-item provenance and an any-actor duplicate search; `snapshot_of` accepts provenance; history shows it. |
| `app/care_import.py` | Service: authority, parse, already-imported lookup, classification, preview, confirm (re-parse inside the lock, validate choices, build items, apply). |
| `app/care_routes.py` | `/import/preview`, `/import/confirm`. |
| `tests/mvp_leakage_inventory.py` | Classify the two new routes (credited to the care access test). |
| `frontend/src/care-api.ts`, `CarePanel.tsx`, `styles.css` | Validated client for the two routes; an "Import a note" section on the journal Home with file choice, preview, per-line answers and one confirm. |
| `frontend/e2e/care-import.spec.ts`, `scripts/test-containers.sh` | Browser test on a phone viewport with a synthetic DOCX built in the test; wired into the existing care phase so hosted CI runs it. |
| `tests/integration/test_care_import_postgres.py` | PostgreSQL cases in fresh `ws` databases (receipts and revisions can never be deleted). |

Order: these documents; pure modules and unit tests; refactor and service with SQLite route tests; routes and inventory; frontend client, panel and tests; browser spec and CI wiring; PostgreSQL tests written; `make check`; convergence.

Design decisions:

- **Stateless preview, authoritative confirm.** Nothing from the preview is stored or trusted. Confirm re-parses the file in the transaction after the journal lock and builds the confirmation items itself; the client chooses lines and answers questions only.
- **Reuse, not a second write path.** Imported entries go through the same apply step as typed confirmation: same locking, receipt, duplicate decision, conflict review, audit and revision rules.
- **Already-imported lookup** reads the revision snapshots of the journal for the provenance line key (works on SQLite and PostgreSQL). It is a scan; acceptable for a two-parent journal, noted as a residual risk.
- **XML safety.** Reject any `<!DOCTYPE` or `<!ENTITY` before parsing, read at most the cap, parse with the standard library, refuse encrypted members.
- **Original not kept**, stated in the UI; see clarification 1.

Test levels: (1) unit tests of the zip and XML bounds and hostile inputs, the date and line rules, key stability; (2) SQLite route tests through the real app and real login: access matrix, replay, overlap, reorder, edit, removal, ambiguous date, existing food history, negative visibility, no reminder rows; (3) PostgreSQL integration (written, not run here); (4) frontend unit tests, type-check, build; (5) Chromium browser test on a phone viewport (written and wired, not run here).

Residual design risks: the any-actor duplicate window is noisy for dense notes (Q11); the real note's shape is unknown (Q12); the lookup scan; the revision `source` wording (clarification 2).

### Fix plan: Python 3.12 start-up and the scoped upload bound

1. **Start-up.** `care_note.Heading` has a field named `date`; in the class body Python 3.12 evaluates the annotation `date | None` after the default `None` is bound to the name `date`, so the type was `None | None` and the import failed. Fix: a module alias `Day = date` used only in the `Heading` annotations. Nothing else changes. Verified by importing `app.main` and reading the OpenAPI paths under CPython 3.12.16.
2. **One bound in three places.** File 512 KiB: `care_docx.MAX_FILE_BYTES`; schema `care_types.MAX_BASE64` 700,000; proxy 1 MiB for exactly the two import routes (a new `@care_note_import` handle before the general one in `infra/core/Caddyfile`; the 64KB general handle and the 8MiB and 192KB document handles are unchanged); client `MAX_NOTE_BYTES` 512 KiB and `MAX_REQUEST_CHARS` 1,000,000. The 8 MiB expansion cap, member, paragraph, DOCTYPE and entity guards are unchanged.
3. **413.** The proxy answers 413 with no JSON body; the client maps it to the same plain too-large message as the server's `too_large`, never echoing a body.
4. **Tests.** A fixture that is an actual deflate-compressed archive over 200 KiB (a seeded pseudo-random image part); route tests through the real app and login for preview, confirm, repeat, just over the cap and far over it, and for unauthenticated, foreign-origin and non-member callers with the large body; a test that reads the Caddyfile and the client source and checks the three bounds against each other; frontend unit tests for the bounds and 413; the browser test gains the over-200 KiB flow through the real proxy and 413 on both routes and on another route.

Not changed: archive schema, grants, migration, any real file, any deployment.

### Fix plan 3: the import preview as a named region

Change the preview wrapper in `frontend/src/CareImport.tsx` from `div aria-label` to `section aria-label="Import preview"`; no stylesheet rule targets that wrapper by element. Add `frontend/src/care-import-regions.test.ts`, a static check that the component uses the section and that the browser spec still selects the region by its exact name. `frontend/e2e/care-import.spec.ts` stays as it is. The recorded browser suite is re-run in the isolated harness by A1/A5; this worktree cannot start it.

### Reconcile plan: main `ba3f598` into the importer (task t_52aa87d8)

Merge main, keep both sides, and change the importer only where main's journal API moved: `apply_items` takes the `today` of the journal zone, `find_candidate` takes the values and keeps one extra keyword `any_actor` for the import, `load_pair` and `pairs` take `voided`, `replay()` records the replay audit, the history view carries both the void fields and the import provenance, `care_note.in_future` calls the new `future_problem` signature. Tests first for what changed meaning: a voided imported line stays already imported, a voided typed entry is no duplicate candidate, the importing parent's own recent medicine is a candidate by name. The browser fixture keeps main's audit markers and the import's. No migration, grant, proxy or dependency change; nothing is imported from the trial draft; the focused exact-head validation list is in convergence.md.
