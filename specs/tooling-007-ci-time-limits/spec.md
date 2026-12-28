# Tooling 007 — Raise hosted time limits for containers and postgres

Tooling batch, not a product feature. Source: the slice brief (task t_c8cc350b), released under the owner's standing
delegation; this text does not treat that as owner acceptance. Synthetic data only.

## Observation (as relayed in the slice brief; not re-measured here)

On `main`, the containers job took 20 to 21 min and was cut off at its 25 min limit in run 52159517306 attempt 1. The
postgres job took 21 to 28 min against a 30 min limit. PR #169 adds 15 browser tests and more PostgreSQL tests.

## Clarifications

- Q: which limits change? A: only `timeout-minutes` of `containers` (25 to 40) and `postgres` (30 to 45) in
  `.github/workflows/ci.yml`. The backend job (25) and all other limits stay.
- Q: does a repository check pin them? A: yes, `scripts/test_ci_scope.py` asserted postgres == 30; it now expects 45.
  The containers value is not pinned.
- Open (owner has not answered): none. No migration or database grant is involved.

## Requirements

- R1. containers `timeout-minutes: 40`; postgres `timeout-minutes: 45`.
- R2. The pinned test expects 45 for postgres. No other step, trigger, permission or limit changes.
