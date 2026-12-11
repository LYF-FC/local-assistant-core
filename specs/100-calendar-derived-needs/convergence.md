# Convergence 100

Branch engineering only, synthetic data. Not merged, not accepted. Base: `main` at `08aded0`.

## Implemented

Everything in `spec.md`: the `calendar_overload_day` rule with `freshness`, `next_actions` and its audit key, confirm and time-limited snooze (at most 90 days) for the new rule, with permanent dismiss withheld, migration `0048_needs_calendar_rule` (approved by the owner for this scope on 11 December 2026, see `DECISIONS.md`), parser, wording and the read-only list in both briefing views, and `docs/CALENDARS.md`.

## Tested here

- SQLite API tests (`backend/tests/test_calendar_derived_needs.py`, 18 test cases; the recorded count of 17 passing predates the added `truncated` test): the bound at 6 and 7 events, per-day and per-source counting, all six source states (by substituting the manual state function) and one real stale snapshot, choices per viewer, private-calendar isolation, next-action content, audit, visibility and caps. The calendar cap test lowers `NEEDS_PER_RULE` to 2, because one owner may hold only 10 sources.
- Frontend unit tests and production build: `make frontend` passed (1194 tests), on Node 22 although `package.json` asks for Node 26.
- `make policy` passed. Ruff check and format check passed.
- `make check` as one command did **not** pass. Its backend test stage fails here in `test_recovery_set_*`, `test_recovery_staging.py` and `test_calendar_fetch.py` (one test, an extra macOS environment variable). Those files do not directly import the modules this slice changes. They were not run against the base commit, so that they fail there too is not verified.

## Evidence on the head after the merge of main (A5 and A4)

- The full validation (`validate_slice.sh`, mode full) passed at `fa83166` with 0 failures, including the disposable PostgreSQL 17 integration suite (the constraint and runtime-role case, the `0048` round trip and the head pins) and the restore step it contains; log `receipts/spec100/a5exec/validate.log` in the durable folder.
- The backend unit stage there still accepts 51 failures and 652 errors as the known Mac baseline; that was not compared against the base commit, so hosted CI must cover it.
- An independent reviewer (A4, report `receipts/spec100/a4/report.md`) found no logic defect and asked for the changes in the next commit: a test for the `truncated` condition, a downgrade-with-data check in the migration test, this section, and the disclosure that no screen restores a dismissed busy-calendar candidate (the rule still offered dismiss at that head; see the correction below). A reviewer report is not a gate.

## Not run

- Browser tests, including the new case in `frontend/e2e/calendars.spec.ts`; hosted CI covers them once the pull request is open.
- The backend unit failures listed above against the base commit.

## Correction of 11 December 2026 (dismiss withheld)

Implemented after the evidence above, which therefore does not cover it: the server refusal, stored calendar-rule dismissals hiding nothing, no Dismiss button, new wording, and the owner decision in `DECISIONS.md`. New SQLite cases and changes to one unit test and one browser case are written. **None of them, and no lint or build, was run:** the session's permission mode refused `uv` and `make`. `scripts/check_repository.py` stopped at once under the system Python (`yaml` is not installed), so the repository policy check did not run either. `python3 scripts/build_feature_overview.py` did run and verified the regenerated views, after the register fingerprint in `docs/FEATURE_PROGRESS.json` was updated. A4 and A5 post-fix checks are pending.

## Remaining

- Run `make check`, the disposable PostgreSQL suite and the browser case on the new head.
- A4 and A5 post-fix checks.
- Hosted CI on the exact final head.
- Owner: the `next_actions` audit key and question 5 in `spec.md` are not answered.
