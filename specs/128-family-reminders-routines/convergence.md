# Convergence: spec 128

| Requirement | Evidence |
|---|---|
| R1, R2, R4, R6 | `backend/tests/test_family_workers.py` |
| R1, R3 | Reminder and routine phases of `scripts/test-containers.sh` |
| R5 | Existing tests of specs 047 and 055, and `test_the_family_installation_generates_and_delivers_once` (PostgreSQL) |
| R7 | `docs/TASK_REMINDERS.md`, `docs/RECURRING_ROUTINES.md`, `docs/BACKUP_RESTORE.md` |

The author could run only lint, policy checks and the merged Compose configuration locally. All test evidence comes from hosted
CI on the pull request. Not proven: the real installation, a long-running loop on the Mac mini, a real restore.
