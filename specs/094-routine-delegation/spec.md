# 094 — Routine-level delegation and delegation screen

Base: `codex/muse-spec093-durable` (`dd670dd`). Synthetic data only. ORG-03 remainder.

## Specify

The owner of a shared routine can name another household member who is assigned its future generated tasks. The web client lets owners delegate tasks and routines, and lets a delegate complete or cancel a task delegated to them.

## Clarify

- `POST /api/v1/routines/{id}/delegate` takes `{"scope", "delegate_id"}`; same session, CSRF, origin and scope checks as other routine routes; no revision fence (as 093).
- Owner only (403). Only an `active` routine (409; forgotten 410). Recipient eligibility reuses 093's `eligible_recipient`: shared scope only, active, holding the scope; every ineligible recipient gets the same 409. Naming the owner clears.
- Audit event `routines.delegate`, one per accepted request. Routine revisions have no operation column, so no new history operation; the snapshot carries `delegate_id`.
- A change counts as a human change (the database seal requires it for anything but worker progression) and is refused with 429 at the existing limit.
- The worker assigns `delegate_id`, else the owner. No fallback on deactivation or revocation. Existing tasks are not reassigned. Reminders stay the owner's.
- The screen needs eligible members and no directory existed, so this slice adds `POST /api/v1/tasks/recipients` with `{"scope"}`: id and display name of at most 50 other active holders of the shared scope; empty for private scopes; audited as `tasks.recipients`. This is an addition beyond the approved list, for owner review.
- Browser tests run in hosted CI only; the new case is in the already enabled `routines.spec.ts`.

Out of scope: REV-02 lifecycle, delegate notifications, calendar writes, external delivery, monthly/exception recurrence (086).
