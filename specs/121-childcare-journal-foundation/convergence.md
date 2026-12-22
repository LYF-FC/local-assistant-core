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
