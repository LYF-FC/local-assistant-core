# Spec 099: needs-candidate controls

ORG-02 / MVP-02, Gate 4 synthetic subset. Owner-queued follow-up to spec 090, slice 1 of 2 (DECISIONS.md, "MVP scope, order and calendar coupling", 9 December 2026). Synthetic data only. No provider, network or model call. This document claims no status change and no gate acceptance.

## What changes compared with spec 090

Spec 090 stays as merged and is not edited. This slice relaxes three of its statements, on the owner decision above:

- overdue tasks **are** candidates now (`task_overdue`);
- a candidate **can** be `confirmed: true`;
- there **is** a write path (confirm, dismiss, snooze), with one new table.

## Clarifications

The scope listed five open items. The slice was queued by the owner decision of 9 December 2026 (confirm/dismiss/snooze and the two new rules); that decision does not approve the migration or the grant; for the rest the scope's proposed defaults are used. **The owner has not answered items 2 to 5 separately; they are for review in the pull request.**

| # | Question | Taken |
|---|---|---|
| 1 | Slice boundary | Both new rules and confirm/dismiss/snooze are in this slice (the task title says so). Calendar-derived needs and suggested next actions are not. |
| 2 | Who sees `approval_pending` | Anyone holding a current grant on the scope, as the approvals list does. Bound approvers get nothing extra. |
| 3 | Snooze bound | An explicit timestamp with a zone, after now and at most 90 days after now. No presets. |
| 4 | Audit events | `needs.confirmed`, `needs.dismissed`, `needs.snoozed`; denials `needs.*_denied` / `needs.not_found` / `needs.invalid_snooze`. They fall outside the technical audit summary, which counts only `auth.`, `admin.` and `operations.` events. |
| 5 | Migration number | `0047_needs_candidate_states`, after `0046_routine_holidays` on `main` at `910fb5b`. |

Decided during implementation, where the scope did not say:

- Controls apply to all seven rules, not only the two new ones.
- The latest action wins. A snooze replaces a confirmation or dismissal; when it ends the candidate returns unconfirmed. So `state` is empty on a snoozed row, and a row has exactly one of `state` and `snoozed_until`.
- State is applied before the 25-item cap, so dismissed items never use up a rule's places. The exception is `task_due`, which still examines only the briefing's own 25-task list (spec 090 limit).
- An action is accepted only for a record that the viewer could currently see under that rule; anything else answers 404. The action does not know which day was displayed, so for the two task rules and the routine rule it checks everything except the date window.
- A legacy approval with no expiry counts as unexpired, as the scope states, although the approvals screen does not list it.

## Rules added

| Rule | Fires on | Source | Visibility | Cap order |
|---|---|---|---|---|
| `task_overdue` | active, open manual task with `due_at` before the start of day 1 | `manual_task` | own tasks, or any in household shared | due time, then id |
| `approval_pending` | approval in status `pending` whose `expires_at` is empty or later than now | `approval` | any holder of the scope grant | id |

Both follow the existing shape: code `<rule>:<first source id>`, `label: "candidate"`, identifiers only, at most 25 per rule, `truncated` when more exist. They are listed after the five spec 090 rules.

## Candidate state

State belongs to one viewer: (viewer, scope, rule, first source id). It never changes the underlying record, and never affects another member's view.

| Stored | Briefing shows |
|---|---|
| nothing | the candidate, `confirmed: false` |
| `confirmed` | the candidate, `confirmed: true` |
| `dismissed` | nothing |
| `snoozed_until` later than now | nothing |
| `snoozed_until` reached | the candidate, `confirmed: false` |

Snooze time is judged against the server clock, whatever day the briefing is asked for.

## Interface

`POST /api/v1/needs/confirm`, `/dismiss`, `/snooze`. Body: `scope`, `rule`, `source_id`; snooze adds `until`. Session, CSRF, origin and current scope grant are checked as for other scoped writes. The audit event is written in the same transaction, before release; if it cannot be written, nothing changes.

Both briefing views show Confirm, Dismiss and Snooze on each candidate and reload the briefing after an action. The parser accepts the two new rules and a boolean `confirmed`, and still refuses unknown rules, unknown record types, a non-boolean `confirmed`, a relabelled candidate, and a `task_overdue` source that the same briefing shows as not overdue.

The spec 090 invariants about calendar coverage, one scope, version 2 only, and recording released codes under `needs` are unchanged.

## Limits

- No undo screen: a dismissed candidate cannot be listed or restored from the browser. A later confirm or snooze through the API replaces the state.
- A dismissal lasts as long as the record id. Moving a routine's end date or a task's due date does not bring a dismissed candidate back. `task_due` and `task_overdue` are separate rules, so dismissing one does not dismiss the other.
- State rows hold identifiers only and stay after the record is forgotten. They are not part of any history export.

## Out of scope

Calendar-derived needs, suggested next actions, multi-day planning, approval policy, search, delegation of candidates, live providers.
