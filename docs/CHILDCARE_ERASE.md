# Erase a childcare journal (spec 142)

Status: engineering only. Tested with synthetic data. Never run on the family installation.

An erase is final. Only a backup made before it still holds the journal.

## Once: create the record

The record lists erased journals by id and time. It holds nothing about a child.

1. Choose a folder on the Mac that is **not** inside a backup folder and **not** in `BACKUP_FILE_PATHS`: a restore would bring an old copy back.
2. Put it in the private `.env`: `BUTLER_ERASURE_FOLDER=/absolute/path`.
3. Create the record:

   ```sh
   butler() { docker compose --env-file .env -f infra/core/compose.yml -f infra/core/erasure-guard.override.yml "$@"; }
   erasure() { butler run --rm -T -v "<the folder>:/erasures" migrate python -m app.care_erasure --environment <env> --record /erasures/erased-journals.jsonl "$@"; }
   erasure init
   ```

   The two short commands last until the Terminal window is closed; enter them again next time.

4. From now on, always start Butler with the guard file, beside your other `-f` files.
5. Copy the record to a second place, for example the NAS, outside the database backups.

In `family_alpha`, add `--database <exact name>` to `erase` and `reconcile`.

## Erase

1. A parent opens the journal and taps **Export journal**. Keep that file if you may want the data later.
2. Bring the file to the Mac. Nothing may be saved in the journal after the export, or the command refuses it.
3. Find the journal's id: `butler run --rm -T migrate python -m app.care_provisioning --environment <env> list`, with `--database` in `family_alpha`.
4. Run:

   ```sh
   erasure erase --journal-id <id> --confirm <id> < butler-care-journal-<id>.json
   ```

5. Copy the record to its second place again.
6. Delete the exported file from the Mac if it should not stay there.
7. Delete the older backups when you are ready. On the Mac they go by themselves as new ones are made. **On the NAS nothing is deleted by itself.**

## After restoring a backup

**Keep everything except the database stopped from before the restore until the last step.** A restored backup also brings back signed-in sessions, reminders and unfinished work. Restore into a separate database, as in [Backup and recovery](BACKUP_RESTORE.md).

1. Stop everything, then start only the database:

   ```sh
   butler --profile '*' stop
   butler start postgres
   ```

   Do not use `up` before step 7. A stopped container also stays stopped when the Mac restarts.
2. Restore the backup and apply the migrations.
3. Put the **newest** copy of the record in its folder.
4. `erasure check`. If it refuses, use the table below, then run `erasure check` again until it says that no erased journal is in the database.
5. End every restored session: [Restored sessions](RESTORED_SESSION_QUARANTINE.md), one batch after another until none is left.
   **This command and the one for unfinished actions accept `development` and `test` only.** For the family installation these steps have no approved command yet: stop here and do not open Butler.
6. Finish the other recovery checks that apply: [unfinished actions](RESTORED_EXECUTION_QUARANTINE.md), [reminders and routines](TASK_REMINDERS.md#family-installation-spec-128), and the rest of [Backup and recovery](BACKUP_RESTORE.md).
7. Only now start Butler with the guard file, then the reminder and routine services.

| The check says | Do |
|---|---|
| Erased journals are back | `erasure reconcile` |
| The record is missing or unreadable, or damaged | Copy the newest one from its second place |
| The record is an old copy | Same |
| The database's own list is not complete, or damaged | `erasure reconcile` |

Never create a new, empty record to get past the check.

## If the API does not start

`butler logs api` gives the reason. The API makes the same check at each of its starts, also when the Mac restarts and Docker starts Butler by itself.

**Stop Butler before you repair anything**, also before `erasure reconcile`: `butler --profile '*' stop`. A refused API stays closed only while its container keeps running. If the container or the Mac restarts after the repair, the check passes and Butler opens, even when other recovery steps are not done. A container you stopped stays stopped.

If an erased journal is back, the database is a restored one: follow the steps above from step 1, without restoring again.
