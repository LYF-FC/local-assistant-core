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
