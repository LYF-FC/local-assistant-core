# Scoped task and document search — spec067, merged PR #22

Choose **Search records**, select one granted household/member-private scope and enter keywords. Search starts only when submitted. It checks manual task title/details across all statuses and document title/extracted text, including unreviewed text. Sources may be uncertain: results label task state, document review and non-ready extraction. Keyword matching is literal and case-insensitive under the existing server contracts; it is not semantic retrieval or generated advice.

## Pages and failures

Results are grouped by library, at most25 per library page, with independent explicit next-page controls. No combined relevance ranking, global total or complete match count is presented. Requesting the next document page leaves the task page unchanged; later pages and unsearched libraries may contain additional work. A failed or malformed library is unavailable, never called empty. Any authority denial withdraws all results and the query;401 returns to sign-in.

Only the selected granted scope is searched. Shared records can belong to another member and remain read-only; private records must belong to the current actor. Finance, notifications and other libraries are outside this view; calendar, routine and approval search is described below. Technical administration alone grants no supported search scope. Original pending-approval/unified inbox and broader search requirements remain retained.

## Memory and Work notes — spec091, merged PR #121

[Spec091](../specs/091-all-library-search/spec.md) adds two literal-search operations to the same view. It is still not semantic or model search.

- `POST /api/v1/memory/query` matches title, content values and entry type of current memory entries in the selected scope, with the default memory listing's visibility. Expired and forgotten entries never match.
- `POST /api/v1/work/workspaces/{workspace_id}/notes/query` matches note text only, in one assigned synthetic workspace chosen with **Load Work workspaces**. Without a choice, Work is shown as not searched. It needs the Work notes interface opt-in; otherwise it is unavailable.

Both take the query in a CSRF-protected body (160 characters, 25 per page, no total), return metadata plus the title (Memory, up to 160 characters) or note text (Work, up to 246 characters) shown in the result list, never bodies or source references, and audit no query text. A 404 from the Work query marks only Work unavailable; other denials withdraw the whole search. Memory and Work hits reread the current record inside the search view and have no full-record navigation yet. The rules below on failures, denial and expiry apply; a shorter Work retention deadline shortens the whole search.

## Calendar events, routines and approvals — spec101, branch engineering

[Spec101](../specs/101-literal-search-calendar-routines-approvals/spec.md) adds an optional `search` (160 characters, no NUL) to three existing queries. A blank search is the unchanged listing. It is not semantic or model search.

- `POST /api/v1/calendars/query` matches event titles and descriptions in the current snapshot of active sources, and stored series and override titles of provider-mode sources. A hit is the calendar source, with the number of matching events and up to five of their titles, statuses and starts. Source labels and revision history are not matched. A search takes no `day`/`days`/`timezone` range. The view shows a provider-mode hit with its sync status, blocked reason and last successful fetch (not the sync error code), and a manual hit with its snapshot status and fetch time.
- `POST /api/v1/routines/query` matches the title and details of routines that are not forgotten; holidays and occurrences are not matched. A hit carries metadata and the title.
- `POST /api/v1/approvals/query` matches the action type of pending, unexpired, bound approvals only. The payload, payload hash, policy version and people's identifiers are neither matched nor returned. Today only `validation.noop` can be created, so this finds all of a scope's pending approvals or none.

Visibility, CSRF, 403 for an ungranted scope, 25 per page without a total and commit-before-release audit (no query text) are those of each listing. Calendar and routine hits can be reread in the search view; approval hits cannot, and are reviewed in the Approvals view. For a provider-mode source, `POST /api/v1/calendars/{id}/read` returns the same `mode` and `sync` summary as the listing, and the preview shows that sync state instead of the unchanging `setup_required` data. It does not list synchronized events.

## Current sources and navigation

Select **Read current task/document** to reread the protected current source. Search hits contain only metadata, not task details or document bodies. The current task preview can show its dated status/details; the document preview shows provenance/hash/review/extraction metadata. Existing document read receipts include text transiently during validation, but search state/navigation never retains it. Nothing is fetched from a source reference or interpreted as HTML.

A source may have changed since matching. ID, scope, owner, creation identity and monotonic revision are checked before presenting it. Gone/forgotten sources clear the search; stale or mismatched receipts do not become current authority. **Open full task/document record** carries only minimal identity/revision metadata. The destination rereads with current authorization; full document text is retained only in the existing document view, not in search or the workspace navigation target. Source edits keep existing server revision/owner controls.

## Privacy and implementation boundary

Query, result and current-source state stay in memory. Queries use protected POST bodies, never URL parameters, browser storage, telemetry or local exports. Printable nonblank text is bounded to160Unicode characters. All search state clears on hidden tab, scope/view/session/membership changes, denial and at most60seconds from query start. Unsent drafts also expire; page/source requests cannot extend the original result deadline. Abort/generation guards reject late responses. No polling, auto-pagination, model calls, mutations, downloads or actions are introduced.

The view reuses existing HTTPS/Host/Origin/session/CSRF and task/document owner/grant enforcement and commit-before-release audit. The strict client adds owner/edit attribution, selected filters, freshness/cursor and current-source binding checks. For spec067 itself, backend/schema/grants/dependencies/fixtures/harnesses remained unchanged; existing PostgreSQL/recovery evidence is not relabelled as a new run.

[Spec067](../specs/067-scoped-record-search/spec.md) was merged in [PR #22](https://github.com/LYF-FC/local-assistant-core/pull/22). The [dashboard](FEATURE_DASHBOARD.html) records it as the 15th merged public engineering batch without changing status counts (19/99 named and 40/155 total partial; no full retained feature accepted). Whole-MVP approvals, broader search, live adapters/model quality, monitoring/outage and independent host/key/archive recovery gates remain open; real activation/private adoption need separate authorization. All 155 requirements, the original 99 cohort/milestones and deferred order are preserved.
