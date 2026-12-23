# Foundation convergence

Keep the private journal out of source, fixtures and public evidence. Everything below uses synthetic data.

## Status of this branch

The typed one-screen slice described in [spec.md](spec.md) (section "Slice brief") is **implemented on the branch and not yet independently validated**. It is not merged, not deployed and not accepted. The authoritative project and register records are updated in the A6 step. Voice, the historical note, reminders, food follow-ups, product instructions and the visual summary are untouched (tasks 4–6 of [tasks.md](tasks.md)).

## Cross-check of spec, plan and tasks

Read against each other after the code was written: every route, table, grant and module named in spec.md and plan.md exists; every task 3.1–3.14 has a result below. Two things the code does differ from, or add to, the earlier text and are recorded as open questions in spec.md rather than hidden: occurrence columns on revisions (Q4) and the other-parent duplicate rule (Q1). The earlier storage.md says revisions carry "typed snapshot and provenance"; provenance is stored as `source` and `occurrence_source` columns.

## What is implemented

| Task | Result |
|---|---|
| 3.2 models | Five `care_*` tables in `app/models.py`. |
| 3.3 migration | `alembic/versions/0057_care_journal.py` on `0056_background_ocr_jobs` (re-threaded, see 3.15). Four trigger functions; refusing downgrade. |
| 3.4 grants | Five-table minimum in `app/runtime_role.py`; nothing else. Awaits owner approval beyond the synthetic slice, as stated in spec.md. |
| 3.5–3.6 pure modules | `app/care_types.py`, `app/care_proposals.py`. |
| 3.7–3.8 service and routes | `app/care_journal.py`, `app/care_routes.py`, registered in `app/main.py`. |
| 3.9 operator functions | `app/care_provisioning.py` (create journal, add member, revoke member under the shared lock). No CLI and no family procedure (Q6). |
| 3.12 frontend | `care-api.ts`, `CarePanel.tsx`, navigation entry shown only with `parents_child`, styles. |
| 3.13 browser | `frontend/e2e/care-journal.spec.ts`, `scripts/care-browser-fixtures.py`, a new fresh-stack phase in `scripts/test-containers.sh` so hosted CI runs it. |

Not built from the brief: inline editing of arbitrary detail fields inside the review (only optional follow-ups, "leave out" and per-item questions exist; values are editable after saving through a correction), hints and summary endpoints, the shared reminders area of the screen, the voice control, and the compact visual summary.

## What was tested, at which level

Run here, passing at the time of writing:

- Unit tests of the pure rules and the proposer (`tests/test_care_types.py`, `tests/test_care_proposals.py`): validation, canonical form and digest stability, lock key, occurrence rules, future-time rule, proposer behaviour in English, French and Spanish.
- SQLite route tests through the real FastAPI app and real login (`tests/test_care_journal.py`, 42 tests): exact identity and membership matrix (household, administrator, scope holder without membership, member of another journal, revoked member, missing session and CSRF, foreign origin), revocation and scope removal against an existing session, stateless draft, two-parent timeline, idempotent replay and changed-payload rejection, same/different/stale duplicate decisions, conflict review and resolutions, explicit time overriding a default time, revision conflict and history, no-change correction, timeline day in the journal timezone with date-only and unknown groups, backdated entry and latest activity, audit content and a source-level check that no other module reads the journal tables.
- Frontend unit tests of the validated client (`src/care-api.test.ts`), type-check and build.
- `ruff check`, `ruff format --check`.

**Not run** (nothing here can run them) and therefore unproven:

