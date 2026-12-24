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
