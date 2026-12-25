# Tooling 006 — plan

One file, no product code: `scripts/test-db-restore.sh`.

1. Seed insert (about line 50): change the holiday date to `2020-01-01` and add a comment (R1).
2. Post-restore check (about line 316): expect `household_shared:2020-01-01` (R2).
3. Not done on purpose: changing the routine fixture, the holiday table or any other date (see spec.md review table).

Verification plan: `make check` where it can run here; the restore drill itself needs Docker and PostgreSQL and is left to
hosted CI. A repeat run on 25 Dec is not needed because the date no longer depends on the day.
