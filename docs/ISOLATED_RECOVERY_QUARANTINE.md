# Quarantine on an isolated production-class restore (spec 144)

**Not yet approved by the owner; branch engineering only.** Until the owner decides, the family installation has no approved form of these steps (see [CHILDCARE_ERASE.md](CHILDCARE_ERASE.md#after-restoring-a-backup)).

Use this only on a separate, stopped server that holds nothing but the restored database, after the restore and the migrations, and before any other recovery check or start. It does the same reviewed work as [restored sessions](RESTORED_SESSION_QUARANTINE.md) and [unfinished actions](RESTORED_EXECUTION_QUARANTINE.md), for `family_alpha`, `staging` or `production`.

## Before you run it

1. The restored database is named `butler_restore_<name>` (lowercase letters, digits, `_`) and is the only user database on that server.
2. API, workers, reminder and routine services and every other consumer are stopped. Nothing but this command is connected to the database.
3. The command's environment sets `BUTLER_ENV`, `BUTLER_POSTGRES_DB` and the database address and password to the restored target. Keep them in your shell or secret store, not in Git.
4. Read the database OID on that server: `SELECT oid FROM pg_database WHERE datname = current_database();`
5. The operator UUID is an active technical-admin user in the restored database.

## Run

```sh
python -m app.restore_isolated sessions --environment production \
  --restored-database butler_restore_NAME --database-oid OID --live-database LIVE_NAME --operator OPERATOR_UUID
```

This is a preview: it writes nothing. Review it as described for restored sessions, then apply with the exact `issued_at` and `reviewed_hash` it printed:

```sh
... sessions ... --issued-at ISSUED_AT --reviewed-hash HASH --decision revoke_restored_sessions
```

Repeat with a fresh preview until `items` is empty. For unfinished actions use `execution --scope SCOPE --approval ID --job ID` and `--decision quarantine_restored_execution`.

## Refusals

Exit 2 with a fixed message: wrong configured environment or database, name or OID differs, another database on the server, another client connected. Exit 1: invalid input, stale or changed plan, a replayed apply. A refusal changes nothing. Fix the cause; never rename a database or edit a setting to pass.

Success does not mean recovery is complete: the output says `api_activated: false` and `recovery_complete: false`. Keep everything stopped until the rest of the sequence is done.
