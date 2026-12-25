# Plan: spec 125, nightly backup script (WPC-1 and WPC-2)

## Files

- `scripts/backup/nightly.sh`: the job (bash 3.2 compatible, because launchd on macOS runs the system bash). Configuration by environment only.
- `scripts/backup/test-nightly.sh`: script-level test. A fake `docker` on `PATH` answers the label lookup, revision queries, `alembic heads`, `pg_dump` and `pg_restore --list`; `age` and `age-keygen` are real. Everything lives in a temporary folder outside the repository.
- `scripts/backup/test-nightly-stack.sh`: the same job against the running disposable `butler-ci` stack of `scripts/test-containers.sh` (real `pg_dump`, `pg_restore --list`, `alembic heads`, a scratch restore, a forced revision mismatch that it undoes). Refuses to run for any other project.
- Wiring: `Makefile` `policy` target and the `scope` job in `.github/workflows/ci.yml` run the first test (the job installs `age`); `scripts/test-containers.sh` runs the second at its end, outside the browser block so it runs in every container run; the containers job installs `age`.
- `docs/BACKUP_RESTORE.md`: one short section stating what the script does and does not do.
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

## Test levels

1. Script level with a fake `docker` (47 checks): happy path, manifest and checksums recomputed independently, decrypt with a synthetic key, no plaintext in the output, revision mismatch (exit 3, both values named, recorded, nothing finished), a matching revision never seen before is accepted, damaged dump (exit 4), configuration and lookup refusals, SIGTERM and SIGKILL mid-dump, stale and live lock, text checks that the script names no family path and no revision number.
2. Real stack (CI only): real tools against the disposable stack.
3. Not covered at any level here: restore of a real backup with a real key, the real family stack, launchd, the NAS, a dump damaged inside its data section.

## Risks

- The fake `docker` cannot show that the real tools accept each other's bytes; that is level 2, not run here.
- `docker exec ... printenv`, `psql` and `alembic heads` are assumed available in the stock `postgres:17` and the backend image; the backend image was read (`Dockerfile`: alembic installed, `alembic.ini` and `alembic/` in `/app`, which is the working directory), the real run was not done.
- On SIGKILL a plaintext dump can remain in hidden staging until the next run (spec.md says so).
