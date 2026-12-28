# Tooling 007 — plan

1. `.github/workflows/ci.yml`: containers 25 to 40, postgres 30 to 45 (R1).
2. `scripts/test_ci_scope.py`: the postgres pin 30 to 45 (R2).

Verification: the bridge runs the full validation after the commit; A3 did not run `make check` or `validate_head.sh`, on
instruction. Status records are updated in the A6 step.
