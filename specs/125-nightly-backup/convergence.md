# Convergence: spec 125 (provisional number), nightly backup script, WPC-1 to WPC-3

Branch `work/ops-backup/a3-nightly-backup`, base `main` at `423f0ec`. This describes the commits on the branch (see `git log`). Nothing here is merged, scheduled, run against a family stack or accepted. Status records (master, register, generated views) are updated in the A6 step.

## What is implemented (source engineering on the branch)

- `scripts/backup/nightly.sh` (WPC-1 and WPC-2): compose-label lookup of the running postgres and api containers; revision gate comparing the live `alembic_version` with `alembic heads` of the api container (no list of revisions; read again after the dump); `pg_dump -Fc` in the postgres container; `pg_restore --list` on the plaintext dump before encryption; optional file archive read back with `tar -t`; age encryption to public recipients (a private key as recipient file is refused); `manifest.json` and `SHA256SUMS`; staging folder, lock, cleanup on TERM/INT/HUP, stale-staging removal, atomic rename; one JSON failure line per failed run.
- **WPC-3, same script:**
  - `BACKUP_KEEP_COPIES` (default 14): after a fully successful run, keep the newest N finished local folders (exact name pattern, real directories only), never remove the newest folder that re-verifies, remove nothing and exit 8 if none verifies. A failed run never prunes.
  - `recovery_observations`: one `backup_recorded` row, `succeeded` after the local folder and the NAS copy (if any) are complete, `failed` for any failure after the database is known, through `docker exec psql` as the database owner (the job's own connection). Exit 7 if the success row cannot be written (backup kept, no pruning). No row for configuration or lookup refusals or for SIGKILL.
  - `BACKUP_NAS_FOLDER`, empty by default: an existing writable folder; copy to a hidden `.incoming-` name, hash the copy against `SHA256SUMS`, rename; copy only, never deletes finished folders there; exit 6 on failure with the local copy kept and a `failed` row.
  - `BACKUP_CADDY_CA_FILE`, empty by default: public certificate only (a private key or a non-certificate is refused), added to the encrypted files archive, checked in the archive listing, flagged `caddy_ca_included` in the manifest.
- `scripts/backup/test-nightly.sh` (fake docker, real `age`; 107 checks after WPC-3), `scripts/backup/test-nightly-stack.sh` (real stack, extended for WPC-3); wiring unchanged from the first commit (`Makefile` `policy`, `.github/workflows/ci.yml`, and the call at the end of `scripts/test-containers.sh`, so hosted CI runs the real-stack test; this slice added no new browser test and needed no new wiring).
- `docs/BACKUP_RESTORE.md` section extended. No migration, grant, role, compose or backend change.

## Checks of the documents against each other

Read through by the author after the code: spec.md, plan.md and tasks.md name the same variables, exit codes (1 to 8), steps and files; the test counts and the list of what is not covered agree. I found no contradiction between them. Limits stated in the documents on purpose: a SIGKILL can leave a hidden staging folder with a plaintext dump until the next run; `pg_restore --list` does not read data blocks; the Caddy CA private key is not archived; "14" means 14 copies, not 14 calendar days. No tool checked this; the Spec Kit steps were done by hand. **Order deviation (twice):** the Spec Kit flow asks for spec, plan and tasks before the code. For WPC-1/2 and again for WPC-3 I read the plan and the repository, wrote the code and the script-level test, and wrote or updated spec.md, plan.md and tasks.md after the first passing run of that test. The documents describe the code as built. **Folder choice:** WPC-3 extends folder 125 instead of opening the "next free" number (see spec.md).

## Tests, by level

**Ran here, passed**
- `scripts/backup/test-nightly.sh` through `make policy` (macOS, system bash 3.2 compatible code, real `age`, fake `docker` and fake `cp`): 107 checks passed, 0 failed (the last full run printed `passed: 107, failed: 0`). WPC-3 checks: exact observation statement and one succeeded row; one failed row for revision mismatch, damaged dump and TERM; no row for configuration or lookup refusal; exit 7 with the finished backup kept and no failed row; 19 seeded copies plus one run pruned to exactly 14 with unrelated names, a symbolic link and the state folder untouched; no pruning after a failed run; with a limit of 1 beside a damaged newer copy the run's own verified copy survives and the damaged copy is left; limits 0, abc, -3 and 1.5 refused; NAS copy identical and verified, nothing deleted among 20 pre-existing NAS folders; NAS copy tool failure and a corrupted copy (exit 6, local copy kept, nothing left on the NAS, failed row); missing, relative and nested NAS folders refused; CA file listed in the decrypted archive with identical bytes; private-key, non-certificate, missing and relative CA paths refused.
- `ruff check` and `ruff format --check` on `backend` and `pdf-worker`; repository policy and CI scope tests (in `make policy`).
- The edits to `test-nightly-stack.sh` after that 107-check run were re-checked only by `bash -n` in the final `make policy` run (see the handoff for the exact result).

**Written, not run here (no Docker, PostgreSQL client or Linux here)**
- `scripts/backup/test-nightly-stack.sh` and its call in `scripts/test-containers.sh` (switched on there, so hosted CI runs it in the containers job; not run). New in WPC-3: it counts real `recovery_observations` rows (0 before; 1 succeeded after the real run; 1 succeeded and 1 failed after the forced revision mismatch), checks that the succeeded row falls inside the view's 48-hour window, compares the stand-in NAS copy with `diff -r` and finds the synthetic CA certificate in the decrypted archive. Whether the real `psql` accepts the `INSERT` (`gen_random_uuid()`, the clock trigger, the check constraints), and whether real `pg_dump | pg_restore --list` through `docker exec -i` and `alembic heads` behave as assumed, is **unproven**. The rows it writes are append-only and are never deleted; they live in the disposable `butler-ci` stack, which `test-containers.sh` removes with its volumes, and the test refuses any other project. It does not run in the shared migrated PostgreSQL test database.
- The `ci.yml` edits (installing `age` in two jobs) have not been run on hosted CI.
- No browser test was added or run. No PostgreSQL integration test was added or run.
- The Ubuntu `age` package providing `age-keygen` is assumed.

**Not covered at any level**
- A backup of the real family stack, a real key or recipient, a restore of a produced backup (WPC-5), launchd, a real NAS share (mount behavior, permissions, a share the Mac cannot delete from), the operations view flipping to stale 48 hours after a row written by this job (spec 084's view logic is tested in its own spec; here only the row is checked), a dump damaged inside its data blocks, a database larger than the temporary disk, Docker stopped beyond the "no running postgres container" refusal, a database that hangs instead of failing while a failed row is written.

## What remains

- Open questions 1 to 10 in `spec.md`, all unanswered by the owner. WPC-3-specific: whether 14 means copies or days, whether a failed NAS copy is a failed row, whether the Caddy CA private key belongs in the backup, the real NAS and CA paths. The dedicated dump role and an `INSERT` grant would be a migration and grants: they await owner approval and are not part of this work.
- WPC-4 (launchd template, install, retirement of the old job, documentation), WPC-5 (restore drill).
- Status records are updated in the A6 step.
