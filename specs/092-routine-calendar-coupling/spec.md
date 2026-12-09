# Spec 092 — routine occurrences in the daily briefing

Scope: Gate 5, ORG-03, REM-01. Synthetic data only. No schema change, provider, calendar write or outbound effect.

## Contract

`POST /api/v1/calendars/briefing` with `horizon_days` (response version 2) adds:

- `routines`: at most 25 items, ordered by the calendar agenda key (entries without an instant first, then by instant), never merged into `events`. Each item has `id` (occurrence receipt), `origin: "routine"`, `routine_id`, `owner_id`, `title`, `local_date`, `due_at` (ISO with offset, or null for a skipped local time), `outcome` (`created`, `missed`, `dst_gap`), `task_id` and `task_status` (`open`, `done`, `cancelled`, or null).
- `limits.routines` (`shown`, `truncated`, `omitted_at_least`) and `limits.unreadable_routine_items`. `limits.unreadable_items` keeps its calendar-only meaning.

Version 1 (no `horizon_days`) is unchanged.

## Rules

- Source: existing `RoutineOccurrence` rows only. Planned slots the worker has not recorded are not shown.
- Visibility: creator-only in the selected scope, as for routine occurrence reads, including in the shared scope. Forgotten routines are excluded.
- Placement: by `due_at` inside the requested display days. A skipped local time is placed by its local date.
- `title` is the linked task's current title, otherwise the routine's. `task_status` is the linked task's current status.
- The briefing audit event records released routine identifiers and revisions (`routines`) and the identifier and revision of every linked task whose title or status was released (`routine_tasks`), no text.
- Lock order: routines, then tasks.
- The daily overview shows the section with a "Routine" label and withholds the whole briefing if any item belongs to another user. The calendar panel's own briefing view does not render it and therefore does not print routine limit notes.
- The browser parser requires the routine section, its limits and the unreadable count in every version 2 response, as it does for needs candidates; duplicate item ids and a `shown` count that differs from the items are refused.

## Overlap with spec 090

Spec 090 adds `needs_candidates` to the same response. The two sections can name the same routine and neither suppresses the other: a `routine_window_ending` candidate is an unconfirmed, identifier-only hint over `ends_on` (the viewer's own routines, or any routine visible in the shared scope), while a routine item is the receipt of a recorded occurrence of the viewer's own routine. A one-day routine whose occurrence is recorded yields one item and one candidate for the same routine id (and a `task_due` candidate for its task). In the shared scope a candidate can name another member's routine id; this spec never shows another member's receipt. This spec extends `limits` with the two routine entries; spec 090 leaves `limits` unchanged and its `truncated` flag is separate.

## Owner decision

Only receipts the worker has written are read, so planned future dates never appear. Whether this read-only exposure satisfies the Gate 5 "calendar coupling" item is left to the owner; no status word changes. Whether the Calendar panel should also render the section is open; it currently does not.

## Deviations and limits

- The query window is the requested display days widened by two local dates, then filtered by instant, because a routine's local date can differ from the display date by its own timezone.
- Every one of the caller's own non-forgotten routines in the scope is read under a share lock, not only those shown.
- A skipped local time is placed by its local date in the routine's own timezone, not the display timezone.
- The title is the linked task's current title while that task is active, otherwise the routine's. The linked task's title and status are released text; the audit event records the task identifier and revision.
- The cap of 25 applies to the merged list after sorting.
- The same task can appear twice in the overview: under open due tasks and as a routine item labelled "Task open".
- The browser asks for one day; the API accepts 1 to 7.
- The briefing leakage sweep sends version 1 only and was not extended; creator-only visibility is pinned by the SQLite negative and by a second-member case on PostgreSQL under the restricted role.

## Out of scope

Calendar writes, recurrence vocabulary, external delivery, delegated recipients, gate promotion.
