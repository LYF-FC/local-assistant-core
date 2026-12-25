# Spec 125 (provisional number): nightly encrypted backup script with verification, manifest, retention, observation record and NAS folder

**The number 125 is provisional.** 123 and 124 are taken by PRs #170 and #171; 121 and 122 are used by branches not yet merged. Synthetic data only. No schedule is installed, no real key, no family stack, no launchd job, no NAS path is touched. This document claims no gate acceptance and no status change; the master, decision log, register and generated views are updated in the A6 step.

**State: written after the code drafts and their script-level tests, for WPC-1/WPC-2 and again for WPC-3 (see the order deviation in `convergence.md`); it describes the code as built. `convergence.md` says what was built and tested.**

**Folder choice for WPC-3.** The task asked for the next free `specs/<NNN>-nightly-backup/` folder. 125 is already this branch's folder for the same feature (WPC-1 and WPC-2 are committed here), so WPC-3 extends it instead of opening a second folder for one script. If the slice planner wants a separate folder, this is a file move and a renumbering, no code change.

## Source of this contract

- **The slice briefs** are kanban task `t_81510b50` (WPC-1 and WPC-2 of the A2 plan `wpc-a2-plan.md`, 24 December 2026) and `t_929aa9f4` (WPC-3: retention, observation record, NAS folder setting, Caddy CA file). They come from the slice planner and were released by standing delegation; they are not owner decisions. The A1 corrections in the task win over the plan: next free spec folder, running-container lookup instead of a worktree path, no migration, grant or database role (use the existing owner connection), no static allowlist of revisions.
- The plan describes an existing, uncommitted job (`backup.sh` in the family installation folder) that is failing because a deleted worktree path was hard-coded, and whose revision gate is a static list that would fail silently after migration `0056`. **I did not read, run or touch that job or anything in the family folder**; the script here is written from the plan's description only. Whether it matches the old job line for line is unknown.

## Problem

There is no backup job in the repository. The old job (outside it) depends on a path that no longer exists and on a revision list that must be edited by hand at every migration. It also checks the dump only with `test -s`, and its receipt lacks the application commit, sizes and hashes.

## Behaviour (WPC-1 and WPC-2)

`scripts/backup/nightly.sh` runs once and exits. It is configured only by environment variables (no secret in the file or in its arguments):

| Variable | Meaning |
|---|---|
| `BACKUP_OUTPUT_DIR` (required, absolute) | Folder that receives finished backups. Created with mode 0700. |
| `BACKUP_AGE_RECIPIENT_FILE` (required) | File of **public** age recipients. A file holding a private key is refused. The script never holds, opens or prints a private key. |
| `BACKUP_COMPOSE_PROJECT` (optional) | Compose project to back up. If unset, there must be exactly one running `postgres` container among all projects, otherwise the run fails and asks for it. |
| `BACKUP_FILE_PATHS` (optional) | Absolute paths, one per line, archived into the encrypted files archive (stored without the leading `/`). A missing path fails the run. The script chooses no path itself. |
| `BACKUP_APP_REPO` (optional) | Git folder of the deployed application, for the commit. Default: the repository the script lives in. |

Steps, in order; any failure stops the run with a distinct exit code (2 configuration or lookup, 3 revision, 4 verification, 5 another run active, 1 unexpected):

1. **Containers by label.** `docker ps` with the compose labels `com.docker.compose.service` (`postgres`, `api`) and `com.docker.compose.project`, status running. Exactly one of each or the run fails. No worktree or compose-file path is used. The database name and user are read from the postgres container's `POSTGRES_DB` and `POSTGRES_USER`; the password is never read.
2. **Revision gate, no allowlist.** The live revision is `select version_num from alembic_version` in the postgres container; the deployed application's head is `alembic heads` run **in the running api container** (its own migration scripts). One live row and one head are required, and they must be equal; otherwise exit 3, a message naming both values, and a failure record. Any head is accepted when the database is at it: there is no list of known revisions. The live revision is read again after the dump; if it moved, the run fails (migrated during backup).
3. **Dump.** `pg_dump -Fc` run inside the postgres container as the container's database user (the existing owner connection through the local socket; no new role, no password).
4. **Verify the dump before anything is encrypted.** The plaintext dump (in a private mode-0700 work folder inside the staging folder, removed before the rename) is piped to `pg_restore --list` in the postgres container. It must exit 0, list at least one entry and list `alembic_version`. A dump that fails this stops the run (exit 4).
5. **Files.** If `BACKUP_FILE_PATHS` is set, a tar archive of those paths; `tar -t` must read it back with at least one entry.
6. **Encrypt.** Dump and archive are encrypted to the recipients with `age`; each output must start with the age header. The plaintext work folder is deleted.
7. **Manifest.** `manifest.json` (UTC start and finish times, application commit and whether the working tree was dirty, api image id, compose project, database name, live revision, deployed head and whether they match, number of configured paths, and for each encrypted file its name, size in bytes, SHA-256 and what was checked before encryption) and `SHA256SUMS` (for `shasum -a 256 -c`). The manifest contains no host path, no key and no content.
8. **Rename last.** The staging folder is renamed to `BACKUP_OUTPUT_DIR/butler-backup-<UTC timestamp>/`.

