# Plan: spec 125, nightly backup script (WPC-1, WPC-2 and WPC-3)

## Files

- `scripts/backup/nightly.sh`: the job (bash 3.2 compatible, because launchd on macOS runs the system bash). Configuration by environment only.
- `scripts/backup/test-nightly.sh`: script-level test. A fake `docker` on `PATH` answers the label lookup, revision queries, `alembic heads`, `pg_dump` and `pg_restore --list`; `age` and `age-keygen` are real. Everything lives in a temporary folder outside the repository.
- `scripts/backup/test-nightly-stack.sh`: the same job against the running disposable `butler-ci` stack of `scripts/test-containers.sh` (real `pg_dump`, `pg_restore --list`, `alembic heads`, a scratch restore, a forced revision mismatch that it undoes). Refuses to run for any other project.
- Wiring: `Makefile` `policy` target and the `scope` job in `.github/workflows/ci.yml` run the first test (the job installs `age`); `scripts/test-containers.sh` runs the second at its end, outside the browser block so it runs in every container run; the containers job installs `age`.
- `docs/BACKUP_RESTORE.md`: one short section stating what the script does and does not do.
- WPC-3 changes the same files: `nightly.sh` (retention, observation row, NAS copy, CA file), `test-nightly.sh` (sections 10 to 13; the fake `docker` now answers the observation `INSERT`), `test-nightly-stack.sh` (real rows, stand-in NAS folder, synthetic CA certificate) and `docs/BACKUP_RESTORE.md`.
- No source under `backend/`, no migration, no grant, no compose file.

## Design decisions

- **Lookup by compose label, not by path.** The old failure was a hard-coded path; labels survive any checkout location. With several projects running and no `BACKUP_COMPOSE_PROJECT`, the script refuses rather than guesses.
- **Deployed head from the api container.** `alembic heads` needs no database connection, so it asks the code that is actually running. This removes the static list.
- **Plaintext only in a private work folder, only until encrypted.** The script holds public recipients only, so it cannot decrypt to verify; verification therefore happens on the plaintext before encryption, inside a 0700 folder under the staging folder. The alternative (streaming the dump through `tee` into `pg_restore --list` and `age`) avoids the plaintext file but relies on `pg_restore` accepting a non-seekable pipe and on process-substitution exit codes, which could not be tested here.
- **`pg_restore --list` runs in the postgres container** so the host needs no PostgreSQL client and the version always matches the server.
- **Staging under the output folder** (`.state/staging`) so the final `mv` is an atomic rename on one file system. A kill leaves a hidden folder, never a `butler-backup-*` one.
- **Lock by `mkdir` plus pid** (macOS has no `flock`). A pid can be reused; the consequence is a refused run, not a corrupt one.
- **Failure record as a JSON line in the state folder.** The operations view needs a database write (WPC-3); this is the interim record.
- **`runw` helper.** Child processes run in the background and are waited for, because bash defers a trap until a foreground child ends; this makes SIGTERM clean up at once and kill the child.
- **No file selection in the script.** The host paths are the owner's choice (open question 1).

## WPC-3 design decisions

- **Observation through `docker exec psql` as the owner.** The brief says to use the existing owner connection; the runtime role has `SELECT` only. The statement is a constant with one of two closed words; nothing from the run (path, text, time) enters the database. The id comes from `gen_random_uuid()` (built in since PostgreSQL 13) so the host needs no UUID tool; the time comes from the table's default, which its trigger requires.
- **Success row after the NAS copy, before pruning.** A row means "the whole run met its contract". Pruning last means a failed or unrecorded run never shrinks the history. If the row cannot be written, the run exits 7 and does not prune (conservative: one extra copy).
- **A failed row is written from the one place that already records failures (`record_failure`)**, so every failure path, including TERM, gets it once; a marker prevents a second row; `OBS_DONE` prevents a failed row after a success row. The database user and name are read right after the postgres container is found, so even "no api container" produces a row.
- **Retention by name, newest first, count not calendar.** Names are UTC time, so sorting names sorts time; no `stat`, no `find -mtime` differences between macOS and Linux. Only the exact name pattern and real directories qualify. The newest copy that re-hashes correctly is protected against the limit.
- **NAS: copy to a hidden name, hash the copy, rename, never delete finished folders.** A half-copied backup is never visible under a final name on the share. The folder must exist: creating it would write to the local disk when the share is not mounted.
- **CA file as a plain setting that must be a public certificate.** It is appended to the list of archived paths, so the tar listing check and the manifest flag cover it; a private key at that path is refused.

## Test levels

1. Script level with a fake `docker` (107 checks after WPC-3): happy path, manifest and checksums recomputed independently, decrypt with a synthetic key, no plaintext in the output, revision mismatch (exit 3, both values named, recorded, nothing finished), a matching revision never seen before is accepted, damaged dump (exit 4), configuration and lookup refusals, SIGTERM and SIGKILL mid-dump, stale and live lock, text checks that the script names no family path and no revision number; WPC-3: one succeeded row on success with the exact statement, one failed row for mismatch, damaged dump and TERM, no row for configuration or lookup refusals, exit 7 with the backup kept when the row cannot be written, 20 copies pruned to 14 with unrelated names untouched, no pruning after a failed run, the newest verified copy kept with a limit of 1 beside a damaged newer copy, bad limits refused, NAS copy identical and verified with nothing deleted on the NAS, NAS copy failure and corruption (exit 6, local copy kept, nothing left on the NAS, failed row), missing, relative and nested NAS folders refused, CA file listed in the decrypted archive and flagged in the manifest, key, non-certificate, missing and relative CA paths refused.
2. Real stack (CI only): real tools against the disposable stack, now also real `recovery_observations` rows (one succeeded, then one failed after the forced mismatch), the stand-in NAS copy and the CA file in the decrypted archive.
3. Not covered at any level here: restore of a real backup with a real key, the real family stack, launchd, a real NAS share (permissions, mount behavior, a share the Mac cannot delete from), the operations view reading these rows after 48 hours, a dump damaged inside its data section.

## Risks

- The fake `docker` cannot show that the real tools accept each other's bytes; that is level 2, not run here.
- `docker exec ... printenv`, `psql` and `alembic heads` are assumed available in the stock `postgres:17` and the backend image; the backend image was read (`Dockerfile`: alembic installed, `alembic.ini` and `alembic/` in `/app`, which is the working directory), the real run was not done.
- The fake `docker` cannot show that the real `psql` accepts the `INSERT` inside the container (`gen_random_uuid()`, trigger, check constraint); that is only the real-stack test, not run here.
- A failed observation costs one `docker exec`; if the database hangs rather than fails, a TERM cleanup could wait on it. No timeout command exists on stock macOS, so none is used.
- On SIGKILL a plaintext dump can remain in hidden staging until the next run (spec.md says so).
