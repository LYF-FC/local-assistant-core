# Spec 095 — plan, checklist and tasks

## Plan

One new table and module, one observer in `operations.py`, one beat call in each resident loop, one UI section. Follows the spec 084 shape. No new dependency.

## Checklist

- [x] Synthetic data only; no connector, outbound call or credential.
- [x] Bounded storage and response; closed worker catalogue in code and database.
- [x] Same authority path and commit-before-release audit as the other operations views.
- [x] Negative paths listed: denial, strict request, audit failure, write failure, skew, least privilege.
- [x] Migration numbering: `0044_worker_heartbeats` chained on `0043_routine_delegation` (0042 and 0043 belong to specs 093 and 094, merged first); spec 094 also edits `routine_worker.py`, which merges without conflict.

## Tasks

- [x] T1 Migration, model, runtime-role grant, audit classification.
- [x] T2 `app/worker_heartbeats.py` and the beat in the five `--loop` workers.
- [x] T3 Observer and route; drop `worker_heartbeat` from the recovery list.
- [x] T4 Client parser, `WorkerStatusSection`, overview copy.
- [x] T5 SQLite, PostgreSQL, migration, restore, leakage, frontend and browser tests.
- [x] T6 `docs/OPERATIONS_OVERVIEW.md`, spec 084 note, convergence.
- [x] T7 `PROJECT_MASTER.md` Gate 10 branch-engineering line, register OPS-09 sentence, regenerated views.

## Analysis

The scope allows two emitters at minimum; all five resident loops are taken because the change per worker is one call and a partial set would show running workers as missing. `PROJECT_MASTER.md` and the register carry one branch-engineering line each, as `AGENTS.md` requires for a delivered behaviour change; they change no status. The plan is folded into this file.
