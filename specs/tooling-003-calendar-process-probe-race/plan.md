# Tooling 003 — plan

One code file: `backend/tests/test_calendar_fetch.py`.

1. Extract `read_stat(pid)`; `gone(pid, attempts=100)` uses it and catches `(FileNotFoundError, ProcessLookupError)` (R1, R3).
2. Add two tests: an injected ESRCH/ENOENT after a successful signal 0 gives gone (R1); an injected live state `S` stays
   not gone and `Z` is gone (R2).
3. Confirm the first new test fails with the old handler (temporarily reverting the except clause), passes with the fix.

Verification plan: focused pytest, ruff, `make check`. Linux, PostgreSQL and browser lanes are not run here (macOS host).
