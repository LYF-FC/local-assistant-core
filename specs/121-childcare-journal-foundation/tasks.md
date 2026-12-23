# Tasks

1. Review the foundation contract against the constitution, access model and existing reminder/audit contracts.
2. Resolve and review the parent-authz and event-revision design before requesting a schema or permission decision.
3. Implement and independently validate the typed proposal/review and phone timeline slice with synthetic data.
4. Add local voice with a language selector and verify it on a mobile browser.
5. Add historical import preview, parent review, provenance and idempotent application.
6. Add shared in-app reminders for lunch follow-ups, food rotation, verified product instructions and reported administrations.
7. Verify end-to-end behavior, report blockers or omissions, and update the applicable project and register records with verified delivery facts.

## Task 3 broken down (typed slice); results are recorded in convergence.md

- 3.1 Spec, clarifications, plan and tasks written before code, then cross-checked.
- 3.2 ORM models for the five tables.
- 3.3 Migration (first provisional, re-threaded to 0057 after β): constraints, trigger functions, indexes, refusing downgrade.
- 3.4 Minimum runtime grants in the privileged role setup.
- 3.5 Pure types, canonical JSON, digest and lock key, with unit tests.
- 3.6 Deterministic proposer, with unit tests.
- 3.7 Journal service: authority, timeline, draft, confirm, duplicates, conflicts, correction, history, audit.
- 3.8 Routes and registration.
- 3.9 Operator provisioning and revocation functions.
- 3.10 SQLite route tests: access matrix, idempotency, duplicates, conflicts, revision conflict, timeline.
- 3.11 PostgreSQL integration tests on fresh databases (written for the A5 step).
- 3.12 Frontend client, one-screen panel, navigation, styles, vitest.
- 3.13 Browser fixture, spec and CI wiring.
- 3.14 `make check`, fixes, convergence.
- 3.15 Reconcile after β: merge main `423f0ec` (0056), rename the revision to `0057_care_journal` on `0056_background_ocr_jobs`, update every pinned head, record in convergence.md.

## Task 5 broken down (note import, first part); results are recorded in convergence.md

- 5.1 Spec (slice brief, clarifications, open questions), plan, tasks, checklist and storage proposal written before code, then cross-checked.
- 5.2 `care_docx.py` with unit tests including hostile archives.
- 5.3 `care_note.py` with unit tests for dates, times, keys and review kinds.
- 5.4 Refactor `care_journal.confirm` into replay check plus apply step; provenance in snapshots and history; existing typed tests unchanged and green.
- 5.5 `care_import.py` service and routes; leakage inventory entries.
- 5.6 SQLite route tests: access matrix, preview writes nothing, import, replay, appended, reordered, edited and removed lines, ambiguous date, existing food history, unrelated lines, hostile and empty files, no reminder or task rows, audit content.
- 5.7 Frontend client, journal Home section, styles, vitest.
- 5.8 Browser spec and CI wiring in the existing care phase.
- 5.9 PostgreSQL integration tests in fresh databases (written for the A5 step).
- 5.10 `make check`, fixes, convergence.
- 5.11 Owner decisions Q9–Q15 and the source-storage proposal (no implementation).
- 5.12 Fix: Python 3.12 import of `care_note.Heading`; verify real application start-up under 3.12.
- 5.13 Fix: scoped 512 KiB file / 1 MiB two-route proxy bound, consistent in `care_docx`, `care_types`, `Caddyfile`, `care-api.ts`; 413 message in the client.
- 5.14 Tests: over-200 KiB compressed fixture, cap and expansion, authenticated route checks, bounds cross-check, frontend, browser (written, in the existing care-import spec already run by `scripts/test-containers.sh`).
- 5.15 `make check` where it can run; record in convergence.md; PostgreSQL and browser runs are A5's.

## Fix slice 3: recorded mobile preview failures

- 5.16 Preview wrapper becomes a named `section` (region); browser spec unchanged.
- 5.17 Static vitest check `care-import-regions.test.ts`.
- 5.18 `make check` where it can run; convergence.md records what was and was not run; the isolated browser re-run and PostgreSQL belong to A1/A5.

## Fix slice 4: browser replay fixture and date headings

- 5.19 Browser spec only: the line added to the updated snapshot is placed under the unambiguous date heading, not appended after the ambiguous `05/06/2026`.
- 5.20 A separate assertion keeps the safeguard: the same line appended after the unconfirmed date is a review line ("the date could be read two ways") and Import selected stays disabled.
- 5.21 `make check` where it can run; convergence.md records the rest.
