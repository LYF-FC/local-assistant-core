# Convergence 099

Branch engineering on `codex/muse-spec099-durable`, built on `910fb5b`; `main` was merged in afterwards, so the merge base is now `4d60ba0`. The results below were recorded before that merge; this head adds only the documentation reconciliation and the merge of the 098, Node 26 and merge-record changes (code unchanged). Not merged, not accepted. Synthetic data only.

## Implemented

Everything in `spec.md`: migration `0047_needs_candidate_states` with its runtime grant, the `task_overdue` and `approval_pending` rules, confirm/dismiss/snooze routes with audit, state applied before the caps, parser and controls in both briefing views.

## Cross-check of spec, plan and tasks

The plan's seven steps all have code. `needs_routes.py` follows `task_routes.execute`, which does the same session, CSRF and origin handling as the approvals route pattern the scope named. Spec 098's files are untouched.

## Tested, on macOS (2026-12-10)

| Level | Result |
|---|---|
| Backend ruff check and format | pass |
| Backend `pytest -m 'not integration'` (SQLite, in process) | 2781 passed, 51 failed, 652 errors |
| Frontend `npm test` | 43 files, 1160 tests passed |
| Frontend `npm run build` | pass |
| `make policy` | pass |

The backend failures and errors are in `test_recovery_set_*`, `test_recovery_staging.py` and one test in `test_calendar_fetch.py`. Causes seen: the recovery-set code opens files with `os.O_PATH`, which macOS does not have, and the fetch child receives macOS's `__CF_USER_TEXT_ENCODING`. This slice changes none of those files. The same suite was **not** run on the base commit to compare, and no coverage figure was checked. So `make check` as a whole is **not green here**; it needs a Linux run.

## Not run

- The disposable PostgreSQL suite, including `test_needs_candidate_states_postgres.py`, the 0047 downgrade/upgrade step in `test_migrations.py` (with its `alembic check` of model against migration) and the recovery staging head.
- `scripts/test-db-restore.sh` (edited, not run or syntax-checked).
- Browser tests, including the new case and the changed assertion in `e2e/calendars.spec.ts`. The file was not type-checked or listed by Playwright either. The mobile no-sideways-scroll check in that file now covers the new controls and has not run.
- Component-level tests of the buttons: the project has none; only the browser case covers them.

## Remaining

- Owner review: migration 0047, the runtime grant, the three audit event names, and clarifications 2 to 5 in `spec.md`.
- A Linux `make check` and the unrun suites listed above, on the tree that includes the later `main` merge.
- No screen to restore a dismissed candidate; no export of choices.
- Slice 2: calendar-derived needs and suggested next actions.
