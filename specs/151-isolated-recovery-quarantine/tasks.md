# Tasks

- [x] T1 Optional `check` hook in `restore_sessions` and `restore_execution`; old behaviour unchanged (R1).
- [x] T2 `app/restore_isolated.py`: identity, configuration check, database proof, CLI (R2 to R8).
- [x] T3 Unit tests for rejection, no-connection, old entry points, preview/apply (`tests/test_restore_isolated.py`).
- [x] T4 Container drill and synthetic fixtures; switched on in `scripts/test-containers.sh` (R5, R7, R8).
- [x] T5 Operator page `docs/ISOLATED_RECOVERY_QUARANTINE.md`.
- [ ] T6 Run the changed container drill on a machine with Docker (A5). The drill as of `5b68dad` is recorded as passed in the A4 review; the changed one has not run.
- [ ] T7 Independent review of the fixes (A4) and the owner's decision on the open questions.
- [ ] T8 Status records and generated views: updated in the A6 step.

- [x] T9 F1: refuse an existing live database before the maintenance exceptions (R5.2).
- [x] T10 F2: bind review hashes of the new entry point to cluster and environment (R7a).
- [x] T11 F3: per-run drill project name, collision refusal, owned cleanup only.
- [x] T12 F4: operator page and spec follow the spec 142 sequence; real receipt flags (R11, R12).
- [x] T13 Negative tests for F1 to F3: unit tests run; drill cases written, not run (T6).

## Cross-check (spec, plan, tasks)

R1 to T1, R2 to R8 to T2 and T3, R5 and R7 and R8 to T4, R7a to T10 and T13, R12 to T12. R9 to R11 hold by reuse and are visible in T4 (receipt fields `api_activated` or `dispatch_activated`, and `recovery_complete`). Every open question in the spec appears nowhere as a decision in the plan or the code.
