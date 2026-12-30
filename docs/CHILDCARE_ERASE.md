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

1. Butler must be stopped during the restore.
2. Put the **newest** copy of the record in its folder.
3. Start Butler with the guard file. If the API does not start, look at `butler logs erasure_guard`.
4. After a repair, wait 15 seconds, then start again.

The guard is also asked when the Mac restarts and Docker starts Butler by itself. Until the guard says yes, Butler's API stays closed and Docker keeps trying.

| The guard says | Do |
|---|---|
| Erased journals are back | `erasure reconcile`, then start again |
| The record is missing or unreadable, or damaged | Copy the newest one from its second place |
| The record is an old copy | Same |

Never create a new, empty record to get past the guard.
