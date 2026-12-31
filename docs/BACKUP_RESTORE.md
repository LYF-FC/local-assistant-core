# Backup and recovery contract

Target: local-SSD PostgreSQL with encrypted, versioned backups to Nice and an independent Paris copy. Original files, configuration, migrations, keys, workflow definitions and model manifests need coordinated recovery. RAID and a writable mirrored share are not backups.

## Current evidence

CI performs a synthetic logical database dump/restore in a disposable PostgreSQL service. It checks schema and a sentinel record after restore. No household backup jobs, encryption keys, off-site access or scheduled production backups are configured in this increment.

## Production runbook requirements

- Agree RPO/RTO, then choose dump cadence and WAL/PITR if required.
- Use least-privilege backup identities, encryption, retention and immutable/offline copy; keep key recovery independently protected.
- Record backup start/end, database/schema version, file manifest/checksums, outcome and freshness; alert independently on overdue backups.
- Restore to a separate isolated host/database before validating; never overwrite the only live copy.
- Recover configuration/keys, apply the matching application version, restore DB and originals, validate counts/checksums/permissions and reconcile unfinished jobs.
- Disable sending/device writes during recovery until operation IDs and connector cursors are reconciled to avoid duplicate actions.
- Time a full cross-site rebuild and record actual results before approving production.

Schema downgrades in tests are not a production rollback strategy. Back up before migrations; favor compatible expand/contract changes and roll-forward repair. A previous image may be incompatible with a changed schema.

## Identity recovery requirement

0002 adds password hashes, token/CSRF digests and persistent rate windows to the protected database. Treat all as sensitive backup content. Before exposing a restored database, keep the API stopped and revoke every restored session under the trusted DB-administration recovery procedure. Spec 037 supplies a reviewed global batch CLI in [RESTORED_SESSION_QUARANTINE](RESTORED_SESSION_QUARANTINE.md), including non-Work users; its final clear-at-commit result is not permission to restart services. Otherwise a previously revoked session may be resurrected by an older backup. CI checks the 0002 schema restore with synthetic data; operational revocation/key/host recovery is a separate acceptance gate.

## Audit/approval guards and runtime grants

0003 restores protected audit/state functions and triggers as well as records. Restore through the trusted owner/migration path, verify sentinel records and mutation rejection, and then re-provision reviewed runtime grants using a distinct runtime secret. Runtime credentials cannot restore/disable guards. PostgreSQL roles are cluster objects and need explicit recovery provisioning; they are not assumed to be embedded in a database-only dump. Revoke restored sessions and reconcile pending/consumed approvals before real actions are ever enabled.

Jobs/outbox recovery: include durable_jobs and job_outbox with approvals and audit. CI preserves a synthetic interrupted lease across restore. Keep workers/dispatch disabled after restore pending authority/session review and external reconciliation; see DURABLE_JOBS.md.

Spec 007 recovery: back up memory_records and memory_revisions with audit/identity. A post-forgetting snapshot must restore with scrubbed current/history payload. Older backups can reintroduce forgotten data: retrieval/inference must remain disabled until post-backup forgetting decisions are reconciled. Independent retention/expiry and durable deletion reconciliation are not completed production features. See SCOPED_MEMORY.md.

## Synthetic login recovery boundary — 2026-11-05

Spec 016 managed work logins are cluster-global and are not included in ordinary database logical dumps. The restore suite does not recreate credential verifiers, enable workspaces or activate a provider. A new database OID changes the derived role/login identities. Keep restored consumers disabled and review independent secret recovery, reissue and pool/session revocation before activation. See WORK_CREDENTIAL_LIFECYCLE.md.

## Protected-file volume recovery boundary — 2026-11-05

The optional spec 017 secret volume contains plaintext protected by filesystem permissions; do not add it to general archives or treat logical DB restore as credential recovery. Keep restored workspace/adapter disabled, review OID/roles and password-manager/reissue/session state, then explicitly prepare/activate a fresh bundle. No full-host/secret-restore acceptance is delivered by the hosted synthetic overlay. See WORK_SYNTHETIC_ADAPTER.md.

## Work forgetting restore contract — 2026-11-05

Spec 018 specifies a future work-only suppression ledger reconciled before restored content/indexes become readable. The in-memory forget projection does not update any ledger or erase backups. Persistent historical redaction, derived-copy purge/export tracking, chosen backup expiry and independent document-key recovery remain required before content capture. See WORK_LIFECYCLE_CONTRACTS.md.

## Persisted drafts after-forget restore — 2026-11-05

