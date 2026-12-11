# Spec 100: calendar-derived needs and suggested next actions

ORG-02 / MVP-02, Gate 4 synthetic subset. Follow-up to spec 090, slice 2 of 2 (DECISIONS.md, "MVP scope, order and calendar coupling", 9 December 2026): calendar-derived needs and suggested next actions, and "calendar-derived needs must say when freshness cannot be trusted". The details below come from the slice brief, which the slice planner wrote and which was released by standing delegation. Synthetic data only. No provider, network or model call. This document claims no status change and no gate acceptance.

## What changes compared with specs 090 and 099

Both stay as merged and are not edited.

- Spec 090 invariant 1 ("no rule reads calendar data") is relaxed for **one** rule, `calendar_overload_day`. Every other rule still reads no calendar data.
- The briefing's candidate notice is reworded to say so.
- Spec 099's state table must accept the new rule, which needs a migration (below).

## Calendar rule

| Rule | Fires on | Source | Visibility | Cap order |
|---|---|---|---|---|
| `calendar_overload_day` | a calendar source with **more than 6** events on at least one requested day | `calendar_source` | the sources the briefing itself composes (own, or any in household shared; active; first 25 by id) | source id |

- Events counted are the non-cancelled, readable events the briefing places on that day, counted per source before the 100-event list cut. All-day and continuing events count on each day they cover.
- One candidate per source, however many requested days are over the bound. It carries identifiers only: no day, title or count. Code `calendar_overload_day:<source id>`, `label: "candidate"`.
- 6 is a fixed constant, not a setting.
- At most 25 candidates; `truncated` is also true when the briefing left calendar sources out or cut a series expansion, since an overloaded day may then be unexamined.
- The candidate has one extra field, `freshness`: `trusted` only when the source's state is `available`; `untrusted` for `stale`, `unavailable`, `blocked`, `unknown_coverage` and `limit_reached`. An untrusted source still produces its candidate. Both views say "freshness cannot be trusted". A source with too few stored events produces nothing; its own state line still shows that it is not current.
- No other candidate has `freshness`.

## Suggested next actions

Briefing version 2 only; computed on read; no model, table or control.

```json
"next_actions": {
  "items": [{"action": "review_task", "source": {"type": "manual_task", "id": "<uuid>"}}],
  "truncated": false
}
```

| Action | One per | Visibility | Cap order |
|---|---|---|---|
| `review_task` | open overdue manual task (due before the start of day 1) | as `task_overdue` | due time, then id |
| `decide_approval` | pending, unexpired approval | as `approval_pending` | id |

At most 25 per action; `truncated` when more exist. A viewer's dismiss or snooze of a candidate does **not** remove the matching next action (open question 5).

## Candidate choices

Confirm and a time-limited snooze work for `calendar_overload_day` through the spec 099 routes, kept per viewer, scope and **source**. Because a candidate names no day, a choice applies to that calendar's overload on **every** day, including days not yet seen, until it is replaced (or, for a snooze, ends). The views say this on each such candidate. An action is accepted for any active calendar source the viewer can see; it does not check the day's event count, as spec 099 does not check date windows.

Permanent dismiss is withheld for this rule until an undo exists (owner decision, 11 December 2026). The views offer no Dismiss on it. `POST /api/v1/needs/dismiss` with this rule answers 422, writes the `needs.dismiss_withheld` denial and leaves any stored choice as it was. A dismissed row already stored for the rule (an earlier build of this branch could write one) hides nothing: the candidate returns unconfirmed, and a confirm or snooze replaces the row. Every other rule keeps dismiss.

## Migration: approved for this scope

`0048_needs_calendar_rule` (after `0047_needs_candidate_states`) replaces the constraint `ck_needs_candidate_rule` so that it also allows (`calendar_overload_day`, `calendar_source`). No table, column, role or grant is added or changed. Downgrade **deletes** the choices stored for the new rule and restores the old constraint; those confirmations and snoozes do not come back on a new upgrade. The slice brief expected no migration; without this one the database refuses a choice for the new rule. The owner approved this migration for the scope above on 11 December 2026 (DECISIONS.md). The constraint does not itself forbid a dismissed row for the new rule; the application does.

## Audit

`calendar.briefing` keeps released candidate codes under `needs` and, in version 2, records released next actions as `<action>:<id>` under a new key `next_actions`, before release.

## Interface

The parser accepts the new rule only with a `freshness` of `trusted` or `untrusted` that agrees with the state of that calendar in the same briefing, and refuses `freshness` on other rules. It requires `next_actions` in version 2 and refuses an unknown action, a wrong source type, a duplicate, more than 50 items, and a `review_task` for a shown task that is not overdue.

## Questions

| # | Question | Taken here |
|---|---|---|
| 1 | Trigger of the calendar rule | Owner, 11 December 2026: more than 6 events from one source on one day. |
| 2 | Untrusted source | Owner, 11 December 2026: show the candidate, visibly marked. |
| 3 | Audit key for next actions | Not answered. Separate key `next_actions`. Alternative: fold into `needs`. |
| 4 | Next-action set | `review_task` and `decide_approval`, read-only. The owner kept the suggested actions read-only. |
| 5 | Should a dismissed or snoozed candidate also hide its next action? | Not answered. No. |
| 6 | Is a choice covering all days of one calendar acceptable? | Owner, 11 December 2026: yes, for confirm and time-limited snooze; no permanent dismiss until undo exists. |
| 7 | Migration `0048` | Owner approved it for this scope, 11 December 2026. |

## Out of scope

Multi-day planning, search, approval policy, history export of choices, a screen to restore dismissed candidates, controls on next actions, live providers, calendar writes.
