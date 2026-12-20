# Tooling 003 — convergence

Base `main` 21563ab, branch `codex/calendar-process-probe-ci`. Spec, plan and tasks were written before the final cross-check:
R1,R3 → T2; R1,R2 → T3; R4 is "no change".

## Implemented

- `backend/tests/test_calendar_fetch.py`: `read_stat(pid)` extracted; `gone(pid, attempts=100)` now also treats
  `ProcessLookupError` from the stat read as gone; two deterministic tests (race injected after a successful signal 0; live
  state `S` still not gone, `Z` gone).
- Subprocess, kill, reap, CI, retries, skips, migrations, grants: unchanged.

## Tested, and at which level

| Check | Level | Result |
| --- | --- | --- |
| New race test with the old `except FileNotFoundError` | macOS, Python 3.14, injected failure | failed with `ProcessLookupError` (fix reverted temporarily) |
| New tests with the fix | same | passed |
| `tests/test_calendar_fetch.py` whole file | macOS | 31 passed, 1 failed: `test_the_child_inherits_no_environment_secret...` (`__CF_USER_TEXT_ENCODING`, macOS-only; file untouched in that part) |
| `ruff check`, `ruff format` on the file | backend | passed |
| `make check` | macOS | **failed, not caused by this change**: 51 failed, 652 errors, 3391 passed (recovery-set, recovery-staging and the macOS env case above; same profile as recorded in tooling-002). Frontend steps did not run because the backend step stopped the target. |

## Not run

- The target test on Linux (it uses `/proc`, absent on macOS): not run; the real race was not reproduced, only injected.
- PostgreSQL and browser lanes: not run; no browser test added.
- Frontend and policy steps of `make check`.

## Remains / open risks

- The ESRCH cause comes from the brief, not from a log read here.
- Hosted CI on the pushed branch is the needed evidence (A4/A5). Status records are updated in the A6 step.