### No partial output

All work happens in the hidden `BACKUP_OUTPUT_DIR/.state/staging/`. A folder named `butler-backup-*` in the output folder therefore exists only after steps 1 to 7 succeeded. On SIGTERM, SIGINT, SIGHUP or any failure the staging folder (with every plaintext) and the lock are removed. After SIGKILL, power loss or a crash no handler can run: nothing named `butler-backup-*` exists, the hidden staging folder may remain (**including a plaintext dump if the kill came during steps 3 to 6**), and the next run deletes it before it starts. The output folder is on the same file system as the staging folder by construction, so the rename is atomic.

### One run at a time, and a record of failures

A lock folder with the process id prevents two runs; a lock whose process is gone is taken over; a live one makes the new run exit 5. Every failed run appends one JSON line (`time_utc`, `started_utc`, `exit_code`, `reason`, `live_revision`, `deployed_head`) to `BACKUP_OUTPUT_DIR/.state/failures.jsonl` and prints the reason on stderr. A run that dies to SIGKILL cannot write that line; the missing backup is what shows it. **This file is not the operations view.** Writing a `recovery_observations` row is WPC-3.

## Behaviour added by WPC-3

New settings, all optional, all environment variables:

| Variable | Meaning |
|---|---|
| `BACKUP_KEEP_COPIES` (default `14`) | How many finished local copies to keep. A whole number of at least 1, otherwise exit 2 before anything is created. |
| `BACKUP_NAS_FOLDER` (default **empty**) | Folder of the NAS share. Empty means no NAS copy is attempted and the log says "local copy only". When set it must be an absolute, **already existing** and writable folder (a share that is not mounted fails with exit 2; the script never creates it), and neither the output folder nor inside it, nor the reverse. No path is chosen by this slice: the real share path is for the owner to name. |
| `BACKUP_CADDY_CA_FILE` (default empty) | Absolute path of the **public** Caddy CA certificate (the old job's `family-ca.crt`). Added to the encrypted files archive and checked in the `tar -t` listing. A file holding `PRIVATE KEY`, a file with no PEM certificate, a missing or relative path: exit 2. No path is chosen by this slice. |

New exit codes: 6 the NAS copy failed or did not verify (the local backup is kept), 7 the success row could not be written (the backup is kept), 8 pruning failed (the new backup is complete).

The run now continues after step 8 (the rename) with, in order:

9. **NAS copy, only if `BACKUP_NAS_FOLDER` is set.** The finished folder is copied into a hidden `.incoming-<name>` folder on the share, read back and hashed against its own `SHA256SUMS` (manifest, dump and archive), and only then renamed to `<name>`. Leftover `.incoming-butler-backup-*` folders of an earlier killed run are removed if the share allows it. The script **only copies**: it deletes nothing finished on the share, so a share that the Mac cannot delete from works, and weekly or monthly NAS retention is not this script's business. A killed run leaves at most a hidden `.incoming-*` folder on the share.
10. **Observation row.** One row in `public.recovery_observations` (`kind = 'backup_recorded'`, `outcome = 'succeeded'`) through the job's own connection: `docker exec` of `psql` in the postgres container as the database owner (the connection step 3 already uses). The statement carries no path, key, time or text; the database sets the time (the table's clock trigger refuses anything else) and the id (`gen_random_uuid()`). A run counts as succeeded only when the local folder, its verification and, if configured, the NAS copy are all complete.
11. **Retention.** Only after step 10 succeeded. Folders named exactly `butler-backup-<8 digits>T<6 digits>Z` that are real directories (not symbolic links) are sorted by name (which is UTC time), newest first; everything after the first `BACKUP_KEEP_COPIES` is removed, **except** the newest folder that verifies (manifest, dump and `SHA256SUMS` present, every listed file hashes as listed): that one is never removed even if the limit would remove it. If no folder verifies, nothing is removed and the run exits 8. Other names, symbolic links and the hidden `.state` folder are never touched. "14 daily copies" is implemented as 14 copies, one per nightly run: a second manual run on the same day takes a place. A damaged copy inside the newest 14 is left for a person to look at, not deleted.

