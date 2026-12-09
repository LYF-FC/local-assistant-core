# 093 — Manual-task delegation between household members

## Specify

The owner of an open shared manual task can hand it to another household member. The delegate can then mark it done or cancel it. Synthetic data only; this slice adds no screen for delegating.

## Clarify

- `POST /api/v1/tasks/{id}/delegate` takes `{"scope", "assignee_id"}` with the same session, CSRF, origin and scope checks as other task routes. There is no revision fence: the last delegation wins.
- Only the owner delegates, and only while the task is open (409; a forgotten task stays 410). The recipient must be an active user holding the task's scope. Every ineligible recipient gets the same 409.
- Only `household_shared` tasks can name another member. A private-scope task is visible to its owner alone, even to members holding that scope, so delegating it would either widen visibility or assign work the delegate cannot see.
- Naming yourself unassigns. Repeating the current assignment changes no revision. Every accepted request writes one `tasks.delegate` audit event; a change also writes a `delegated` history revision.
- The current assignee may move open → done or cancelled. Reopen, correct, forget, history and further delegation stay with the owner. Losing the scope or being deactivated removes the delegate's authority.
- An owner correction with assignment `unknown` keeps an existing delegation; `me` takes the task back.
- Reminders stay private to the owner and keep their rules. When a delegate closes the task, the owner's reminder is cancelled as before; the reminder history names no actor, and the audit event names the delegate.
- Migration `0042_task_delegation` drops the owner-only assignee check, adds the `delegated` operation and lets the history seal accept the assignee for a completion or cancellation. Downgrade clears cross-user assignees and relabels `delegated` history as `corrected`.
- The web client accepts another member as assignee (shared scope only) and as the actor of a closure. It has no delegate or delegate-completion control. The daily briefing and task detail say "Assigned to another member" or "Assigned to you" for a delegated task; the editor says delegation is API-only and saving keeps it, and the read-only note tells a delegate they can close the task through the API.
- Migration 0042 replaces the owner-only assignee check with one that allows a foreign assignee only when the scope is `household_shared`, so the database itself refuses a delegated private task.
- Lock order for delegation: actor user, session and grant rows, then the recipient's user and grant rows, then the task row, so an administrator changing the recipient cannot form a cycle with an open delegation.

## Out of scope

Delegation screen and routine-level delegation (both added by spec 094), expiry/revocation/offboarding lifecycle (REV-02), notifications to the delegate, calendar writes and external delivery.

## Acceptance

1. Owner delegates a shared task; the delegate sees it and closes it; history and audit name the right people.
2. Non-owner, ineligible recipient, closed or forgotten task and private-scope delegation are refused without change.
3. Restricted PostgreSQL role performs the same flow, the history seal rejects other actors, and 0042 downgrades and upgrades.

Data leaving the private environment: none.
