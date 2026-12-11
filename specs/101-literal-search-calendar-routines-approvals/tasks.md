# Tasks

- [x] Routine, calendar and approval search in the existing listings
- [x] Backend tests: matching, case, blank, bounds, paging, isolation, 403, payload and audit (`backend/tests/test_record_search.py`)
- [x] Search view sections, strict parsing and reread, client tests (`frontend/src/record-search-libraries.test.ts`)
- [x] Leakage-suite search surfaces and completeness counts (SQLite run; the PostgreSQL mirror is not run)
- [x] Contract documentation (`docs/SCOPED_RECORD_SEARCH.md`)
- [ ] `make check` clean in one run on this machine (see convergence)
- [x] PostgreSQL integration suite in a disposable container: passed at `70e58c9` (see convergence)
- [x] Review fix: provider-calendar hits show sync state, with regression cases
- [ ] Browser tests: none written for the new sections, none run
- [x] Gate entry and register rows (A6 step)
- [ ] Owner acceptance