Migration 0010/current/history/audit/tombstone state is included in the logical restore sentinel. A dump taken after forget preserves null draft histories/tombstone; independent source objects remain. This does not suppress payload restored from a backup older than the deletion, erase prior exports or recover document keys. Newer external suppression reconciliation and host/key acceptance remain #5/#25. See WORK_DRAFT_PERSISTENCE.md.

## Prepared-review hash recovery — 2026-11-05

Migration 0011 stores content hashes only in private scrub-capable preparations, not immutable audit. Draft forgetting clears those hashes atomically. The after-forget dump/restore sentinel checks live and null-hash preparations, metadata audit, RLS/copy-role denial and existing draft tombstones. Old client responses, original sources and older-backup suppression/key recovery remain separate gates. See WORK_DRAFT_REVIEW.md.

## Synthetic Work expiry reconciliation — spec 030

The manual disabled-workspace cleanup procedure in [WORK_RETENTION](WORK_RETENTION.md) redacts expired current/history/party/request/review payloads atomically with a completion receipt. The logical restore sentinel verifies the disabled state, redactions, retained live control and receipt from a post-cleanup dump. This neither prevents resurrection from older backups nor reconciles a newer independent suppression ledger, stale restored grants/sessions, document keys, derived stores or downloaded exports. Restored Work stays quarantined pending applicable recovery gates. Migration 0016 refuses downgrade when retention evidence exists.

## Reviewed synthetic Work restore quarantine — spec 031

Spec 031 adds a manual reviewed quarantine step after isolated logical restore inspection. Explicit target, workspace disable, grant removal and revocation of all current grantees’ platform sessions commit with a metadata receipt. The restore drill copies a synthetic active session and verifies it stops resolving afterward, while private content/redactions stay unchanged. This is neither automatic startup enforcement nor older-backup suppression; applicable credentials/keys/jobs/source/derived/export/full-host gates still precede activation. See WORK_RESTORE_QUARANTINE.md.

## Older-backup forgetting reconciliation — spec 032

Merged prior implementation review/spec 032 tests a real pre-forgetting dump with a separately exported newer terminal-decision file, then quarantines and reconciles that older restored snapshot. Current/history/party/request/hash redactions and receipt are atomic; live control survives and Work stays disabled/no-grant. A manually supplied metadata digest is not authenticated/latest-complete proof, and absent IDs acquire no durable ban. Independently protect/verify the latest applicable ledger; full-host/keys/credentials/derived/unmanaged copies remain open. See WORK_BACKUP_SUPPRESSION.md.

## Authenticated Work recovery manifests — spec 033

Spec 033 requires authenticated suppression files in the normal CLI, anchored by a separately retained workspace key and independently trusted public fingerprint. The synthetic old-backup drill removes its primary key file and recovers a separate copy outside the database dump before authentication/reconciliation. This is not physical off-site/hardware key recovery, encryption, revocation/latest-completeness or full-host acceptance. See WORK_MANIFEST_AUTHENTICATION.md.


## Known checkpoint and pending Work input — specs 034/035

Merged prior implementation review requires the independently retained source export hash for normal authenticated manifest verification/reconciliation; see WORK_MANIFEST_AUTHENTICATION.md. Merged prior implementation review/spec 035 separately discards restored pending captures/corrections/forget/confirmation requests and cached review hashes after quarantine, preserving retained notes/parties/sources and completed outcomes. Migration 0018, exact target/plan/time, bounded all-or-nothing effects, immutable metadata audit and downgrade refusal apply. Run it explicitly with services stopped; it does not reconcile global approvals/outbox or activate any consumer. See WORK_RESTORE_REQUESTS.md.


## Selected restored no-op authority — spec 036

After isolated restore and before restarting consumers, the merged prior implementation review [reviewed execution quarantine](RESTORED_EXECUTION_QUARANTINE.md) cancels selected outstanding no-op approvals and dead-letters selected queued/leased no-op jobs, clearing leases and rejecting old-token completion. Explicit target/scope/IDs, clean owner, current exact review and fail-fast table locks are required. Payloads, consumed approvals and completed/unselected history remain unchanged. No schema/grant change or automatic activation. This proves only selected coverage; full inventory, restored sessions/Work/credentials/keys, future external receipts and full-host acceptance remain separate gates.

## Global restored-session batches — spec 037

Merged prior implementation review global quarantine invalidates all current unrevoked platform sessions in freshly reviewed bounded batches, preserving already-revoked timestamps, credentials and other state. Every batch has its own exact target/time/hash and atomic receipt; replay cannot advance it. Copied non-Work active tokens and expired rows are covered by logical restore/container checks. Keep consumers stopped throughout remaining recovery; new sign-in remains possible with unchanged credentials after deliberate activation. No schema or automatic startup change. See RESTORED_SESSION_QUARANTINE.md.

## Consolidated recovery assessment — spec 038

