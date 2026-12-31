# Tasks

- [x] T1 Optional `check` hook in `restore_sessions` and `restore_execution`; old behaviour unchanged (R1).
- [x] T2 `app/restore_isolated.py`: identity, configuration check, database proof, CLI (R2 to R8).
- [x] T3 Unit tests for rejection, no-connection, old entry points, preview/apply (`tests/test_restore_isolated.py`).
- [x] T4 Container drill and synthetic fixtures; switched on in `scripts/test-containers.sh` (R5, R7, R8).
- [x] T5 Operator page `docs/ISOLATED_RECOVERY_QUARANTINE.md`.
- [ ] T6 Run the container drill on a machine with Docker (A5): first run stopped at the connected-client assertion (letter case, fixed); rerun pending.
- [ ] T7 Independent review (A4) and the owner's decision on the open questions.
- [ ] T8 Status records and generated views: updated in the A6 step.

## Cross-check (spec, plan, tasks)

R1 to T1, R2 to R8 to T2 and T3, R5 and R7 and R8 to T4. R9 to R11 hold by reuse and are visible in T4 (receipt fields `api_activated`, `recovery_complete`). Every open question in the spec appears nowhere as a decision in the plan or the code.
