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
- The briefing audit event records released routine identifiers and revisions, no text.
- Lock order: routines, then tasks.
- The daily overview shows the section with a "Routine" label and withholds the whole briefing if any item belongs to another user. The calendar panel's own briefing view does not render it.

## Out of scope

Calendar writes, recurrence vocabulary, external delivery, delegated recipients, gate promotion.