**Failed runs.** Any failure after the postgres container and its database are known (revision mismatch, damaged dump, verification, NAS copy, termination by TERM, INT or HUP, an unexpected error) also writes one `outcome = 'failed'` row, best effort (the database may be what failed; a warning is logged if the row cannot be written). A failed run never prunes. After the success row exists, no failed row is written for that run (exit 7 or 8 leave a line in `failures.jsonl` only). Failures before the database is known (configuration, container lookup) and SIGKILL write no row: the operations view's 48-hour staleness is what shows those. The existing view counts only `succeeded` rows towards freshness, so a failed row never makes a backup look fresh.

## What this does not do

- No schedule, launchd template or install script (WPC-4); no restore drill (WPC-5).
- No NAS retention (the weekly/monthly share is the owner's design) and no deletion on the NAS. Whether the real share is one the Mac cannot delete from is not known; the script behaves the same either way.
- **The Caddy CA's private key is not archived.** `family-ca.crt` is only the public certificate. A restored stack that does not also get Caddy's data volume would issue certificates from a new CA, and devices would have to trust the new one (open question 9).
- The check that the operations view flips to stale after 48 hours is not repeated here: that is spec 084's view logic, tested there. Here only a row with the right category and a database-set time is written.
- `pg_restore --list` reads the archive header and table of contents. It does **not** read every data block, so a dump damaged in its data section but with a sound header can pass. Only an actual restore proves a backup (WPC-5). Checking that the output decrypts needs the private key, which the script must not hold; so decryptability is checked only in the tests, with a synthetic key.
- The document-archive volume and any other Docker volume are not archived; only paths on the host named in `BACKUP_FILE_PATHS`.
- Docker access means the process can run commands as the database owner in the postgres container. That is the "existing owner connection" the slice brief names; it is not least-privilege.
- No real recipient or key was used or is available to this work; encryption is tested only with a synthetic key pair.

## Database change

**None.** No migration, no grant, no database role. The observation row is written through the existing owner connection (the job's own connection, not the runtime role, which has `SELECT` only). A dedicated read-only dump role and an `INSERT` grant on `recovery_observations` (plan §4.2) would be migrations and grants, which are the owner's decision; they **await owner approval** and are not part of this slice. Rows in `recovery_observations` are append-only and cannot be deleted by anyone, so a test that writes them runs only in a disposable stack (the stack test here) and never in the shared migrated test database.

## Open questions (the owner has not answered any of these)

1. Which host paths belong in `BACKUP_FILE_PATHS` for the family installation (the old job archived its environment file, network file and filing folder, and the plan says the Caddy CA is missing). This slice names none.
2. Whether the document-archive Docker volume must be in the backup, and how.
3. The new age key pair and its public recipient (the plan says the private key for the current recipient is not held). Until then no real backup can be proven restorable.
4. Whether a dedicated dump role replaces the owner connection (needs an owner-approved grant).
5. The NAS folder and whether the Mac mini can delete from it.
6. (WPC-1) Whether `failures.jsonl` is still wanted now that failures are also observation rows. It is kept; it costs nothing and works when the database is down.
7. Whether "14 daily copies" means 14 runs (built) or one copy per UTC day for 14 days (a manual second run would then replace the first of its day).
8. Whether a failed NAS copy should write a `failed` row (built: yes, the run did not meet its contract; the local copy stays) or a `succeeded` row because the local backup is sound.
9. Whether Caddy's CA private key (in its data volume) belongs in the backup, and what the family expects after a restore: the same CA or a new one.
10. The real values for `BACKUP_NAS_FOLDER` and `BACKUP_CADDY_CA_FILE` on the family installation; both stay empty until named.

## Evidence

Hosted CI (not run here): a script-level test with a fake `docker` and real `age` in the repository checks job; a real-stack test in the containers job with real `pg_dump`, `pg_restore`, `alembic heads`, a scratch restore, real observation rows (also the failed one), a stand-in NAS folder and a synthetic CA certificate, using only the disposable `butler-ci` project and a synthetic key. See `convergence.md` for what ran.
