# Tooling 006 — convergence

Base `main` 6b6aca5, branch `work/tests/a3-restore-holiday-date`. Spec, plan and tasks were written before the final
cross-check: R1 → T2; R2 → T3; R3 is "no other change".

## Implemented

- `scripts/test-db-restore.sh`: the seeded `routine_holidays` row uses `2020-01-01` (was `2026-12-25`), with a comment; the
  post-restore check expects `household_shared:2020-01-01`. Scope, creator and id are unchanged.
- Other fixed dates in the restore script and `*-restore-fixtures.py` were reviewed by reading and listed in spec.md; none is a
  real collision with the current day, so none was changed.
- App code, migrations, grants, CI: unchanged.

## Tested, and at which level

| Check | Level | Result |
| --- | --- | --- |
| `make check` | macOS | **failed, not caused by this change**: 51 failed, 652 errors, 3698 passed, 1478 deselected (the recovery-staging macOS cases; the same counts as recorded in tooling-005). Frontend and policy steps did not run because the backend step stopped the target. |
| Constraint review (migration 0046) | reading only | no date-range constraint on `holiday_date`; not executed |
| `bash -n` syntax check of the script | not run | the command was refused by the sandbox here; the change is two literal edits and one SQL comment line |

## Not run

- The restore drill (`scripts/test-db-restore.sh`) and all PostgreSQL tests: no Docker or PostgreSQL on this host. Hosted CI
  must run it. The original failure was not reproduced here; it rests on the A1Claude receipt as relayed in the brief.
- Browser tests: none added, none run.
- Frontend and policy steps of `make check`.

## Remains / open risks

- If `2020-01-01` were ever refused by a future constraint, the seed would fail loudly, not silently.
- The routine fixture's own window logic is untouched; a future fixture that seeds a date near "today" would need the same care.
- Status records are updated in the A6 step.
