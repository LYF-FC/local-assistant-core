# Quarantine on an isolated production-class restore (spec 151)

**Not yet approved by the owner; branch engineering only.** Until the owner decides, the family installation has no approved form of these steps (see [CHILDCARE_ERASE.md](CHILDCARE_ERASE.md#after-restoring-a-backup)).

It does the same reviewed work as [restored sessions](RESTORED_SESSION_QUARANTINE.md) and [unfinished actions](RESTORED_EXECUTION_QUARANTINE.md), for `family_alpha`, `staging` or `production`, only on a separate server that holds nothing but the restored database.

## Where it belongs in the recovery sequence

There is one sequence: [After restoring a backup](CHILDCARE_ERASE.md#after-restoring-a-backup) (spec 142). The API, workers, reminder and routine services and every other consumer stay stopped from before the restore until its last step.

1. Stop everything, then start only the database.
2. Restore the backup and apply the migrations.
3. Put the newest copy of the erasure record in its folder.
4. `erasure check`, and any `erasure reconcile`, until it says that no erased journal is in the database. After a reconcile, check again.
5. End every restored session: this command, `sessions`.
6. Unfinished actions (this command, `execution`), then reminders, routines and the rest of the recovery checks.
7. Only then start Butler deliberately, with the erasure guard file, and after it the reminder and routine services.

This command is for steps 5 and 6. It starts and stops nothing. The sequence in spec 142 restores into a separate database; this command additionally requires a separate server and refuses a server that also holds another database.

## Before you run it

1. The restored database is named `butler_restore_<name>` (lowercase letters, digits, `_`) and is the only user database on that server.
2. Every consumer is stopped, and nothing but this command is connected to the database.
3. The command's environment sets `BUTLER_ENV`, `BUTLER_POSTGRES_DB` and the database address and password to the restored target. Keep them in your shell or secret store, not in Git.
4. Read the database OID on that server: `SELECT oid FROM pg_database WHERE datname = current_database();`
5. `LIVE_NAME` is the name of the live installation's database. No database of that name may exist on this server.
6. The operator UUID is an active technical-admin user in the restored database.

## What the command cannot check

The database name, the list of databases and the list of connected clients only corroborate what you tell it. They cannot show where the restore came from or which server is live. **You** establish that this is a separate restore server, reached through its own address, and that the services are stopped.

The activity check looks at one moment, and the table locks last only as long as the transaction. Neither stops a process or keeps the server isolated afterwards.

## Run

```sh
python -m app.restore_isolated sessions --environment production \
  --restored-database butler_restore_NAME --database-oid OID --live-database LIVE_NAME --operator OPERATOR_UUID
```

This is a preview: it writes nothing. Review it as described for restored sessions, then apply with the exact `issued_at` and `reviewed_hash` it printed:

```sh
... sessions ... --issued-at ISSUED_AT --reviewed-hash HASH --decision revoke_restored_sessions
```

A review holds for five minutes, and only on the database cluster and environment it was made on: the plan shows both (`cluster_id`, `environment`). A physical copy of a server (a volume or disk clone) has the same cluster identifier, so keep only one such copy reachable.

Repeat with a fresh preview until `items` is empty. For unfinished actions use `execution --scope SCOPE --approval ID --job ID` and `--decision quarantine_restored_execution`.

## Refusals

Exit 2 with a fixed message: wrong configured environment or database, name or OID differs, the named live database exists, another database on the server, another client connected, the cluster query returns an empty identifier. A SQL error while reading the identifier exits with code 1 before any writes. Other causes of exit 1 include invalid input, stale or changed plan (also a review from another cluster or environment), a replayed apply. A refusal changes nothing. Fix the cause; never rename a database or edit a setting to pass.

## After success

Recovery is not complete. A session plan and receipt say `api_activated: false`; an execution plan and receipt say `dispatch_activated: false`; both say `recovery_complete: false`. Keep everything stopped and continue the sequence above.