Use [RECOVERY_ASSESSMENT](RECOVERY_ASSESSMENT.md) for an audited, non-mutating inventory, optional independently pinned checkpoint assessment, and the existing-tool operator sequence. Counts, caps and cross-scope work remain explicit; no report hash authorizes cleanup or startup. Staged real restore/container checks observe progress while deliberately retained work and independent acceptance gates remain visible. This grouped package does not replace actual full-host/off-site evidence.


## Discovery review inbox and selected digest — spec 045 candidate

Migration 0019 and its non-public fixed-search-path helpers are part of checked schema/role setup. The logical drill retains digest preparation metadata with its originating session retired and private grant removed; it stores no digest body. This tests preservation, not restored current authority, latest completeness or independent recovery. Existing global session quarantine and full-host/key/owner acceptance remain mandatory. See [review inbox guide](DISCOVERY_REVIEW_INBOX.md).


Spec060 [installation configuration](INSTALLATION_SETUP.md) participates in full logical backup/restore: UUID, defaults, revision snapshots and attribution are retained without reinitialization or activation. The synthetic restore harness compares the restored record/history with a private temporary manifest. A sanitized setup template excludes identity/history and is not a recovery backup. Downgrading0030 destroys the new state; reviewed backup recovery is required.

## Recovery-set manifest verification — spec 074 (cross-reference, synthetic-only)

[RECOVERY_SET](RECOVERY_SET.md) documents an offline manifest check (`python -m app.recovery_set generate|verify`) of the integrity and authenticity of a defined backup set, with a synthetic drill in `scripts/test-db-restore.sh`. It does not restore or stage data, observe backup freshness, schedule backups, manage keys or reconcile forgetting, and it delivers no recovery procedure, clean-host recovery or RPO/RTO. A manifest that verifies is not permission to restore: older backups can still reintroduce forgotten data, and the reconciliation procedures on this page remain required. The boundaries stated elsewhere on this page are unchanged.

## Local-folder write authority — spec 081

A logical restore of the whole database leaves the synthetic local-folder pilot closed for writing until an explicit
new activation, and restored filing requests never write. Physical rollback of the database cannot be recognised:
withdraw writes first. See [LOCAL_FOLDER_PILOT](LOCAL_FOLDER_PILOT.md).

## Nightly backup script — spec 125 (WPC-1 to WPC-5; installing it is an owner step)

`scripts/backup/nightly.sh` backs up a running Butler compose stack: containers found by compose label, the live migration revision compared with the deployed api image's own `alembic heads` (a mismatch fails loudly and is recorded), `pg_dump -Fc`, `pg_restore --list` before encryption, optional host files named in `BACKUP_FILE_PATHS`, age encryption to public recipients, a manifest with commit, revision, sizes and SHA-256, and a final atomic rename so the output folder never shows a partial backup. It then optionally copies the finished folder to `BACKUP_NAS_FOLDER` (empty by default; copy only, hashed after copying, never deletes there), writes one `recovery_observations` row (`succeeded`, or `failed` for a failed run once the database is known) through its own owner connection, and only after a fully successful run keeps the newest `BACKUP_KEEP_COPIES` (default 14) local copies, never removing the newest copy that verifies. `BACKUP_CADDY_CA_FILE` adds the public Caddy CA certificate to the encrypted archive (the CA's private key is not archived). `pg_restore --list` does not read every data block: only a restore proves a backup. No real key, family stack or off-site copy has been used or proven. See [spec 125](../specs/125-nightly-backup/spec.md).

### Guide: key pair, install, first backup, one restore (owner steps)

