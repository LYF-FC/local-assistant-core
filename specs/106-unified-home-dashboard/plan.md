# Plan — Spec 106

Frontend-only composition. No backend, migration, grant, route or audit change.

## Design

- `frontend/src/home-dashboard.ts` (new, no React). `loadHome(session, scope, signal)` runs the existing readers in
  parallel and returns one `Home` value: `agenda` (`getBriefing`, one day, plus the Daily overview's private-owner
  checks), `approvals` (`listApprovals`), `reminders` (`listReminders`, state `all`, filtered to scheduled/delivered),
  `failures` (four of `listFiling` / `listNotifications`) and `infra` (`readOperations`, only when the session holds
  `technical_admin`, otherwise `{state:"not_granted"}` with no request). Each source settles to
  `{state:"available", readAt, data}` or `{state:"unavailable"}`; a denial status (reuse `isDenial`) from any source
  throws `HomeDenied` and discards everything. `deadline()` = min(start + `VIEW_LIFETIME_MS`, briefing and snapshot
  `valid_until`, earliest approval `expires_at`). Also: `searchHandoff()` (validQuery + granted scope), `expired()`,
  preview helpers and wording constants. No new parser: parsing stays in the existing modules.
- `frontend/src/HomeDashboardPanel.tsx` (new). Same lifecycle as `AttentionInboxPanel`: `generation` ref, abort
  controller, expiry timer, `visibilitychange` clear, membership effect. Six named regions, each with its own
  note and its link. Buttons: Refresh Home, Search from Home, one link per widget.
- `frontend/src/RecordsWorkspace.tsx`: `home` view, first nav button, initial state; `onOpen` mapping to the existing
  destination and view handlers; search hand-off state passed to `RecordSearchPanel`.
- `frontend/src/RecordSearchPanel.tsx`: optional `initialQuery` / `initialScope` props applied once on mount after the
  existing clear, prefilling without running and arming the usual deadline.
- `frontend/src/daily-overview.ts`: the per-event freshness text moves out of `DailyOverviewPanel` into an exported
  helper so Home and the Daily overview word it identically (behaviour unchanged).
- `frontend/src/styles.css`: a small grid for the widget layout (stacks at narrow widths).

## Safety and negative cases

- The infrastructure read is guarded in `loadHome` itself, not only in the panel, so a regression in the panel cannot
  cause a non-admin fetch. A unit test asserts zero `/operations/` requests for a non-admin.
- Scope is checked against the live session before any request; a scope change, new session or membership change
  clears held data (membership effect and scope handler), so a prior scope's snapshot is never rendered for another.
- Approvals carry no decision control; the unit and browser tests assert the widget holds only link/refresh buttons.

## Tests

- Vitest `home-dashboard.test.ts`: read set and request shape, no write method, admin gating, per-source
  unavailable (transport, 5xx, invalid payload), strict validation cases, denial of every source, abort, deadline
  and expiry, hand-off validation, failure counts and the "more" wording.
- Real-stack Playwright `frontend/e2e/home-dashboard.spec.ts`, run in the existing inbox fixture phase of
  `scripts/test-containers.sh` (same fixtures, same read-only `check`): six widgets with real records, non-admin
  infrastructure note and zero operations requests, `technical_admin` observations, expiry with a mocked clock,
  no decision control, search hand-off, no storage, 390 px layout.
- Adapt the six specs whose login helper waited for the Memory region.

## Risks

- Browser and PostgreSQL tests cannot run in this environment; the browser spec is written and wired but unrun here.
- Changing the landing view touches every spec that assumed Memory. Only the six that asserted the Memory region
  after sign-in were found by search; any other implicit dependence would show only in hosted CI.
