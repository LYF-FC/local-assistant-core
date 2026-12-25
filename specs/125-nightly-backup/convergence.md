# Convergence: spec 125 (provisional number), nightly backup script

Branch `work/ops-backup/a3-nightly-backup`, base `main` at `423f0ec`. This describes the commits on the branch (see `git log`). Nothing here is merged, scheduled, run against a family stack or accepted. Status records (master, register, generated views) are updated in the A6 step.

## What is implemented (source engineering on the branch)

- `scripts/backup/nightly.sh` (WPC-1 and WPC-2): compose-label lookup of the running postgres and api containers; revision gate comparing the live `alembic_version` with `alembic heads` of the api container (no list of revisions; read again after the dump); `pg_dump -Fc` in the postgres container; `pg_restore --list` on the plaintext dump before encryption; optional file archive read back with `tar -t`; age encryption to public recipients (a private key as recipient file is refused); `manifest.json` and `SHA256SUMS`; staging folder, lock, cleanup on TERM/INT/HUP, stale-staging removal, atomic rename last; one JSON failure line per failed run.
- `scripts/backup/test-nightly.sh`, `scripts/backup/test-nightly-stack.sh`; wiring in `Makefile` (`policy`), `.github/workflows/ci.yml` (`age` installed in the `scope` and `containers` jobs; the first test runs in `scope`), `scripts/test-containers.sh` (calls the stack test at its end, outside the browser block).
- A short section in `docs/BACKUP_RESTORE.md`.
- No migration, grant, role, compose or backend change.

## Checks of the documents against each other

Read through by the author after the code: spec.md, plan.md and tasks.md name the same variables, exit codes, steps and files. I found no contradiction between them. Two limits are stated in all three places on purpose: a SIGKILL can leave a hidden staging folder with a plaintext dump until the next run, and `pg_restore --list` does not read data blocks. No tool checked this; the Spec Kit steps were done by hand. **Order deviation:** the Spec Kit flow asks for spec, plan and tasks before the code. Here I read the plan and the repository first, then wrote `nightly.sh` and the script-level test, and wrote spec.md, plan.md and tasks.md after the first passing run of that test. The documents describe the code as built.

## Tests, by level

**Ran here, passed**
- `scripts/backup/test-nightly.sh` through `make policy` (macOS, system bash 3.2 compatible code, real `age`, fake `docker`): 47 checks passed, 0 failed. They cover the happy path with independent recomputation of sizes and hashes and decryption with a synthetic key, no plaintext in the output, revision mismatch (exit 3, both values on stderr and in the record, nothing finished), an unseen matching revision accepted, damaged dump (exit 4), configuration and lookup refusals, SIGTERM and SIGKILL during the dump, stale lock takeover, live lock refusal, and text checks on the script.
- The rest of `make policy` (repository policy, CI scope tests and the other script tests).

**Written, not run here (no Docker, PostgreSQL client or Linux here)**
- `scripts/backup/test-nightly-stack.sh` and its call in `scripts/test-containers.sh` (switched on there, so hosted CI runs it in the containers job; not run). It has been checked only by `bash -n` through the script-level test. Whether real `pg_dump | pg_restore --list` through `docker exec -i`, `alembic heads` in the api container, and the scratch restore behave as assumed is **unproven**.
- The `ci.yml` edits (installing `age` in two jobs) have not been run on hosted CI.
- No browser test was added or run.
- The Ubuntu `age` package providing `age-keygen` is assumed.

**Not covered at any level**
- A backup of the real family stack, a real key or recipient, a real restore of a produced backup (WPC-5), launchd, the NAS, a dump damaged inside its data blocks, a database larger than the temporary disk, behavior when Docker is stopped beyond the "no running postgres container" refusal.

## What remains

- Open questions 1 to 6 in `spec.md`, all unanswered by the owner.
- WPC-3 (retention, `recovery_observations`, NAS folder, Caddy CA), WPC-4 (launchd template, install, retirement of the old job, documentation), WPC-5 (restore drill).
- The full `make check` result is in the handoff.
