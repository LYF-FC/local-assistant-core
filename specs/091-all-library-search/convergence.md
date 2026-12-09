# Spec 091 convergence

Branch engineering on `work/spec091/muse-publish-draft`. Not merged, not verified on a host, not accepted by the owner. Synthetic data only.

## Scope agreed

Literal search over the Memory library and the Work notes of one chosen synthetic workspace, in the existing Search records view. No schema, grant or dependency change.

## Implemented

`backend/app/memory.py`, `memory_routes.py` (`POST /api/v1/memory/query`); `backend/app/work_interface.py`, `work_routes.py` (`POST /api/v1/work/workspaces/{workspace_id}/notes/query`); `frontend/src/record-search.ts` and `RecordSearchPanel.tsx`; `docs/SCOPED_RECORD_SEARCH.md`; the leakage suite registration of Memory search.

## Tested, as separate facts

- Default lane: `backend/tests/test_library_search.py`, leakage inventory and control tests.
- Disposable PostgreSQL 17, restricted role: `integration/test_work_interface_postgres.py` and `integration/test_mvp_leakage_postgres.py` (Memory search is swept as its own surface; the Work query is covered by the Work interface tests, not the sweep).
- Frontend: `frontend/src/library-search.test.ts` (strict parsing of both libraries, 404 handling, paging, withdrawal).
- Hosted CI: recorded in the pull request metadata for the final head, not here.
- Sensitivity: removing the Memory visibility, state, expiry, scope-grant, matching or CSRF guards, and the Work text filter, case folding and audit event, each fails a test. The Work retention and state predicates in the shared page query are defence in depth: another guard in the catalogue read already hides expired and forgotten notes, so removing either alone is not detectable.
- Not run: browser tests of the new sections and the workspace picker; the Work query in the Gate 1 sweep.

## Differences from the plan

- The Work predicate is folded into the shared `_page()` SQL.
- Memory hits carry the title and Work hits the note text, so they are not strictly metadata only; the Work text can be 246 characters.
- A 404 from the Work query no longer withdraws the whole search (review decision; the owner may prefer the earlier behaviour).

## Open owner questions

Whether this search satisfies the Gate 2 "authorized search" criterion; semantic search (Gate 3) and approvals search; whether to cap the unbounded Memory scan; the commit author address on the two original commits.

State: branch engineering, synthetic only, not merged, not verified, not accepted.
