# Plan

## Design

1. `restore_sessions.py` and `restore_execution.py`: `_plan` and `reconcile` get one optional argument `check=None`. With `None` the code is exactly the old code (`validate_target(settings.env)`). With a function, `validate_target` is not called and `check(db, name, oid)` runs right after the existing name check and before any lock (R1, R5). The `main()` functions are untouched.
2. New `backend/app/restore_isolated.py`:
   - `Identity` (strict pydantic contract): environment in the three production classes, `butler_restore_*` name, OID range, live name different (R2, R3).
   - `check_configuration`: configured environment and database equal the named ones, before connecting (R4).
   - `target_check(identity)`: name and OID, no other user database, no other client (R5).
   - `main`: sub-commands `sessions` and `execution`, same options as the old commands plus the identity options. Builds the old `Request` objects, so every existing validation and the preview/apply split apply (R7). Exit 2 with a fixed message for a refused target; exit 1 with the old generic message for everything else.
3. Tests:
   - Unit (`backend/tests/test_restore_isolated.py`, runs in `make check`): identity and configuration rejections, database proof with a scripted fake connection, no connection on bad input, old entry points still reject production, preview and apply both pass the proof.
   - Container (`scripts/test-isolated-recovery.sh` with `scripts/isolated-recovery-fixtures.py`, switched on in `scripts/test-containers.sh`): its own Compose project, server and volume, database `butler_restore_drill`, `BUTLER_ENV=production`, synthetic rows. Refusals (wrong environment, wrong OID, live name equal, configured live database, second database, connected client) leave state unchanged; preview changes nothing; apply once; replay refused; execution likewise.
4. Documentation: one operator page, `docs/ISOLATED_RECOVERY_QUARANTINE.md`, marked as awaiting the owner. Existing pages are not edited (O6).

## Review fixes (independent review of `5b68dad`)

- F1 (R5.2): `target_check` first asks whether a database with the live name exists, with no exception list.
- F2 (R7a): `check` returns `{environment, cluster_id}`; `_plan` adds what it returns to the hashed body. Without `check` the body is the old one. Receipts are not changed.
- F3: the drill takes a random Compose project name per run, refuses if anything already carries it, and only then registers cleanup. Cleanup names that project and also removes the images built for it.
- F4 (R11, R12): the operator page follows the spec 142 sequence and names the real receipt flags.
- Tests: unit tests for the live-name refusal, portability between clusters and environments, unchanged legacy plan, and the drill's project handling against a fake `docker`. The drill gains: live name `postgres` and a template, and a second disposable server with a logical copy of the same database under the same name and OID, where the first server's review is refused.

## Why the smallest path

The hook adds a few lines to the old modules and no copy of their SQL. The new module stays small. No schema, grant, role, compose or workflow change. The only change to a shared file is one line in `scripts/test-containers.sh`.

## Risks

- The `pg_stat_activity` and `pg_database` queries and the whole container drill could not be run here (no Docker, no PostgreSQL). The unit tests use a scripted connection.
- The connected-client check can be satisfied by a consumer that connects later (see spec, Clarifications).
- The container drill adds one more throwaway server to the hosted containers job.
