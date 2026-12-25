# Tasks: spec 125 (written after the first code draft, see convergence.md; boxes reflect the built state)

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

Not in this slice (later cards): retention, `recovery_observations`, NAS folder, Caddy CA, launchd template and install script, retiring the old job, restore drill.
