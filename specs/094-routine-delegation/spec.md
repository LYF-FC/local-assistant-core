# 094 — Routine-level delegation and delegation screen

Base: `main` after PR #122 (spec 093). PR #123. Synthetic data only. ORG-03 remainder.

## Specify

The owner of a shared routine can name another household member who is assigned its future generated tasks. The web client lets owners delegate tasks and routines, and lets a delegate complete or cancel a task delegated to them.

## Clarify

- `POST /api/v1/routines/{id}/delegate` takes `{"scope", "delegate_id"}`; same session, CSRF, origin and scope checks as other routine routes; no revision fence (as 093).
- Owner only (403). Only an `active` routine (409; forgotten 410). Recipient eligibility reuses 093's `eligible_recipient`: shared scope only, active, holding the scope; every ineligible recipient gets the same 409. Naming the owner clears.
- Audit event `routines.delegate`, one per accepted request. Routine revisions have no operation column, so no new history operation; the snapshot carries `delegate_id`.
- A change counts as a human change (the database seal requires it for anything but worker progression) and is refused with 429 at the existing limit.
- The worker assigns `delegate_id`, else the owner. When the delegate is deactivated or no longer holds the scope, the worker assigns the task to the owner and ends its source reference with "delegate unavailable, assigned to creator"; the delegation itself is untouched. The worker writes no audit event or revision for the fallback; the source reference is the only trace (owner decision, 9 December 2026). The check takes no lock. Existing tasks are not reassigned. Reminders stay the owner's.
- The screen needs eligible members and no directory existed, so this slice adds `POST /api/v1/tasks/recipients` with `{"scope"}`: id and display name of at most 50 other active holders of the shared scope; empty for private scopes; audited as `tasks.recipients`. This is an addition beyond the approved list, for owner review.
- Lock order: the actor's user, session and grant rows, then the recipient's user and grant rows, then the routine row, so a non-owner acting on the routine cannot wait in a cycle with a delegation.
- Database rules in 0043: a delegate only on a `household_shared` routine (`ck_routine_delegate_scope`) and never on a forgotten one (`ck_routine_delegate_state`); a delegate change is a counted change in the routine seal; each history snapshot must carry the parent's delegate. Downgrade restores 0027's seals and drops the column.
- The owner accepted the recipients route on 9 December 2026. The client rejects a delegate on a private routine or one equal to the owner.
- This supersedes spec 093's "no screen control" and "no routine-level delegation" for the task and routine screens.
- Browser tests run in hosted CI only; the new case is in the already enabled `routines.spec.ts`.

Out of scope: REV-02 lifecycle, delegate notifications, calendar writes, external delivery, monthly/exception recurrence (086).
