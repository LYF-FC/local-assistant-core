# Spec 125 (provisional number): nightly encrypted backup script with verification and manifest

**The number 125 is provisional.** 123 and 124 are taken by PRs #170 and #171; 121 and 122 are used by branches not yet merged. Synthetic data only. No schedule is installed, no real key, no family stack, no launchd job, no NAS path is touched. This document claims no gate acceptance and no status change; the master, decision log, register and generated views are updated in the A6 step.

**State: written after the first code draft and its script-level test (see the order deviation in `convergence.md`); it describes the code as built. `convergence.md` says what was built and tested.**

## Source of this contract

- **The slice brief** is kanban task `t_81510b50` (WPC-1 and WPC-2 of the A2 plan `wpc-a2-plan.md`, 24 December 2026). It comes from the slice planner and was released by standing delegation; it is not an owner decision. The A1 corrections in the task win over the plan: next free spec folder, running-container lookup instead of a worktree path, no migration, grant or database role (use the existing owner connection), no static allowlist of revisions.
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

## What this does not do

- No schedule, launchd template or install script (WPC-4); no retention pruning, no `recovery_observations` row, no NAS copy, no Caddy CA in the archive (WPC-3); no restore drill (WPC-5).
- `pg_restore --list` reads the archive header and table of contents. It does **not** read every data block, so a dump damaged in its data section but with a sound header can pass. Only an actual restore proves a backup (WPC-5). Checking that the output decrypts needs the private key, which the script must not hold; so decryptability is checked only in the tests, with a synthetic key.
- The document-archive volume and any other Docker volume are not archived; only paths on the host named in `BACKUP_FILE_PATHS`.
- Docker access means the process can run commands as the database owner in the postgres container. That is the "existing owner connection" the slice brief names; it is not least-privilege.
- No real recipient or key was used or is available to this work; encryption is tested only with a synthetic key pair.

## Database change

**None.** No migration, no grant, no database role. A dedicated read-only dump role and an `INSERT` grant on `recovery_observations` (plan §4.2) would be migrations and grants, which are the owner's decision; they await owner approval and are not part of this slice.

## Open questions (the owner has not answered any of these)

1. Which host paths belong in `BACKUP_FILE_PATHS` for the family installation (the old job archived its environment file, network file and filing folder, and the plan says the Caddy CA is missing). This slice names none.
2. Whether the document-archive Docker volume must be in the backup, and how.
3. The new age key pair and its public recipient (the plan says the private key for the current recipient is not held). Until then no real backup can be proven restorable.
4. Whether a dedicated dump role replaces the owner connection (needs an owner-approved grant).
5. The NAS folder and whether the Mac mini can delete from it.
6. Whether a failed-run line in `failures.jsonl` is enough until WPC-3 writes the observation row.

## Evidence

Hosted CI (not run here): a script-level test with a fake `docker` and real `age` in the repository checks job; a real-stack test in the containers job with real `pg_dump`, `pg_restore`, `alembic heads` and a scratch restore, using only the disposable `butler-ci` project and a synthetic key. See `convergence.md` for what ran.
