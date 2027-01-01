# Spec 151: restored-session and no-op execution quarantine on an isolated production-class restore

**Status:** branch engineering, synthetic evidence only. The number 151 is provisional; it replaces 144, which draft #205 had already claimed (it claims 144 to 150). Awaiting review and the owner's decision. Nothing was run on the family installation, with real data or against a real backup.
**Source:** the slice brief (task t_75c46565), released by standing delegation. It is not an owner approval of a design.
**Closes the gap named in:** [CHILDCARE_ERASE.md](../../docs/CHILDCARE_ERASE.md), "After restoring a backup", steps 5 and 6: for a production-class installation the two quarantine commands have no approved form.

## Goal

After a backup of a production-class installation is restored into a separate, stopped place, the operator can end every restored platform session and quarantine unfinished no-op approvals and jobs, with the same reviewed plan, hash, locks, receipt and audit as in spec 036/037. The operator never makes a live or unproven database accept the commands.

## Rules

- **R1 Old entry points stay as they are.** `python -m app.restore_sessions` and `python -m app.restore_execution` still accept `--environment development|test` only and still call `validate_target`. Their plan, apply, hash, lock, receipt and audit code is reused, not copied.
- **R2 One new entry point.** `python -m app.restore_isolated sessions|execution`. It accepts only `family_alpha`, `staging` and `production`. `development` and `test` are refused there: those stay on the old commands.
- **R3 The operator names the target, in full.** `--environment`, `--restored-database`, `--database-oid` and `--live-database` are all required, in preview and in apply.
  - The database must be called `butler_restore_` followed by 1 to 40 of `a-z 0-9 _`. The name is a guard against a typing error, not proof.
  - The OID is at least 16384 (an ordinary user database). The live database name must differ from the restored one and must not itself start with `butler_restore_`.
- **R4 Checked before any connection.** The process's configured environment and database must equal the named ones (`BUTLER_ENV`, `BUTLER_POSTGRES_DB`). A refusal leaves no connection behind.
- **R5 Checked in the database, inside the existing plan transaction,** after the existing owner, isolation and database-name checks and before any lock or read of the data:
  1. the actual database name and OID equal the named ones;
  2. no database with the named live name exists on the server, also when that name is `postgres` or a template. This is checked before the exceptions of the next point;
  3. the server holds no other database than the restored one, `postgres` and templates. This refuses a server that also holds another database, and any ambiguity about which database is meant;
  4. no other client is connected to the restored database. A connection whose type cannot be seen counts as a client. This is the check that API, workers and every other consumer are stopped.
  Any failure refuses everything with exit code 2 and a fixed message that holds no data.
- **R6 Nothing is relabelled or switched.** No database is renamed, copied, flagged or given a marker, and no setting is changed to make a target pass. The check reads; it writes nothing.
- **R7 Preview and apply stay two different commands.** `--decision preview` (default) writes nothing and cannot carry a hash. Apply needs the exact `--issued-at` and `--reviewed-hash` of a current preview of the same target. Their validation is the existing one.
- **R7a A review belongs to one cluster and one environment.** A plan of this entry point also carries `environment` and `cluster_id` (PostgreSQL's `system_identifier`, read from the connected server), and the reviewed hash covers both with the database name and OID. A plan previewed on one cluster or for one environment is refused on another as a changed plan. A cluster identifier that cannot be read refuses everything. The development/test commands keep their plan fields and hashes. Receipts get no new field (open question O3).
- **R8 Repeatability.** Replaying an apply is refused by the existing hash check (sessions: the batch changed; execution: no outstanding authority) and changes nothing, adds no second receipt and no second audit row.
- **R9 Scope is what 036 and 037 cover:** all unrevoked platform sessions in batches of at most 100, and selected no-op approvals and jobs (at most 25 IDs). It adds no new kind of record, table, grant, role or migration.
- **R10 Secrets and state stay outside Git.** The command takes the database address and password from the process environment as the old commands do. It prints plans and receipts that hold no token, hash, password or label (as before). Nothing is written to disk.
- **R11 API and consumers stay stopped** from before the restore until every recovery check has finished (see the docs sequence). The command cannot start anything. The session plan and receipt say `api_activated: false`; the execution plan and receipt say `dispatch_activated: false`. Both say `recovery_complete: false`; a clean session set at commit is not permission to start.
- **R12 One sequence.** The stopped sequence is the one in [CHILDCARE_ERASE.md](../../docs/CHILDCARE_ERASE.md), "After restoring a backup" (spec 142): stop everything, start only the database, restore and migrate, newest erasure record, erase check and any reconcile, then session quarantine, then unfinished actions and the other recovery checks, and only then a deliberate start with the erasure guard.

## Clarifications

- **Q: Why not allow `production` in `validate_target`?** That would let the old commands touch a live database. The new entry point instead requires the operator to name one target and checks it (R3 to R5).
- **Q: Do these checks prove that the target is a restore?** No. Database topology and current clients only corroborate. That the server is a separate restore endpoint and that its services are stopped is the operator's own evidence.
- **Q: Why must the server hold only the restored database?** The existing docs say "separate database"; on a server that also holds the live database nothing prevents a typing error from reaching it. A single-database server is also what a restored host looks like. A same-server restore is therefore refused. See open question O1.
- **Q: Does the connected-client check prove the live API is down?** It proves nobody else is connected to this database at this moment. A consumer started a second later is stopped from running by the operator's procedure and by the existing exclusive table locks (`NOWAIT`) held during the plan and apply. Neither the activity query nor the table locks stop a process, and nothing here guarantees that the server stays isolated.
- **Q: How does the operator learn the OID?** `SELECT oid FROM pg_database WHERE datname = current_database()` on the isolated server, then it is typed into the command. A mismatch refuses. The OID is already in every plan and receipt.
- **Q: Which database role runs it?** The one the old commands need: the clean owner of the session, user, approval, job and audit tables. No new role.

## Not in scope

The Synology preflight and spec 143. Restoring anything. Reminders and routines recovery (spec 128). Credentials, Work, keys and the full-host gate. Any migration, grant or role change. Starting the API after recovery. Real data.

## Awaiting owner approval

- A new operator command that can write to a production-class restored database (a new entry point of a recovery procedure).
- No migration and no grant is proposed. If the owner wants the proof to be stored (for example a marker row naming the restore), that is a schema change and needs a separate design handoff. It is not done here.

## Open questions (the owner has not answered any)

- **O1** Is a restore into a separate database on the same server acceptable if the live database is stopped? This slice says no (R5.2). Allowing it needs a different proof of what is live.
- **O2** Should the live database name be taken from a recorded setting instead of being typed? None exists; typing it is only a guard against a slip.
- **O3** Should the audit receipt record that the target was an isolated production-class restore (a new field in metadata)? Not added: it would change what the old receipt contains.
- **O4** Spec number: 151 is provisional (renumbered from 144 to avoid draft #205).
- **O5** Reminder and routine services and other consumers have their own recovery steps; this slice does not cover them.
- **O6** CHILDCARE_ERASE.md step 5 still says no approved command exists. It is not changed here; it changes only after the owner decides.
- **O7** Is a separate server, verified by the operator, the accepted boundary? The command cannot verify it.
- **O8** A physical copy of a server (volume or disk clone, base backup) keeps the same cluster identifier, so R7a does not tell such a copy from its source. It tells apart independently initialised servers, as after a logical restore. Is more needed?
