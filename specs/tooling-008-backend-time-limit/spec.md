# Tooling 008: raise the hosted time limit of the backend job

Tooling only, no product change.

## Observation, 28 December 2026

| Pull request, commit | Backend job | Limit |
|---|---|---|
| #183 `d5111d2` | 16 min 33 s, passed | 25 min |
| #182 `8bf0784` | 23 min 43 s, passed | 25 min |
| #181 `752512c` | 25 min 16 s, cancelled | 25 min |

Three nearly identical suites ran for very different times on the hosted machines. The limit now stops good runs.

## Requirement

The backend job may run for 40 minutes, as the containers job may. The repository check pins the value. No step, trigger,
permission or other limit changes.

## Out of scope

Making the suite faster. More than 5,000 tests run one after another; that deserves its own work.
