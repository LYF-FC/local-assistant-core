# Spec 106 — Unified Home dashboard

CORE-08 / UI-01 / Gate 2 (gap-list item A4). Source: the slice brief (proposed by the A8 planner, reviewed by A1 for
MVP scope, released under the owner's standing delegation, which this text does not treat as acceptance of the
slice), with A1's clarification of the current synthetic Everyday MVP sequence. Based on `main` at `3bd7733`
(PR #138 merged). No dependency on PR #140 or on spec 105. Synthetic data only. This text is not a review verdict or
acceptance.

## User story

After signing in, a person lands on one **Home** screen for one granted scope. It shows, side by side and each with
its own read time and availability: today's agenda, pending approvals, reminders, failures, a keyword box that
continues in the existing search, and (for a technical administrator only) the infrastructure observations. Every
widget links to the full view that owns its records and actions. Nothing on Home can decide, cancel, snooze,
acknowledge, retry, file, send or complete anything.

## Requirements

- R1. A new **Home** view is the first button of the records navigation and the view shown after sign-in.
  Switching view, changing scope, hiding the tab, signing out or letting the view expire discards everything Home
  held. Nothing is read until the person presses **Refresh Home** (the existing "nothing is read until you do"
  pattern); each widget shows a readable idle note until then.
- R2. Home composes only existing authorized reads, for the one selected scope and the viewer's own session:
  agenda = `POST /calendars/briefing` (one day, today in the browser's timezone); approvals =
  `POST /approvals/query`; reminders = `POST /reminders/query` (state `all`); failures = `POST /filing/query` and
  `POST /notifications/query`, each for `failed` and `unknown`; infrastructure = `POST /operations/read` **only** when
  the session holds `technical_admin`. At most eight reads per refresh (seven without `technical_admin`). No new
  route, field, permission, audit event or write.
- R3. Each source has its own state, `available` (with its own read time) or `unavailable`. One failed source never
  empties or hides another, and "unavailable" is never worded as "none". Failures lists its four sources separately.
- R4. Strict validation. Every payload goes through the existing strict parser of its module; an unexpected key,
  scope, owner, state or order makes that source unavailable. A private-scope briefing that holds another person's
  calendar, task or routine is unavailable (same rule as the Daily overview).
- R5. Authority denial (401, 403, 404, 410) from **any** source discards the whole view, shows the existing denial
  wording and signs the screen out on 401. A scope the session does not hold is refused before any request.
- R6. Expiry. The view lives at most 60 s (`VIEW_LIFETIME_MS`) and no longer than the briefing's `valid_until`, the
  operations snapshot's `valid_until` or the earliest pending approval's `expires_at`. On expiry every widget is
  cleared and says so. Hiding the tab clears it. A response that arrives after a newer refresh, a scope change, a
  view change or an abort is dropped (generation and abort guards, as in the attention inbox).
- R7. **Agenda** shows the briefing's notice, its limit notes, each calendar source with its freshness wording, the
  occurrences with their freshness and marks, and the overdue/due tasks and routine items the briefing carries, using
  the Daily overview's wording. No free-day claim when a source is not `available`. Link: Calendar and briefing for
  the same scope, day and timezone.
- R8. **Pending approvals** shows the first page of the attention inbox's approvals source read-only (action type,
  requested/expires times, who requested) with the inbox's "awaiting a decision, may change" wording and a bounded
  preview (five rows); it says plainly when more exist. It has no approve, reject, cancel, snooze or consume control
  and shows no payload, hash or policy. Link: Approvals view.
- R9. **Reminders** shows your own scheduled and delivered in-app reminders on the first page (preview of five), with
  the Daily overview's honest delivery wording. Link: the scope's reminder view.
- R10. **Failures** shows, for each of filing-failed, filing-unknown, notification-failed and notification-unknown,
  either "N shown on the first page" (plus "more exist; not a complete count" when the page is full) or
  "unavailable". "Unknown" is worded as unconfirmed, not as failed. Link: Attention inbox.
- R11. **Authorized search** holds a keyword box. Pressing **Search from Home** validates the query with the
  existing `validQuery` and opens the existing Search records view with the scope and keywords **prefilled** and not
  yet run; the person presses the Search button there. Home runs no search, shows no result and keeps no query after
  the hand-off. The widget is shown only for a session that can use Search records (a household or member scope);
  otherwise it says it is not available for this account.
- R12. **Infrastructure status** appears with data only for a session holding `technical_admin`: the service
  observations list of the Operations overview, with its "configuration is not reachability; unknown does not mean
  healthy" wording. For every other session it shows an explicit "not available for this account" note, **no
  operations request is made**, and health is never inferred. A `technical_admin` session with no record scope still
  gets this widget. Link: Operations overview (technical administrators only).
- R13. Accessibility and layout: native buttons, links in the navigation order, each widget a named region with a
  heading, status text in a `role="status"` line, no hover-only or colour-only state, no horizontal scroll at 390 px.
- R14. No data leaves the private environment. No storage: nothing is written to local/session storage, the URL or
  cookies beyond the existing session; the search hand-off keeps the query in memory only until the Search view
  mounts.

## Clarifications

These are the engineer's reading of the slice brief and A1's note, not owner answers.

- C1. `home` is the initial view after sign-in (slice brief decision 1; A1: "Home may be the default after sign-in").
  The Memory view and every other view stay reachable from the navigation. Existing browser specs that treated
  Memory as the landing view are adapted to click it.
- C2. Search hands off by prefilling the Search records view, not by running it, so the search keeps its own
  60-second privacy deadline, scope check and explicit submit (slice brief decision 2; A1: "keep search in the
  existing authorized flow").
- C3. The infrastructure widget is an explicit note for everyone except `technical_admin` (slice brief decision 3;
  A1: "do not fetch operations data for a non-technical-admin").
- C4. "Existing scope/day selection": Home offers the granted-scope selector and reads **today** in the browser's
  timezone. Choosing another day or timezone stays in the Daily overview and Calendar views, which the agenda link
  opens with Home's scope, day and timezone.
- C5. Refresh is explicit rather than automatic on landing. This keeps one rule across Overview, Inbox, Search and
  Operations and avoids reads (and their audit events) on every sign-in. It is a product choice to confirm
  (open question 1).
- C6. Failures counts come from the first page of each existing source (at most 25) and are never presented as totals.
- C7. Reminders uses state `all` and filters scheduled/delivered in the browser, the same read the Daily overview
  makes, rather than adding a request per state.
- C8. The operations snapshot is the only infrastructure read Home makes; audit, worker, recovery, capacity and work
  status sections stay in the Operations overview.

## Out of scope

Any backend route, field, migration, database grant, permission or audit-event change (none is needed; a widget that
cannot be served by an existing read shows an explicit unavailable state); semantic search and the approval policy
matrix (specs 105 and 102); combined ranking, semantic or result widgets inside Home; polling or auto-refresh; tasks
and documents widgets; real data, connectors, host access, mobile acceptance and Gate 2 acceptance itself.

Migrations and database grants are the owner's decision. None is proposed here, so nothing awaits owner approval; if
the owner wants a server-side Home summary endpoint or a Home audit event, that is a backend change that **awaits
owner approval** and is not part of this slice.

## Open questions (not answered by the owner)

1. Should Home read automatically on landing instead of on **Refresh Home**?
2. Is Home the right default for every account, including technical-administrator-only accounts, or should the
   default depend on scope?
3. Should the dashboard also carry tasks or document-review widgets (the register's CORE-08 text lists tasks)?
4. Should Home offer its own day picker rather than today only (C4)?
5. Should the search hand-off run the search immediately instead of prefilling it?
6. Does this composition satisfy the Gate 2 "dashboard exposes agenda, pending approvals, reminders, failures and
   authorized search" criterion? Only the owner can accept that, and Gate 2 also waits for the private host.
