# Tooling 007 — convergence

## Implemented

- `ci.yml`: containers `timeout-minutes` 25 to 40; postgres 30 to 45. Nothing else changed.
- `scripts/test_ci_scope.py`: postgres pin expects 45.

## Tested, and at which level

- Nothing was run. `make check` and `validate_head.sh` were not run, as instructed; the bridge runs them. The effect on
  hosted runs is unobserved. No browser or PostgreSQL tests were added or run.

## Remains

- Whether 40 and 45 min suffice after PR #169 is unknown until hosted runs show it.
- Status records are updated in the A6 step.
