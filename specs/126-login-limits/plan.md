# Plan: spec 126

1. `identity.py`: `reserve_failure` (account) and `reserve_place` (address) share one upsert. It counts an attempt as failed in one conditional upsert before the password is checked;
   `forgive` undoes it on success. The row lock lasts until commit, which orders parallel attempts (R1, R2, R3, R7).
   For these rows the existing column `window_started_at` holds the time of the last failure; no schema change.
2. `auth_routes.py`: pass the approved browser's id and return the remaining wait (R3, R6).
3. `manage.py`: `unlock` (R8), on the same privileged connection as the other actions.
4. `api.ts`: show the wait (R3).

The keys `account:` and `source:` are kept, so counters left by the previous version expire normally.
Rollback: return to the previous application version; no data change is needed.
