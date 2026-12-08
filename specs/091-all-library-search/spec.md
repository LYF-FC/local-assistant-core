# Spec 091 — Literal search over the Memory and Work note libraries

Status: branch engineering. Not merged, not accepted. Synthetic data only.
Retained requirements: CORE-08, UI-01, Gate 2 "authorized search".

## Journey

In **Search records**, one submitted keyword query returns separate Task, Document, Memory and (when a
workspace is chosen) Work note pages. A hit rereads the current protected record.

## Requirements

- `POST /api/v1/memory/query` takes `{search, scope?, kind?, after?, limit?}`. Literal case-insensitive
  substring over title, content values (not object keys) and entry type. Visibility is that of the default
  memory listing: granted scope; private records only for their owner; expired and forgotten entries
  never. A requested scope without a grant is a 403, not an empty page.
- `POST /api/v1/work/workspaces/{workspace_id}/notes/query` takes `{search, after?, limit?}`. The
  searchable Work library is **notes only** (the note text, without its `synthetic:` prefix). Drafts of
  other kinds of request, captures, confirmations and reviews are not searched. Authority, CSRF, opt-in
  and retention rules are those of the note catalogue.
- Both: query only in the POST body, at most 160 characters, at most 25 results per page with a cursor,
  no total. Blank search returns the first page of the existing listing. Hits are metadata only. Audit
  records no query text.
- The view keeps spec 067 rules: independent pages, unavailable is never empty, any authority denial
  withdraws the whole search, state clears within 60 seconds. Work is "not searched" until a workspace
  is chosen; a shorter Work retention deadline shortens the whole search.

## Boundaries

Literal search only, not semantic or model search. Approvals (spec 088), finance, calendar and routines
are not in this view. No schema, grant or dependency change. Existing listings are unchanged.

## Known limits

- Memory and Work hits are read in the search view; they have no "Open full record" jump, because that
  needs changes to the Memory and Work views and the workspace navigation, which this slice excludes.
- Memory matching decodes stored JSON in the API process, scanning the actor's visible entries until a
  page is filled. It is suited to household volumes, not large collections.
- Leakage inventory (owner approved the fix on 8 December): Memory search is swept by the Gate 1 suite as
  its own `memory-search` surface. The Work note query falls under the suite's existing Work boundary (not
  swept; covered by `integration/test_work_interface_postgres.py`). Specs 087 and 089 change the same
  files, so merging them may conflict.
