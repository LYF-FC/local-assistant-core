# 093 tasks

Order and decisions for the delegation slice. Branch engineering; plan folded in.

## Decisions

- Migration numbering: `0042_task_delegation` revises `0041_recovery_observations`, the head of `main` when this slice was prepared. Later migrations on other branches number by merge order.
- Lock order: actor user, session, grant, then the recipient's user and grant rows, then the task row. The recipient is locked before the task so a concurrent administrator disable cannot deadlock a delegation.
- Rollback: downgrade clears assignees that differ from the owner, relabels `delegated` history as `corrected`, restores the owner-only assignee check and the 0020 history seal.

## Tasks

- [x] T001 `backend/app/manual_tasks.py` delegate operation, assignee closing, recipient eligibility; covered by `test_task_delegation.py`.
- [x] T002 `backend/app/task_routes.py` route `POST /api/v1/tasks/{id}/delegate`; covered by the strict-request and CSRF test.
- [x] T003 `backend/app/task_reminders.py` reminder cancel by a delegate writes no actor; covered by `test_assignee_closes_delegated_task`.
- [x] T004 `backend/app/models.py` and `backend/alembic/versions/0042_task_delegation.py` assignee check (shared scope only), `delegated` operation, history seal; covered by `test_task_delegation_postgres.py` (seal, check, round trip).
- [x] T005 leakage inventory and support: route registered as swept `mutation:delegate`; covered by the inventory and sweep tests.
- [x] T006 frontend: `tasks-api.ts` strict assignee rule and `assigneeText`, `DailyOverviewPanel.tsx`, `TasksPanel.tsx` wording; covered by `tasks-api.test.ts`.
- [x] T007 documentation: `docs/MANUAL_TASKS_AGENDA.md`, master Gate 5 entry, register ORG-03, generated views.
- [x] T008 negative and sensitivity tests: assignee-authored history rejected for correct/delegate/reopen, stale revision, no-grant and admin-only actors, body scope mismatch, lock-order capture, foreign assignee on a private task.
