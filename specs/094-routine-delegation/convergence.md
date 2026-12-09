# Convergence

Analyze/converge against the approved scope, 8 December 2026.

Matches: migration 0043 chained from 0042 (0042 added no index, so none added); delegate route and rules; worker assignment; screen controls; unit, client and register updates.

Differences from the scope text:

- Added `POST /api/v1/tasks/recipients` (see spec.md); the owner accepted it on 9 December 2026.
- The worker assigns an unavailable delegate's tasks to the creator (owner decision, 9 December 2026); the first version kept assigning to them.
- A routine delegation change counts toward the human-change limit.
- `PROJECT_MASTER.md` gained one branch-evidence line, as `AGENTS.md` requires; no status claim changed.

Evidence in the implementation session:

- 8 December, superseded by the review fixes below: `make frontend policy` passed with 928 frontend tests.
- Backend lint and format: passed. `test_routine_delegation.py`, routines, schema-head and leakage tests: passed.
- Full non-integration backend suite: not green here. Tests in `test_recovery*` and one `test_calendar_fetch` test fail or error. This diff does not touch their code; they were not re-run on an unmodified base.
- 8 December, superseded below: PostgreSQL integration tests, restore drill, browser tests and a live walkthrough were not run.

CI fix, 8 December 2026 (run 48156077835): the hosted browser test failed because the list reload cleared the task "Delegation saved" notice. The notice is now shown once the reload succeeds. The browser test is unchanged and was not run locally.

CI fix, 8 December 2026 (run 48162858320): the new PostgreSQL test got 503 when the recipient completed the generated task. The test ran the worker on a future clock and the completion on the real clock, so the update moved `updated_at` backwards, which the database seals refuse. The completion now uses the worker's clock. Application code is unchanged. The PostgreSQL test was not run locally.

Review fixes, 9 December 2026: merged `main` after PR #122 and the spec 093 review changes; recipient locked before the routine row; database checks and seals added in 0043; worker fallback; leakage sweep exercises a peer delegating to the owner on a shared routine; frontend parser rejects a delegate on a private routine or equal to the owner; extra negative tests. Local runs on a disposable PostgreSQL 17 are synthetic development checks; hosted CI for the head named in the pull request is the evidence. Mutation checks: each new rule and the lock order fail a named test when removed. Not run locally: browser tests, container recovery flows. No agent claim of acceptance.
- Lock order is checked by statement order (`test_delegation_locks_the_recipient_before_the_routine_row`); there is no two-connection concurrency test, which the owner may require.
