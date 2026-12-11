# Spec 101 — Literal search over calendar events, routines and approvals

Status: branch engineering. Not merged, not accepted. Synthetic data only.
Source: the slice brief (proposed by the planner, released by standing delegation; not an owner decision).
The search order it follows is the owner's decision of 9 December 2026 in `DECISIONS.md`.
Retained requirements: CORE-08, UI-01, Gate 2 "authorized search".

## Journey

In **Search records**, one submitted keyword query also returns separate Calendar, Routine and Approval
pages, after the Task, Document, Memory and Work-note pages.

## Requirements

- `POST /api/v1/calendars/query`, `/routines/query` and `/approvals/query` take an optional `search`
  (at most 160 characters, no NUL). Absent or blank: the existing listing, with an unchanged response.
- Non-blank: literal, case-insensitive substring match, applied after the existing visibility and state
  filters. Authority, CSRF, grants and commit-before-release audit are those of the listing: a requested
  scope without a grant is a 403, never an empty page. At most 25 hits per page, cursor `after`, no total.
- A search response repeats the query as `search` (calendar and routine responses also add `checked_at`,
  which the view needs to refuse a stale answer). It is in the POST body and the response only, never
  in a URL or an audit row. The existing audit events (`calendar.query`, `routines.query`,
  `approval.query`) record the number returned, as for the listing.
- Approval export is unchanged and refuses `search`.

| Library | A hit is | Matched text | Returned for a hit | Not matched |
| --- | --- | --- | --- | --- |
| Calendar | one active calendar source holding a matching event | manual snapshot: event title and description; provider-mode source: active series and override titles | the listing card, `match_count` and up to 5 matches `{title, status, starts}` | source label, uid, cursor, history revisions, raw provider payloads |
| Routine | one routine that is not forgotten | definition title and details | id, owner, scope, state, revision, times, `can_edit`, title | source reference, holidays, occurrences, history |
| Approval | one pending, unexpired, bound approval | action type | the listing item | payload, payload hash, policy version, any person's identifier |

- Calendar search cannot be combined with the listing's display range (`day`, `days`, `timezone`): that
  would attach whole expanded events to a hit. Such a request is a 422.
- The view keeps spec 067 and 091 rules: independent pages, unavailable is never empty, an authority
  denial (401, 403, 404 or 410) withdraws the whole search, state clears within 60 seconds.
- Routine and Calendar hits can be reread in the view through their existing protected read routes; a
  calendar source with no stored snapshot shows no events there and points to the Calendar view.
  For a provider-mode source the existing read route also returns the listing's `mode` and `sync`
  summary, and the preview shows that sync state (status, blocked reason, last successful fetch)
  in place of the stored `setup_required` data. It lists no synchronized events.
  Approval hits cannot: the read route returns the payload, so review stays in the Approvals view.

No new endpoint, table, migration, database grant, audit event kind or dependency. No migration or grant
awaits owner approval.

## Acceptance check for the provider display

Through **Search records**, a synthetic provider calendar hit and its opened read-only preview both show the
sync status and the last successful fetch, and neither shows `setup_required`.

## Clarifications

Settled by the slice brief: the three libraries; an optional field on existing query contracts; spec 091
limits and audit rules; spec 067 view rules; base `main`.

Settled here by the implementer (each can be changed by the owner):

1. Searchable fields: the table above. The data model has no event location field.
2. Routine search does not match holiday dates or occurrences (definitions only).
3. Sections are appended: Task, Document, Memory, Work, Calendar, Routine, Approval.
4. The existing three audit events suffice. They do not distinguish a search from a listing.
5. A calendar hit carries matched event titles and start values, as Memory hits carry a title.
6. Cancelled events still present in the current snapshot match and are labelled with their status.
7. Expiry or offline status of a calendar snapshot does not hide its events from search; the hit shows
   the source status and fetch time.

## Open owner questions

None of these is answered; the choices above are engineering defaults.

- Whether this satisfies the Gate 2 "authorized search" criterion.
- Approval search has only the action type to match, and today only `validation.noop` can be created,
  so it finds either all pending approvals of the scope or none. Is that wanted, and should approvals in
  other states, or any other text, be searchable?
- Whether calendar source labels or routine source references should match.
- Whether hits should be single events instead of calendar sources.
- Whether audit should record that a query was a search.

## Known limits

- Calendar and routine matching runs in the API process over the actor's visible records until a page of
  hits is filled, with no row or time bound; the calendar search first loads and share-locks every visible
  active source, and provider-mode sources also read their stored series and overrides. Household
  volumes only (a creator holds at most ten calendars and ten routines).
- Calendar and routine text is compared with Python `casefold`; the approval action type with SQL `lower`.
- Provider-mode series are matched on stored titles without expanding the recurrence, so `starts` is the
  series start (or the moved start of an override), not the next occurrence.
- Hits have no "Open full record" jump.
