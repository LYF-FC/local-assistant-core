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
- 3.16 Review fixes F1, F2, F6, F3 with tests (SQLite route tests, pure type tests); convergence updated.
- 3.17 Proposer review items C1, C2, C3, C7, C8: failing tests first (confirmed failing at c1fd4d7), then `app/care_proposals.py`; convergence updated.
- 3.15 Reconcile after β: merge main `423f0ec` (0056), rename the revision to `0057_care_journal` on `0056_background_ocr_jobs`, update every pinned head, record in convergence.md.
- 3.18 C4 void and explicit clearing: failing tests first (SQLite route tests confirmed failing at c2d889f), then migration 0057 edited in place, models, `care_types`, `care_journal`, routes, client and panel; PostgreSQL and phone-viewport tests written but not run here; convergence updated.
- 3.19 C5, C9, C10, C11: failing tests first (SQLite route tests and vitest, confirmed failing at de2ecb1), then `care_types`, `care_journal`, `care-api.ts` and `CarePanel.tsx`; PostgreSQL assertions and a Playwright case written but not run here; spec items 19 to 23, plan and convergence updated.
- 3.20 C6 family scope and operator command: failing SQLite tests first (confirmed failing at 90a1c3b), then `manage.FAMILY_SCOPES` and `care_provisioning.main` (create-journal, add-member, revoke-member, list); PostgreSQL tests written, not run here; spec item 24, plan, `docs/LOCAL_FOLDER_PILOT.md` and convergence updated.
- 3.21 C1, C2, C3 second pass (refused or forgotten, weekdays, worded durations): failing tests first in `tests/test_care_proposals.py`, then `app/care_proposals.py`; spec item 25, plan and convergence updated. The spec, plan and task notes were written after the code in this task, not before; the tests were first.
- 3.22 D1 silent wrong duration, D2 lost time: failing tests first (`tests/test_care_proposals_duration_time.py`, 52 of 60 failing at 2a2b67a; `src/care-review.test.ts` written before `care-review.ts` existed but not run before it, because the test runner was not available to me until the code existed), then `app/care_proposals.py`, `care-api.ts`, `care-review.ts` and `CarePanel.tsx`; spec item 26, plan and convergence updated. The spec, plan and task notes were again written after the code; the tests were first. The browser test was not extended.
- 3.23 F1 am/pm with minutes, day-parts, unread sleep length: failing tests first (`tests/test_care_proposals_clock.py`, 121 of 133 failing at 47c1958), then `app/care_proposals.py`; spec item 27, plan and convergence updated. The spec, plan and task notes were written after the code in this task, not before; the tests were first. No frontend, browser, migration or grant change.
- 3.24 Two failed browser tests of hosted run 51736098751: unit test written first in `src/care-review.test.ts` (neither its failure before nor its pass after the fix was observed here, see convergence), then `care-review.ts`; backend test in `tests/test_care_journal.py`; `e2e/care-journal.spec.ts` assertion corrected; spec item 28, plan and convergence updated. The spec, plan and task notes were written after the code in this task. No migration or grant change.
