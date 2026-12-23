# Plan — Childcare journal foundation

Keep the FastAPI/PostgreSQL/React boundary. Separate transcript proposals, confirmed structured events, verified product instructions and shared reminders. Use server-side scope checks for reading, writing, review, archive, search, summary and reminder flows. Reuse the repository's authenticated identity, audit and in-app reminder patterns where they fit. Keep voice/transcription on the locally deployed path. The model proposes structured values and can ask for clarification; only deterministic application rules and a parent confirmation can persist them.

First foundation slice: explicit parent access, typed proposals, review, audit, duplicate resolution and the mobile daily timeline. Define stable identities and time semantics before schema selection. Follow with local voice, historical import and food reminders, then product-instruction and administration linkage. The order is an engineering plan within γ; it does not reduce release scope. The design phase selected no migration number and created no grant; the typed slice below does so provisionally and for synthetic validation only. No family installation is activated.

Use a distinct private archive/import lane with stable source pointers and idempotent imports. Do not index private raw journal entries across other app surfaces. Design exact-revision concurrency for simultaneous parent saves and excludes/resumes. Treat reminder acknowledgement as a shared durable state, separate from the event it references.

The proposed first-slice tables, parent authorization and transaction boundaries are described in [storage.md](storage.md). The slice contract and its open questions are in [spec.md](spec.md).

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
