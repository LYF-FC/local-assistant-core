# Tooling 006 — Restore check must not depend on the day of the run

Tooling batch, not a product feature. Source: the slice brief (task t_fedc2f9c), released under the owner's standing
delegation; this text does not treat that as owner acceptance. Based on `main` at `6b6aca5`. Synthetic data only.

## Observation (as relayed in the slice brief; this worker did not rerun it)

`scripts/test-db-restore.sh` seeded a `routine_holidays` row for `household_shared` on `2026-12-25`.
`scripts/routine-restore-fixtures.py` seeds routines that start two days before the run and end four days after it, then
expects a routine due "today" to create a task. On the holiday itself the occurrence is recorded as `holiday`, not
`created`, so the hosted PostgreSQL job would fail on every branch from 25 Dec 09:00 UTC to 26 Dec 09:00 UTC. The proof is
the A1Claude receipt `tooling-holiday-restore-a1claude/result.txt`; A3 read it as relayed in the brief and did not rerun it.

## Clarifications

- Q: which date is safe? A: any date earlier than "run day minus two", for every run. `2020-01-01` is always past, so the
  fixture's window can never contain it. `holiday_date` is a plain `date` with only a unique `(scope_key, holiday_date)`
  and a scope check (migration 0046); there is no constraint on how old a date may be. Read from the migration, not run.
- Q: is the Spec 097 claim kept? A: yes. The row is still seeded for `household_shared` by the same creator, and the
  post-restore check still reads `scope_key:holiday_date` for the same id.
- Q: other fixed dates that could collide with the current day? A: listed below; none is a real collision.
- Open (owner has not answered): none for this slice.

## Other fixed dates reviewed (not changed)

| Place | Date | Verdict |
| --- | --- | --- |
| `test-db-restore.sh` heartbeat, capacity, certificate, model, asset rows | `2026-01-02T03:04:05Z`, expiry `2027-01-02` | Inserted and read back by literal; no code compares them with the current day. Not a collision. |
| `calendar-restore-fixtures.py` | `2026-10-25` window and event | Stored as snapshot data and compared by literal after restore; not related to "today". Not a collision. |
| `finance-restore-fixtures.py` | `as_of 2026-11-10` | Stored in a payload and read back; no time rule. Not a collision. |
| `discovery-restore-fixtures.py` | `observed_at 2026-01-01` | Stored evidence field; not a collision. |

Reviewed by reading only; none of the restore drill was executed here.

## Requirements

- R1. The seeded holiday uses `2020-01-01` (fixed, past), with a comment saying why.
- R2. The post-restore literal check expects `household_shared:2020-01-01`.
- R3. No other file changes; no app code, migration or grant. No migration or database grant is made or proposed, so
  nothing awaits owner approval.
