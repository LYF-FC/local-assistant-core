# Plan: spec 128

1. `family_profile.require_local_worker` replaces the two separate checks in `reminder_worker.py` and `routine_worker.py`.
2. No Compose change: the services, their profiles and `BUTLER_ENV` pass-through already exist.
3. Container phases: the first pass of each worker runs with `BUTLER_ENV=family_alpha`, the second finds nothing left.
4. Guides, status record and the comments that said these workers were closed.

Rollback: remove the `.env` line, or return to the previous version. Stored reminders and routines are kept.
