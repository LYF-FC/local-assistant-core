# Tooling 003 — Calendar subprocess test race on exact main (Foundation CI 50589290964)

Tooling batch, not a product feature. Source: the slice brief (task t_fde42f22), released under the owner's standing
delegation; this text does not treat that as owner acceptance. Based on `main` at `21563ab` (PR #159). Synthetic data only.
Not a review verdict or acceptance. Alert t_536b03dd was treated as advisory only.

## Observation (as relayed by A1; this worker did not fetch the log)

Backend job: one failure, `test_calendar_fetch.py::test_a_hung_child_that_ignores_sigterm_is_killed_with_everything_it_started`,
4090 passed. The helper `gone(pid)` in that file calls `os.kill(pid, 0)`, then opens `/proc/<pid>/stat`. The brief states the read
raised `ProcessLookupError`: the process was reaped between the two steps. The handler caught only `FileNotFoundError`.

## Clarifications

- Q: is the traceback verified here? A: no; the exception type is taken from the brief. The fix is consistent with it (reading a
  `/proc/<pid>` file of a task that just exited can fail with ESRCH on Linux) but was not reproduced on Linux here.
- Q: does this change product code? A: no. `calendar_sync`, kill and reap behaviour are untouched.
- Open (owner has not answered): whether the hosted job should be re-run before review. The brief says no retry until reviewed.

## Requirements

- R1. `gone()` treats `ProcessLookupError` from the `/proc/<pid>/stat` read as "gone", like `FileNotFoundError`.
- R2. A live, non-zombie process still makes `gone()` return False, so the assertion that a surviving descendant fails is intact.
- R3. Deterministic coverage of R1 and R2 without a real race: the stat read becomes a small function (`read_stat`) and the
  attempt count a parameter (default 100, unchanged), so tests inject the failure.
- R4. No change to the subprocess, signals, timeouts, CI, retries or skips. No migration or database grant.
