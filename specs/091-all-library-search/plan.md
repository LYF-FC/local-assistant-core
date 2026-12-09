# Plan

1. Memory: `memory.search` reuses `memory.visible` and the default listing's active/unexpired filter.
2. Work: `work_interface.Search` reuses the note catalogue read path (restricted role, retention
   deadlines, commit-before-release audit) with a literal `strpos` filter on the note text.
3. Frontend: extend `record-search.ts` and `RecordSearchPanel.tsx` only.
4. Tests: `test_library_search.py` and `library-search.test.ts` in the default lanes; Work matching needs
   disposable PostgreSQL (`test_work_interface_postgres.py`).

The Work predicate is folded into the shared `_page()` SQL of the note catalogue, so the restricted role, retention deadlines and commit-before-release audit are unchanged. Evidence: a disposable PostgreSQL 17 under the restricted role.

No migration. No browser test is added.
