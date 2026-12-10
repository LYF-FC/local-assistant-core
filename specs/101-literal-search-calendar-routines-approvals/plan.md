# Plan

1. Backend contracts: `search` on `calendar_contracts.Query`, `routine_contracts.Query` and a new
   `approval_routes.SearchRequest` (a subclass, so `ExportRequest` does not inherit the field).
2. Listings: one branch for a non-blank query inside `calendars.listing`, `routines.listing` and
   `approvals.listing`. Same visibility predicate, same share locks, same session recheck and audit.
3. Frontend: `record-search.ts` strict parsers and reread, `RecordSearchPanel.tsx` sections. The domain
   clients (`calendars-api.ts` in particular, changed by other slices in flight) are not edited.
4. Tests: new files `backend/tests/test_record_search.py` and `frontend/src/record-search-libraries.test.ts`
   (the brief named the spec 091 test files; separate files keep both readable), and the fetch counts in
   `record-search.test.ts` and `library-search.test.ts`.
5. Leakage suite: `routine-search`, `calendar-search` and `approval-search` adapters. The routes already have
   one inventory classification each, so the search variants are declared in a second table there.
6. Docs: `docs/SCOPED_RECORD_SEARCH.md`. Status records are updated in the A6 step.

No migration or grant. No browser test is added.