- Every PostgreSQL behaviour: the migration itself, the trigger functions, `alembic check` against the models, privilege probes with the real restricted login, advisory-lock ordering for revocation, simultaneous saves, lock timeout, the non-READ-COMMITTED refusal, populated and empty downgrade, absence from memory and answer routes against a real database. The tests are written in `tests/integration/test_care_journal_postgres.py`, each in a fresh database from the `fresh_database` factory because the records can never be deleted, but they have never been executed. The PL/pgSQL text is unexecuted.
- The browser test and its recording (video and trace) on a phone viewport with two sessions. Written and wired, never executed; selectors and the exact review text may need adjusting on first run.
- The restore rehearsal that reconciles restored data with current identity authority; no test for it exists yet.
- **A complete `make check` did not finish here.** The backend step (`pytest -m 'not integration'` with coverage) was started twice and did not complete: it stalled in the existing answer-relay tests under this machine's load (those 94 tests pass alone in about a minute), and an uncovered run was stopped for the same reason. What did run: `ruff check` and `ruff format --check` (pass); the whole frontend step, `npm test` (54 files, 1474 tests) and `npm run build` (pass); the whole policy step (`make policy`, pass); and 458 backend tests from the files closest to the shared code this slice touched (models, runtime role setup, route registration, identity, migrations head, filing, notifications, calendars, jobs, leakage inventory, portability matrix, recovery) plus all the new care tests. In that selection 41 errors remain, all in `tests/test_recovery_staging.py`, which fails in its own fixture (`run_generate` returns status 1) before reaching any code of this slice; and a separate earlier run showed `tests/test_calendar_fetch.py` failing on the macOS-only environment variable `__CF_USER_TEXT_ENCODING`. Neither was compared against the base commit, so "environmental" is an assumption, not a finding. The rest of the backend suite was not run to completion.

Regressions this slice caused and fixed: `tests/test_calendar_schema.py::test_migration_is_the_single_head`, the route inventory in `tests/mvp_leakage_inventory.py` and the route-family matrix in `tests/test_history_portability_matrix.py` all had to learn the new head and the `/api/v1/care` routes (the journal is classified as credited to the care tests and as having no export, open question Q5).

## What remains

1. A4: actual code review of the migration, grants, service and tests.
2. A5: disposable PostgreSQL 17 execution, the browser run with recording, restoration rehearsal, and fixes for anything they find.
3. Owner decisions on the open questions Q1–Q8 in spec.md, in particular Q3 (the `parents_child` revocation race needs a function grant outside the reviewed five-table set) and Q4.
4. Validate the exact reconciled head again on disposable PostgreSQL (A5, A4): migration round trip 0056 ↔ 0057, the pinned-head tests and the browser run with recording.
5. Records in the authoritative documents are updated in the A6 step.

## Reconciliation after β (task 3.15)

