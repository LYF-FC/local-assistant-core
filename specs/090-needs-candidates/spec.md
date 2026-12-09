# Spec 090: deterministic needs candidates in the scoped briefing

ORG-02 / MVP-02, Gate 4 synthetic subset. Computed on read from existing records. No migration, table, write path, provider, network or model call. Synthetic data only. Status records are updated in the same pull request, as branch engineering, without changing any status word.

## Version gate

`needs_candidates` exists only in briefing version 2 (the request carries `horizon_days`, 1 to 7). A version 1 request keeps its exact keys and notice and runs none of the candidate queries. The calendar panel and the daily overview both request version 2.

## Response

```json
"needs_candidates": {
  "items": [
    {"code": "<rule>:<first source id>", "rule": "<rule>", "label": "candidate",
     "confirmed": false, "sources": [{"type": "<record type>", "id": "<uuid>"}]}
  ],
  "truncated": false
}
```

A candidate carries identifiers only: no title, text, date, path or count. `label` is always `candidate` and `confirmed` is always `false`; no operation can change either. The same records give the same list in the same order: rules in the table order; `task_due` by due time then id; the other rules by the first source id.

## Rules

All rules also require the requested scope.

| Rule | Fires on | Sources | Visibility | Horizon |
|---|---|---|---|---|
| `task_due` | active, open manual task shown in this briefing with `due_at` at or after the start of day 1 and before the end of the last day | `manual_task` | as the briefing's tasks | yes |
| `routine_window_ending` | routine in state `active` or `finished` whose `ends_on` is one of the requested days | `routine` | as routines (own, or any in household shared) | yes |
| `document_review` | active document with `reviewed = false` | `document` | the viewer's own documents only, also in household shared (a viewer cannot review another member's) | current state |
| `filing_failed` | filing execution in state `failed`, not scrubbed, for an active document, with no execution for a later plan revision of that document | `filing_execution`, `document` | record owner only | current state |
| `notification_failed` | notification delivery in state `failed` whose reminder is still on the same cycle and `scheduled` or `delivered` | `notification_delivery` | record owner only | current state |

Never a candidate: overdue or undated tasks; done, cancelled or forgotten records; paused, blocked or forgotten routines; a routine whose stored `ends_on` cannot be read; `pending`, `unknown` or `cancelled` filings and notifications; calendar events and sources; memory records.

## Invariants

1. A candidate needs a positive record. Absent records, and missing, unknown, stale, blocked or truncated calendar coverage, produce none: no rule reads calendar data. The version 2 notice says so, and says an empty list does not mean nothing is needed.
2. Only records visible to the current session in the one requested scope are used. Current grant and session checks are unchanged, including the session re-check before release and the 60-second expiry.
3. Each rule lists at most 25 candidates. `truncated` is true when a rule found more, or when the briefing's own task list was cut (so a due task may not have been examined). It is a boolean, never a count; `limits` is unchanged.
4. The `calendar.briefing` audit event records the released candidate codes under `needs` (version 2 only), before release as before.

## Interface

Both briefing views show a labelled "Needs candidates (unconfirmed)" list with the rule in words and the source references. It has no control. It is part of the briefing state, so privacy clear, scope or day change, hidden tab and expiry remove it with the rest. The parser refuses a version 2 response without the section, with an unknown rule or record type, with a confirmed or relabelled candidate, with a mismatched or duplicate code, or with a `task_due` source that is not among the shown tasks.

## Deviations and limits

- Only the briefing's task list (the first 25 open dated tasks by due time, overdue first) is examined for `task_due`. With 25 or more overdue tasks, tasks due inside the horizon may not be examined; `truncated` is then true.
- The browser requests a one-day horizon; longer horizons are reachable through the API only.
- `ends_on` is a calendar date in the routine's own timezone and is compared with the requested dates as dates, without conversion.
- `document_review`, `filing_failed` and `notification_failed` are not date-bound. They report the state at the time of the request, whichever day is asked for.
- The candidate reads take no row locks. Only identifiers leave, and locking routines after tasks would invert the routine lifecycle's lock order. A record changed concurrently can appear until the next refresh.
- The routine rule reads every visible active or finished routine in the scope before filtering (each identity is limited to 10 routines).
- References are raw identifiers; there is no link from a candidate to its record.
- A superseded or abandoned failure is judged only by the conditions in the table.

## Out of scope

Confirmation or approval, any write, model or semantic inference, live providers, recurrence or forgetting changes.
