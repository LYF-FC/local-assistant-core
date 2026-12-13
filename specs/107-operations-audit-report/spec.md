# Spec 107 — On-demand operations audit report

OPS-10 / Gate 10, first synthetic composition slice. Source: the slice brief, proposed by the A8 planner. A1
reviewed it and bounded it to a synthetic, on-demand composition of existing reads; that bounded scope is what this
slice cites. This text asserts no owner delegation or approval beyond what A1's record documents, and treats the brief
as neither owner acceptance nor an owner answer to any open question below. Starting brief base: main `62b7cdd` (the
brief named `3bd77331`, and no dependency on Spec 105 or 106). That base is distinct from reconciled main `4a612212`
(PR #143), which the branch has since merged in. Synthetic data only. Branch engineering. Not a review verdict, merge
or acceptance.

## User story

A technical administrator opens the Operations panel and takes one explicit action, **Generate operations audit
report**. They get, on one screen, the count-only audit summary for the last 24 hours and the last 7 days, the
queue-level overdue and stalled states, and the latest capacity samples. Each stream says when it was observed, how
much of it is covered, and what it cannot show. Nothing is read until they ask.

## Requirements

- R1. The report lives in the existing Operations panel and appears only for a session with `technical_admin`.
  Without that scope the component renders nothing, and the generate action refuses before any request.
- R2. **Generate** (and **Refresh**, the same action once a report is shown) reads only the existing operations
  endpoints, once each: `audit-summary` with window `24h`, `audit-summary` with window `7d`, `work-status` and
  `capacity-status`. Same session, CSRF, scope grant, strict response parsers and committed-before-release audit
  event as the sections that already use them. No new route, field, permission or authority.
- R3. Each stream shows its observation time (the read's `checked_at`) and one coverage state:
  **Complete for what this read covers**, **Partial** or **Unavailable**.
  - Audit: complete when both windows loaded, partial when one did, unavailable when neither.
  - Work: partial while the read itself lists queues it does not observe (today calendar sync, routines and work),
    so it is never complete in practice; unavailable when the read failed.
  - Capacity: complete when both categories are observed, partial when some are stale or not observed, unavailable
    when the read failed or no category has ever been sampled.
  - A failed read is never shown as zero, none observed or healthy.
- R4. Limits are shown with the data, not in a separate help text:
  - Audit: access changes are one combined category (accounts, passwords and grants are not separated); outcomes
    are only succeeded, denied or other, so particular errors are not distinguished; the 24h and 7d windows overlap
    and are not added, subtracted or compared; a window older than retained history looks like a quiet one.
  - Work: one state per queue, no counts or ages; not a worker-health check.
  - Capacity: a latest sample is not a trend; no history exists, so no change over time is shown.
- R5. No inferred counts, trends or health. The report shows values exactly as the reads returned them. It shows no
  raw audit event, identifier (including the actor), actor-supplied text or private payload.
- R6. The report is held in component state only, with 60-second validity (the earliest of 60 seconds and every
  loaded read's `valid_until`). It is cleared on expiry, a hidden tab, sign-out, change of user, CSRF token or scope
  membership, and unmount. In-flight requests are aborted, and a response that still arrives after any of these
  (or after a newer generate) is discarded unread. Nothing is persisted, downloaded or sent.
- R7. A 401 from any read clears the report and signs out through the existing handler. A 403, 404 or 410 from any
  read means access was lost: the whole report is cleared and the fixed access message is shown, including when the
  other reads succeeded (no half-authorised report is kept), without signing out. Any other failure of one read
  (including a response the strict parser rejects) leaves that stream unavailable; failure of all four shows one
  fixed message and no report. Server error text is never displayed. Where a 401 and a 403 arrive together, 401 wins.
- R8. While the four reads are in flight, the existing status line (`role="status"`) says so in words, the report
  region carries `aria-busy`, and the action is disabled so it cannot start a second generate. The pending text is
  replaced by the outcome and never left behind after a discard.
- R9. Expiry is binding, not only a timer: a report is never put on screen when the earliest of 60 seconds from the
  start and every loaded read's `valid_until` has already passed when the reads finish; the screen then shows the
  expired message and no data.

## Clarifications

1. **Four reads, four audit events.** One generate makes four operations reads, so four `operations.*` audit events
   are committed (each metadata-free and already classified `operations_read`). The screen says so. A combined
   backend read would avoid that but needs a new route and is out of scope.
2. **Access changes.** The audit summary has an `access_change` category, so its counts are shown. What it cannot do
   is separate accounts, passwords and grants, or tell denied from rate-limited or failed requests (one `denied`
   outcome). The report states that rather than guessing.
3. **No generated-at time.** The report shows each read's server `checked_at` and adds no client clock reading,
   because a client clock is not a trustworthy observation time.
4. **Capacity with no sample.** A capacity read in which nothing was ever sampled is shown as Unavailable (there is
   no observation to cover), each category worded "not observed; no sample recorded". This is the state of every
   deployment today, because no writer exists (Spec 096).
5. **Parallel reads.** The four requests are issued together and share one abort signal. Existing sections keep their
   own state; the report does not read from them.

6. **Review correction (A4 report).** The independent A4 report for head `68a0d53` was not available to this
   correction; the task text named the points, and they are taken as listed: binding 60-second expiry, missing and
   stale streams, all reads failing, zero requests for a session without `technical_admin`, a 403 scope loss and a
   sign-out while a read is in flight, accessible pending status, deterministic synthetic browser fixtures including
   capacity, proof that the container lane selects the cases, and corrected test claims. R7 (403 handling), R8 and R9
   were added or tightened for these; no read, route, field or authority changed.
7. **403 versus partial.** The first version treated a 403 like any other failure and kept the other three streams
   on screen. That showed data the session had just lost the right to read, so a 403, 404 or 410 now clears all.
8. **Non-administrators.** A session without `technical_admin` has no Operations navigation, so the report never
   renders and no operations request is made; the component also refuses before any request if it were rendered.

## Out of scope

No migration, role grant, audit projection, persistence, retention, scheduled or periodic job, outbound delivery,
download, alerting, threshold, trend, 30-snapshot history or real data. The proposed migration 0050 and snapshot
history are deferred. Periodic reporting and Gate 10 owner acceptance remain open.

## Migrations and grants

None are made or proposed here, and this slice needs none. Any later history, scheduled report or audit projection
would need a migration and database grants; those are the owner's decision and await owner approval.

## Open questions (not answered by the owner)

- Does an on-demand composition of existing reads count toward OPS-10 at all, or only a periodic report?
- Is four audit events per generate acceptable, or should a combined backend read be built first?
- Is "Unavailable" the right word for a capacity stream with no sample ever recorded?
- Should periodic reports, snapshot history (migration 0050), a scheduled job or delivery be built, and with what retention?
- Which environment and scope would the owner use to accept Gate 10? This slice accepts nothing.
- Does the owner confirm the bounded synthetic on-demand scope cited from A1? Not answered; nothing here records it.

## Clarification: sign-out test path

Sign-out coverage in the browser must go through the visible Sign out button so the UI session state changes; a direct logout request tests server revocation only and is covered separately. No new open questions.

## Clarification: held work read in the sign-out case

In the sign-out browser case the held work-status read must be obtained (and checked as a 200 with four queues) while still signed in, and only its synthetic copy is fulfilled after sign-out. The case must not stack the generic synthetic work handler on the held route, because a fallback after sign-out would make a real request without a session. No new open questions.
