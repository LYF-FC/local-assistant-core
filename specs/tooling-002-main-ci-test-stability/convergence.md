# Tooling 002 — convergence

Base `main` c3313e1, branch `codex/main-ci-49182435081`. Spec, plan and tasks were written before the code and cross-checked:
R1–R2 → T3 (backend), R4–R5 → T4 (browser), R3 and R6 are "no change".

## Implemented

- `backend/tests/mvp_leakage_fixtures.py`: `due_time()` now `now + 5 s` (was 1 s).
- `backend/tests/mvp_leakage_support.py`: the schedule assertion still requires 200 and now prints the status code.
- `frontend/e2e/calendars.spec.ts`: the hidden-tab report case drains in-flight route handlers (`unrouteAll({behavior:'wait'})`,
  errors of a late fulfil on the aborted request ignored) before its unchanged discard checks.
- Access rules, routes, migrations, grants, retries, skips, timeouts and recordings: unchanged.

## Tested, and at which level

| Check | Level | Result |
| --- | --- | --- |
| `test_page_boundaries[notifications]` unmodified | local SQLite, Mac, Python 3.14 | passed |
| Same test with a scratch 1.2 s stall before the request, before the fix | local SQLite, scratch runner outside the worktree | failed with the CI message `{"detail":"Access denied"}` at the CI assertion |
| Same stall, after the fix | local SQLite | passed (97 s, because each of about 30 rows stalls) |
| 5.5 s stall, after the fix (beyond the margin) | local SQLite | failed with `(422, '{"detail":"Access denied"}')`: confirms the 422 `invalid_time` branch and that the status now shows |
| `tests/test_mvp_leakage.py` whole file | local SQLite | passed (with `test_calendar_fetch.py`: 67 passed, 1 failed, see below) |
| `ruff check`, `ruff format --check` | backend | passed |
| `make check` | backend step | **failed, not caused by this change**: 51 failed, 652 errors, 3032 passed in `test_recovery_set_*`, `test_recovery_staging` and `test_calendar_fetch` (macOS: `__CF_USER_TEXT_ENCODING` in the child environment, SIGKILL and durability-state assertions in the filesystem tests). None of these files or their fixtures were touched. They were not re-run on a clean `main` here, so "pre-existing on this Mac" is an inference. The frontend steps of `make check` did not run because the backend step stopped the target. |

## Not run

- Browser lane (54-case invocation, `scripts/test-containers.sh`): not run; no `node_modules`, no container stack here. The case is
  already in that script. The browser change is **unverified**; its cause is a static reading supported by the failing line and column
  and the 0.47 s timing, not a reproduction.
- PostgreSQL leakage lane: not run.
- Frontend lint/typecheck/unit steps of `make check`: not run (see above).

## Remains / open risks

- The hosted status code of the backend failure is unknown; 422 is shown only to be sufficient, not to be the hosted branch.
- If `unrouteAll` does not drain the audit/capacity handlers in the hosted lane, the "Test ended" error would remain.
- The 5 s margin lengthens cleanup by at most that much per scenario tail; a different value is a reviewer choice.
- Hosted CI on the pushed branch is the evidence still needed for both cases (A4/A5, A1). Records are updated in the A6 step.