Nothing below has been run on the real Mac mini or with a real key; it was written and tested only against synthetic stacks (see the spec's convergence). Until step 5 succeeds, treat every backup as **unproven**, including the old ones from 20 and 21 December (the private key for that recipient is not held).

1. **Make the key pair away from the Mini and the NAS.** On another computer: `age-keygen -o butler-backup-identity.txt`. It prints the public recipient (`age1...`). The file holds the **private** key. Make **two copies** in two different places that are not the Mini, not the NAS and not inside any backup folder (for example a password manager and an offline drive), and check that both copies open. Never paste the private key into a chat, a ticket or a terminal on the Mini. Put only the public line into a file on the Mini, for example `backup-recipient`.
2. **Install the one job.** On the Mini, from a clean checkout of `main` at the merged commit (the installer copies the script as committed, so the checkout may change or disappear later):

   ```sh
   export BACKUP_OUTPUT_DIR=...            # folder for finished backups (required, absolute)
   export BACKUP_AGE_RECIPIENT_FILE=...    # the file with the PUBLIC recipient (required, absolute)
   # optional: BACKUP_COMPOSE_PROJECT, BACKUP_FILE_PATHS (one absolute path per line), BACKUP_NAS_FOLDER,
   #           BACKUP_CADDY_CA_FILE, BACKUP_KEEP_COPIES, BACKUP_APP_REPO (git folder of the deployed app, for the manifest)
   bash scripts/backup/install-launchd.sh --dry-run    # shows the commit, the copy and the plist; writes nothing
   bash scripts/backup/install-launchd.sh              # installs
   bash scripts/backup/install-launchd.sh --check      # commit, SHA-256 of the copy and exactly one loaded job
   ```

   The installer puts a copy of `nightly.sh` at the recorded commit under `~/.local/share/butler-backup/releases/<commit>/` and writes `~/Library/LaunchAgents/local.butler.family-alpha-backup.plist` (**the same label** and 02:15 slot as the existing job). It boots out whatever is loaded under that label, boots the new plist in, and fails unless exactly one job carries the label. The job no longer depends on any checkout. The previous plist is kept in `previous-plists/`. It refuses a recipient file that holds a private key and refuses to continue if another LaunchAgent file looks like a backup schedule. To update later, run it again from a newer commit (older copies stay for rollback). It does **not** touch the old `backup.sh`, any database or container, and it does not run a backup.
   Which host files belong in `BACKUP_FILE_PATHS` (the old job archived its environment file, network file and filing folder) and the real NAS and CA-file paths are your decisions; the installer chooses none. On macOS, choose a `BACKUP_OUTPUT_DIR` outside Documents, Desktop and Downloads: there a scheduled job may write but not list the folder. The backup is then made, but old copies are not removed and the run ends with exit 8. Without `BACKUP_APP_REPO` the manifest records the application commit as `unknown`.
3. **Run it once now** instead of waiting for 02:15: `launchctl kickstart gui/$(id -u)/local.butler.family-alpha-backup`. Output goes to `~/.local/share/butler-backup/logs/`. A finished folder `butler-backup-<UTC>` in the output folder (and on the NAS, if set) means the checks inside the job passed. A failure leaves a line in `<output>/.state/failures.jsonl` and, once the database is known, a `failed` row for the operations view.
4. **Do not retire the old job yet.** Only after step 5 succeeds on a backup made by this job, move the old uncommitted `backup.sh` aside yourself. Never run both. Then run `bash scripts/backup/install-launchd.sh --check` again.
5. **Prove one restore.** Bring one finished backup folder (best the **NAS copy**, so the NAS is proven too) to the machine that holds a copy of the private key, which has Docker and the `postgres:17` image. Then:

   ```sh
   bash scripts/backup/restore-drill.sh --backup /path/to/butler-backup-<UTC> --identity /path/to/butler-backup-identity.txt --report drill-report.json
   ```

   The drill re-hashes the files, decrypts the dump and the file archive into pipes (no plaintext on disk), starts a throwaway PostgreSQL container **with no network** and no mounts, restores the dump there, checks that the restored migration revision equals the manifest, takes per-table row counts and content hashes, and removes the container. It never touches the live stack unless you ask it to compare: set `DRILL_COMPARE_PROJECT` (compose project of the running stack) and, for a system that is in use, `DRILL_COMPARE_TABLES` (comma-separated `schema.table` names that are stable) because a live database keeps changing. The report records the time of each step, so the total is a measured restore time for this data on this machine, not a promise. Exit 0 means this one backup restored; exit 3 the files or the key do not verify, 4 the restore failed, 5 the data differs.
   Real data lands decrypted inside that throwaway container on that machine for the length of the run, and the report holds no row content. Do the drill only on a machine and account where family data may be.

**Before a real restore, stop the reminder and routine services** (spec 128) and start them again only after reviewing the restored reminders and routines: see [Family installation](TASK_REMINDERS.md#family-installation-spec-128). The drill needs no such step.

**If a childcare journal was ever erased** (spec 142), everything except the database stays stopped until the erased journals are checked and the restored sessions are ended: see [After restoring a backup](CHILDCARE_ERASE.md#after-restoring-a-backup).

**What the drill does not do.** It does not run the [session quarantine](RESTORED_SESSION_QUARANTINE.md) (the report says `quarantine: not_done` and counts the unrevoked sessions in the restore): a drill database is thrown away, but a real recovery must quarantine before any consumer starts. It does not restore owners or grants and creates only empty, login-less stand-in roles named `butler` and `butler_runtime` in the throwaway server (set `DRILL_ROLES` if your database uses other role names), does not restore archived files to disk, does not start the application against the restore, and does not prove the document-archive volume or the Caddy CA private key (neither is in the backup). One restore of one backup does not prove tomorrow's backup: repeat after any change of key, script or settings.
