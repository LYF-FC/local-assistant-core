# Tasks: spec 125 (written after the code drafts, see convergence.md; boxes reflect the built state)

WPC-1 core port
- [x] T1 Container lookup by compose label; exactly one postgres and one api; project from the label when not given.
- [x] T2 Revision gate: live `alembic_version` against `alembic heads` of the api container; mismatch exits 3 and is recorded; no list of revisions; re-read after the dump.
- [x] T3 Staging folder, lock, stale-lock takeover, removal of old staging, cleanup on TERM/INT/HUP/exit, rename last.
- [x] T4 Failure record (`failures.jsonl`) for every failed run, including interruption.
- [x] T5 Configuration refusals: no output folder, no recipient file, private key as recipient, missing tool, missing or relative file path.

WPC-2 verify and manifest
- [x] T6 `pg_dump -Fc` in the postgres container; empty dump refused.
- [x] T7 `pg_restore --list` before encryption and before the rename; must exit 0, list entries and `alembic_version`.
- [x] T8 Files archive (relative names) read back with `tar -t`.
- [x] T9 age encryption to public recipients; header check; plaintext removed.
- [x] T10 `manifest.json` (time, commit, dirty flag, image, revision, head, sizes, SHA-256) and `SHA256SUMS`.

Tests and wiring
- [x] T11 `test-nightly.sh` (fake docker, real age) and wiring in `Makefile` policy and the CI `scope` job.
- [x] T12 `test-nightly-stack.sh` and its call at the end of `scripts/test-containers.sh`; `age` installed in the containers job.
- [x] T13 Short section in `docs/BACKUP_RESTORE.md`.
- [x] T14 `convergence.md`.

WPC-3 retention, observations, NAS folder, CA file
- [x] T15 `BACKUP_KEEP_COPIES` (default 14, whole number of at least 1) and `prune_local`: exact name pattern, real directories only, newest first, newest verified copy never removed, nothing removed when none verifies (exit 8), only after the success row.
- [x] T16 `record_observation` through `docker exec psql` as the owner: `succeeded` after local folder and NAS copy, exit 7 if it cannot be written (backup kept, no pruning).
- [x] T17 `failed` row from `record_failure` for every failure once the database is known; no row after the success row; none for configuration or lookup refusals.
- [x] T18 `BACKUP_NAS_FOLDER` (empty by default): existing writable absolute folder, not nested with the output folder; copy to hidden `.incoming-`, hash, rename; never deletes finished folders there; exit 6 on failure with the local copy kept.
- [x] T19 `BACKUP_CADDY_CA_FILE`: public certificate only, added to the encrypted archive, checked in the listing, flagged in the manifest.
- [x] T20 Script-level tests (sections 10 to 13) and real-stack additions; `docs/BACKUP_RESTORE.md` and `convergence.md` updated.

Not in this slice (later cards): launchd template and install script, retiring the old job, restore drill. Not done anywhere: any real NAS path, real key, real CA file or family stack.

WPC-4 installer
- [x] T21 `infra/launchd/local.butler.family-alpha-backup.plist.tmpl`: placeholders only, 02:15 daily, no run at load.
- [x] T22 `install-launchd.sh`: validation without reading a secret (private-key recipient refused), exact committed bytes at a recorded commit, record file with SHA-256, install folder not inside a repository, no overwrite of a differing recorded copy.
- [x] T23 Same label: other backup plists stop the install; bootout by label then bootstrap; exactly one loaded job or exit 1; previous plist kept and restored on a failed bootstrap (see T34); `--dry-run`, `--no-load`, `--check`.
- [x] T24 `test-install.sh` (fake `launchctl`, throwaway repository) and its wiring in `Makefile` `policy` and the CI `scope` job.

WPC-5 restore drill
- [x] T25 `restore-drill.sh`: re-hash the backup, decrypt into pipes, `pg_restore --list`, `tar -t`, restore into a throwaway container with no network, revision check, counts and hashes, optional comparison, timed JSON report, removal on every exit path.
- [x] T26 `test-restore-drill.sh` (fake `docker`, real `age`) and its wiring in `Makefile` `policy` and the CI `scope` job.
- [x] T27 Real-stack drill added as section 2b of `test-nightly-stack.sh` (already called by `scripts/test-containers.sh`, so no new switch-on is needed); written, not run here.
- [x] T28 `docs/BACKUP_RESTORE.md` guide: key pair off the Mini with two copies, install, first run, one restore, limits.
- [x] T29 `convergence.md` updated.

Not done in WPC-4/WPC-5: running the installer on a real Mac or any real launchd; the session quarantine inside the drill; a `restore_recorded` observation; a restore of a real backup with a real key; the real-data drill from the NAS copy (owner-gated); retiring the old `backup.sh` (owner step).

Fix after the first real run (`t_efbf774b`)
- [x] T30 `restore-drill.sh`: create the `DRILL_ROLES` stand-in roles (NOLOGIN, no password) in the throwaway server after `createdb`; validate the names; report restore failures as counts per SQLSTATE plus missing role names, never server text.
- [x] T31 `test-restore-drill.sh`: fake `docker` models roles and the server log; cases for default roles, a needed role that is missing, `DRILL_ROLES`, refused names, SQLSTATE count (87 checks).
- [x] T32 Every bare `[[ ]]` check in `scripts/backup/test-*.sh` stops explicitly (10 in `test-nightly-stack.sh`, 1 in each other test).
- [x] T33 `spec.md`, `plan.md`, this file, `convergence.md` and the guide sentence updated. Not run here: the real-stack test (no Docker); A1Claude reruns it.

Fix: failed install must not leave the old job unloaded silently (`t_e90def5b`)
- [x] T34 `install-launchd.sh`: stage the new plist and a rollback copy of the previous plist before the bootout; after it, a failed move or bootstrap removes `$PLIST.new` (both with and without a previous plist), restores and reloads the previous plist, and prints a NO NIGHTLY BACKUP IS LOADED banner with the load command when that fails.
- [x] T35 `test-install.sh` section 7b: `cp`/`mv` shims for a staging failure, a move failure, move plus reload failure, bootstrap plus reload failure; `fresh_old` empties the launchctl call log after the first install.