Merged main `423f0ec5e4a498d6c11c9b73911c63f605a3326a` (contains migration 0056, PR #167) into this branch. Nine files conflicted; all were head pins except `app/models.py`, where both sides appended models (`OcrJob` and the five `care_*` models) and both were kept. The revision file was renamed to `0057_care_journal.py` with `down_revision = "0056_background_ocr_jobs"`; the schema, grants (`app/runtime_role.py`), parent-only access and the existing β settings, seals and guards are unchanged. The head pins now name `0057_care_journal` in `tests/test_calendar_schema.py`, `test_filing_alpha_postgres.py`, `test_filing_original_postgres.py`, `test_recovery_staging_postgres.py`, `test_needs_candidate_states_postgres.py`, `test_pdf_upload_limits_postgres.py`, `test_ocr_jobs_postgres.py`, `test_care_journal_postgres.py` (whose downgrade target is now 0056), `test_care_types.py`, `scripts/test-db-restore.sh` and `scripts/original-filing-browser/run.sh`.

Tested at which level: see the handoff for the commands run. PostgreSQL and browser tests were not run here; the round trip 0056 ↔ 0057 is unverified until A5.

## Note import, first part (task 5, slice brief 2)

Written spec-first: [spec.md](spec.md) (slice brief 2, clarifications, open questions Q9–Q16), plan, tasks, checklist and [import-storage-proposal.md](import-storage-proposal.md), then checked against the code below. The brief was released by standing delegation; no schema, grant, real note or activation was approved by it.

### Implemented (synthetic `.docx` only)

| Task | Result |
|---|---|
| 5.2 reader | `app/care_docx.py`: stdlib only, size/member/expanded-size/paragraph bounds, DOCTYPE and entity refusal, encrypted member refusal, only `word/document.xml`. |
| 5.3 parser | `app/care_note.py`: date headings (clear, day/month ambiguous, unreadable), time prefix, local proposer for type and typed values (foods kept), stable line keys, review kinds. |
| 5.4 refactor | `care_journal.confirm` split into `replay` and `apply_items`; optional provenance in the snapshot, optional any-actor duplicate search, import audit event. Typed capture behaviour unchanged (existing care tests pass). |
| 5.5 service and routes | `app/care_import.py`, `/api/v1/care/import/preview` and `/import/confirm`; leakage inventory entries. Confirm re-parses the file inside the journal lock and accepts only choices naming its lines. |
| 5.7 frontend | `care-api.ts` client and validators, `CareImport.tsx` on the journal Home, history shows "imported from note, line N". |
| 5.8 browser | `frontend/e2e/care-import.spec.ts`, assertions added to `scripts/care-browser-fixtures.py`, and a second run in the existing care phase of `scripts/test-containers.sh` so hosted CI runs it. |
| 5.9 PostgreSQL | `tests/integration/test_care_import_postgres.py` (9 tests, fresh databases). |

No migration, table, column, grant or dependency was added.

### Deliberately not implemented, awaiting owner decisions

- **Immutable original source.** Not kept: nothing in the five reviewed tables can hold it. The exact proposal (table, CHECK change, one SELECT/INSERT grant, seven negative tests) is in [import-storage-proposal.md](import-storage-proposal.md) and awaits owner approval. The screen says the file is not kept.
- **Request size (Q16).** Superseded by the fix section below: the two import routes now have their own 1 MiB proxy bound and a 512 KiB file cap. Whether that is the right size and design still awaits owner review.
- Q9–Q15 (latest-entry effect, duplicate window, real note shape, parent-only lines, caps, food history) stay open with the provisional choices in spec.md. The real note shape is unknown; the format is an assumption.

### Tested, at which level

- Unit: `tests/test_care_docx.py` (13: order, tables, not-zip, missing part, DTD/entity, entity bomb, oversize and inflated, encrypted, too many members/paragraphs) and `tests/test_care_note.py` (27: date layouts, ambiguity, unreadable dates, times, review kinds, key stability under reorder/append/layout change, repeats, future).
- SQLite routes through the real app and login, `tests/test_care_import.py` (33): preview writes nothing and audits counts only; import with provenance; replay under the same key and a new key; changed payload under a used key; appended, reordered, trimmed and re-laid-out snapshots; edited line asks (decision required, conflict review, stale, different); existing typed food entry kept without silent overwrite; historical medicine creates no reminder or task rows; ambiguous date, unrecognised line, repeated line need explicit choices; blocked lines refused; choice tampering; hostile files; household/administrator/other-journal/scope-only identities, missing CSRF, foreign origin, revocation; audit and other-journal visibility.
- Frontend: client validators and requests (`care-api.test.ts`), type-check, whole `npm test`.
- Existing care, leakage-inventory and portability tests still pass.

### Not run

- Every PostgreSQL case, including `test_care_import_postgres.py`: real triggers on imported rows, runtime grants, revocation-first ordering, simultaneous imports, lock timeout, downgrade refusal. Written, never executed.
- The browser test and its recording. Written and wired, never executed; it was also not type-checked (the e2e folder is outside `tsc -b`), so selectors may need adjusting on first run.
- Restore rehearsal for imported entries.
- A full `make check`: see the handoff; the backend step with coverage did not finish here.

### What remains

A4 review of the refactor, parser and hostile-input handling; A5 PostgreSQL and browser runs; owner decisions Q9–Q16 and on the storage proposal; the A6 records.

## Fix slice: Python 3.12 start-up and the scoped upload bound (task 5.12–5.15)

The spec text, plan and tasks above were updated in the same working session as the code; the code and tests were not strictly written after them. The brief for this fix came from the coordinator under standing delegation (the "slice brief"); the owner has not answered the questions below.

### Implemented

| Item | Result |
|---|---|
| Python 3.12 start-up | `care_note.Heading` had a field `date` whose own annotation `date | None` is evaluated after the default `None` is bound to that name, so `import app.care_note` raised `TypeError` on 3.12 (3.14 defers annotations and hides it). Fix: a module alias `Day = date` used in the two `Heading` annotations. |
| Scoped bound | File cap 512 KiB (`care_docx.MAX_FILE_BYTES`, was 2 MiB), schema bound `care_types.MAX_BASE64` 700,000 (was 2,800,000), proxy handle `@care_note_import` of 1 MiB for exactly `POST /api/v1/care/import/preview` and `/import/confirm` in `infra/core/Caddyfile`, client `MAX_NOTE_BYTES` 512 KiB and `MAX_REQUEST_CHARS` 1,000,000 (were 40 KiB and 60,000). The general 64KB handle and the document handles are unchanged; the 8 MiB expansion cap and the member, paragraph, DOCTYPE, entity and encryption guards are unchanged. |
| 413 | The client shows the plain too-large message for a 413 with or without a body, on preview and confirm. |
| Not done | No migration, table, grant, archive schema, real file, family deployment, push or merge. Batch confirmation and the stateless preview are unchanged. |

### Tested, at which level

Run here under CPython 3.12.16 unless said otherwise:

- Start-up: `from app.main import app` with the test environment, then the OpenAPI paths include `/api/v1/care/import/preview` and `/api/v1/care/import/confirm`. Reverting the alias reproduces the original `TypeError` under 3.12 (checked once).
- Unit: `tests/test_care_note.py` (a source check that no class annotation uses a name its own class has already bound; I only reasoned about, did not run it against, the pre-fix source on a 3.14+ interpreter) and `tests/test_care_docx.py` (an actual deflate-compressed archive over 200 KiB made large by a seeded incompressible image part; expansion past 8 MiB still refused with that image part present).
- SQLite routes through the real app and login, `tests/test_care_import.py`: the over-200 KiB file previews, confirms, writes five entries and repeats as already imported; a valid archive one byte over the cap gets 422 `too_large`; 2 MiB gets the schema 422 before decoding; the large body is refused 403 or 401 for no session, missing CSRF and three of the identities of the existing access matrix (a scope-only account, a member of another journal, a household account), with nothing written.
- Bounds: `tests/test_care_import_limits.py` reads the Caddyfile and `care-api.ts` and checks proxy, schema, server and client bounds against each other, that the new handle names exactly the two routes and that the 64KB general bound occurs once; `tests/test_binary_upload.py` lists the handles in order.
- Frontend: `care-api.test.ts` for the 512 KiB bound, the 210 KiB encoding and 413 on preview and confirm; the whole `npm test` and `npm run typecheck`.
- The proxy itself (Caddy) was not run here: the 413 answer of the real proxy is asserted only by the browser test below.

### Not run

- PostgreSQL: `tests/integration/test_care_import_postgres.py` and the rest of the suite. This fix adds no PostgreSQL case; the files above run on SQLite. A5 should run the PostgreSQL suite.
- The browser test `frontend/e2e/care-import.spec.ts`: a third test (over-200 KiB file through the real proxy, over-512 KiB refusal on the phone, 413 from the proxy on both import routes and on another care route, 413 shown in plain words) is written and runs in the existing care phase of `scripts/test-containers.sh`. It was not run and the e2e folder was not type-checked.
- The 0056 ↔ 0057 round trip and the restore rehearsal.
- The real note: only its size was reported to me; its layout is still unknown (Q12).

### Open

- Q16: whether 512 KiB / 1 MiB is the right size and a dedicated proxy handle the right design, against the stored-source alternative. Awaits owner review; the proxy file is changed but nothing is deployed.
- Q9–Q15 and the storage proposal: unchanged and still open.
- A choice list with many long duplicate decisions can exceed the client's 1,000,000-character budget before 600 choices; the screen then asks the parent to import fewer lines.

## Fix slice 3: recorded mobile preview failures (tasks 5.16–5.18)

The spec clarification, plan and tasks were written in the same session as the one-line code change. The brief came from the coordinator under standing delegation (the "slice brief"); the owner has not answered the open questions above.

### Implemented

| Item | Result |
|---|---|
| Preview landmark | `frontend/src/CareImport.tsx`: the preview wrapper changed from `div aria-label="Import preview"` to `section aria-label="Import preview"`, so it is exposed as a region. Cause of the two recorded failures at d2fab60b (1 passed, 2 failed): both waited on `getByRole("region", { name: "Import preview", exact: true })`, which a bare labelled `div` does not match. The spec file is unchanged and no selector was loosened. No other bare labelled `div` without a role exists in `frontend/src`. |
| Static check | `frontend/src/care-import-regions.test.ts`: the component contains the section exactly once and closes it, no `div` with that label remains, and the browser spec still selects the region by exact name. |

### Tested, at which level

- Frontend: `npm test` in `frontend/` (all vitest files, including the new one) and `npm run typecheck`. The new test reads source text; it does not render the component, so it shows the markup but not the accessibility tree.
- `make check`: see the handoff for the result of this run.

### Not run

- The browser suite. A real browser, the container stack and A1's isolated harness are not available in this worktree, so the fix is not shown to make the two failed tests pass. The recorded run stopped each failing test at its first preview check (care-import.spec.ts line 100), so every step after it (answers, import, repeat, duplicate resolution, history, the 413 checks and the 200 KiB flow) has never been observed in a browser at all; further failures there are possible. The care phase of `scripts/test-containers.sh` already runs `care-import.spec.ts`, so no new switch-on was needed.
- PostgreSQL: no case added or run.

### Open

- The browser re-run on the corrected head by A1/A5 is required before any claim that the import browser tests pass.
- Q9–Q16 and the storage proposal are unchanged and still open.

## Fix slice 4: browser replay fixture and date headings (tasks 5.19–5.21)

### Implemented
- `frontend/e2e/care-import.spec.ts` only. The recorded run (A1, head b69422) passed the two typed cases and the access and size cases, and failed the first import case at the "updated snapshot" step: `NOTE(day)` ends with the ambiguous date `05/06/2026`, so a line appended at the end sits under that date, becomes a review line and leaves "Import selected (1)" absent. The application behaved as specified.
- The fixture now inserts the new line under the unambiguous date (`withLineUnder`, before the ambiguous heading). Line keys do not depend on position (clarification 3), so the other four lines stay "already imported".
- A new assertion before it: the same line appended after the unconfirmed date gives "1 to review · 4 already imported", the "date could be read two ways" reason and a disabled Import selected.
- No application code, date rule or the contextual whole-note design was changed.

### Tested, at which level
- `make frontend` (vitest and build) and `make policy` passed here. The e2e folder is outside `tsc -b`, so the spec was not type-checked.

### Not run
- The browser suite, so the fix is not shown to pass. The recorded log shows only the first import case failing; cases 2 and 3 passed, and steps after line 160 of case 1 (duplicate resolution, history, refusal of a non-Word file) have never been observed and may fail.
- PostgreSQL tests.
- The backend half of `make check` failed in this environment: 51 failed, 652 errors, among them `tests/test_recovery_staging.py`, whose fixture's recovery-set generation exits 1. This slice changes no backend file, and I did not compare against the base commit, so I cannot say whether the failures exist there too.

### Open
- A1/A5 must re-run the import browser tests on the resulting head.
