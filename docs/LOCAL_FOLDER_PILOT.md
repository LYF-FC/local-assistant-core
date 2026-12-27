# Local-folder filing pilot (spec 081)

Synthetic data only; development and test environments only; never a real invoice, a private folder or a
cloud-synced directory. This document describes how the pilot behaves and how to operate it. The contract is
`specs/081-mvp01-local-folder-pilot/`; the crash-recovery design and its decision tables are in `design.md` there.
Nothing here is a verification or an acceptance: those are separate, later facts.

## What it does

One approved plan can be filed as **one real file**: an exact copy of the saved synthetic PDF original, written
below `invoices/` in one dedicated folder. The owner asks for it with a separate request that names the
destination (`destination: local_folder`, `acknowledge_local_folder`). Plan approval and the older simulated
destination never write a file, and a request made for the simulated destination can never be turned into one.

## Setup (fresh disposable project only)

Run these from the repository root, in one terminal, in order. The project name
`local-assistant-core-folder-pilot` is for this pilot only. These commands are an operating guide; writing them here is
not evidence that they were run.

Compose interpolates the whole file set before it runs any one service. The host path, a root id and the allowlist must
therefore all be set **before** `filing_folder_init`, which is what prints the real root id. The bootstrap uses the
all-zero UUID as a temporary value for the two setup commands. Replace it before starting the API or any worker.

### 1. Isolated project, empty folder, private env file

Check that nothing of this project exists yet (both commands must list nothing). Only one stack can hold the fixed
subnet `172.29.243.0/28`; stop any other one yourself, without `-v`.

```bash
docker ps -a --filter label=com.docker.compose.project=local-assistant-core-folder-pilot
docker volume ls --filter label=com.docker.compose.project=local-assistant-core-folder-pilot
```

Shell variables override the env file, so clear any inherited ones. Set `PILOT_DIR` to the absolute path of a new
directory outside the repository that is not synced (no iCloud, Dropbox or similar). Create it yourself: the Compose
binds use `create_host_path: false` and refuse a path that does not exist. Create it with mode 0700. On Docker Desktop for Mac, prepare the container-visible owner in step 2 so the Mac account can still open the test copy from Finder.

```bash
for v in $(env | sed -n 's/^\(BUTLER_[A-Z0-9_]*\)=.*/\1/p'); do unset "$v"; done
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME

PILOT_DIR=/absolute/unsynced/path/butler-folder-pilot   # edit this
mkdir -m 700 "$PILOT_DIR"
```

Write the env file (`.local/` is git-ignored; an existing file is not overwritten). The allowlist below is the
`invoice-pdf.eml` attachment from the fixture table; add others, comma separated, only if a test needs them.

```bash
(
  umask 077; set -C; mkdir -p .local/folder-pilot
  cat > .local/folder-pilot/pilot.env <<EOF
BUTLER_ENV=test
BUTLER_POSTGRES_DB=butler_test_folder_pilot
BUTLER_POSTGRES_USER=butler
BUTLER_POSTGRES_PASSWORD=$(openssl rand -hex 32)
BUTLER_RUNTIME_PASSWORD=$(openssl rand -hex 32)
BUTLER_HTTP_PORT=18091
BUTLER_HTTPS_PORT=18454
BUTLER_AUTH_ORIGIN=https://localhost:18454
BUTLER_SPEECH_ENABLED=false
BUTLER_FILING_FOLDER_HOST_PATH=$PILOT_DIR
BUTLER_FILING_FOLDER_ALLOWED_SHA256=cf9ad7407a96fdcc274ad537bf437237d8ab72ae90a67cc29f2a08065508f412
BUTLER_FILING_FOLDER_ROOT_ID=00000000-0000-0000-0000-000000000000
EOF
)

pilot() {
  docker compose --env-file .local/folder-pilot/pilot.env -p local-assistant-core-folder-pilot \
    -f infra/core/compose.yml -f infra/core/answers-synthetic.override.yml \
    -f infra/core/mvp01-owner.override.yml -f infra/core/pdf-ingestion.override.yml \
    -f infra/core/local-folder-pilot.override.yml "$@"
}
```

### 2. Mark the folder, then stop

```bash
pilot run --rm --no-deps --build --user 0:0 --cap-add CHOWN --entrypoint sh filing_folder_init \
  -c 'chown 10001:10001 /var/lib/butler-filing-folder'
pilot run --rm --no-deps filing_folder_init
```

It marks the empty directory as the pilot root and prints `{"root_id": "..."}` once. Only an empty directory is
accepted. On a dedicated family installation (`BUTLER_ENV=family_alpha`) this command needs
`BUTLER_FILING_FOLDER_MODE=family_alpha` and an empty `BUTLER_FILING_FOLDER_ALLOWED_SHA256`, but not the real root id,
which it generates; the API, the worker and the authority stay closed until that real id is in the env file. **Stop here.** Do not run `up`, start the API or a worker, or activate while the temporary value is in place. Edit `.local/folder-pilot/pilot.env` and replace the all-zero
`BUTLER_FILING_FOLDER_ROOT_ID` with the printed id. Continue only when this prints `ready`:

```bash
! grep -q 00000000-0000-0000-0000-000000000000 .local/folder-pilot/pilot.env && pilot config --quiet && echo ready
```

If init failed or the id was lost, do not reuse the directory: start again with a new empty one and a new env file.

### 3. Build and start without the folder worker

```bash
pilot build
# Only for the one-screen prototype (below):
#   pilot build --build-arg VITE_BUTLER_INVOICE_PROTOTYPE=1 web
pilot up -d --wait --wait-timeout 300 api web caddy filing_worker pdf_worker synthetic_answer_model
```

### 4. Users, activation, folder worker

Create a synthetic owner and a separate synthetic technical admin (each command asks for a throwaway password):

```bash
pilot run --rm migrate python -m app.manage --environment test create-user \
  --slug folder-pilot-owner --display-name 'Synthetic folder owner' --scope household_shared
pilot run --rm migrate python -m app.manage --environment test create-user \
  --slug folder-pilot-operator --display-name 'Synthetic folder operator' --scope technical_admin
OPERATOR=$(pilot exec -T postgres psql -U butler -d butler_test_folder_pilot -Atc \
  "SELECT id FROM users WHERE slug='folder-pilot-operator'")
```

Release writes, naming the database and that active technical-admin user id as the audit reference, then start the
folder worker. Until activation no folder request is accepted and nothing is written.

```bash
pilot run --rm filing_folder_authority python -m app.folder_authority activate \
  --database butler_test_folder_pilot --operator "$OPERATOR" --decision activate_folder_writes
pilot up -d filing_folder_worker
```

Sign in at `https://localhost:18454/` as `folder-pilot-owner`. The development certificate authority is this project's
own; export the public certificate with
`pilot cp caddy:/data/caddy/pki/authorities/local/root.crt .local/folder-pilot/root.crt` and decide yourself whether to
trust it.

An empty or different directory (for example a failed mount) has no marker and is never written. The API never mounts
the folder; only the init, authority and worker services do. The filing panel offers the pilot folder only when the API
has a root id and an allowlist; that offer is configuration only, and every request and write is still checked.

### 5. Stop this project

Withdraw writes first, then stop. Neither command removes volumes or the pilot folder.

```bash
pilot run --rm filing_folder_authority python -m app.folder_authority revoke \
  --database butler_test_folder_pilot --operator "$OPERATOR" --decision revoke_folder_writes
pilot down
```

## Published synthetic fixture PDFs (allowlist candidates)

SHA-256 of the PDF attachments of the repository's synthetic fixtures (`scripts/mvp01-owner-fixtures/`), computed from
the attachments; the stored original of an imported document is the attachment itself. Choose the ones a test needs:

| Fixture | Attachment | Size | SHA-256 |
|---|---|---|---|
| `invoice-pdf.eml` | `invoice-MVP01-2026-003.pdf` | 813 | `cf9ad7407a96fdcc274ad537bf437237d8ab72ae90a67cc29f2a08065508f412` |
| `invoice-pdf-offline.eml` | `invoice-MVP01-2026-005.pdf` | 812 | `f533d64f5346aa38fbc05e0e261f38372342539328699bec2258ff48de92eefc` |
| `invoice-scan.eml` | `scan-MVP01-2026-004.pdf` | 15955 | `fe045a9680bcf21a46d3fed64f5cea95d399c21112c22f89194a14c3e6bb735d` |

## Family-alpha mode (spec 114): an exact reviewed PDF without a listed hash

Default **off**. `BUTLER_FILING_FOLDER_MODE` is empty or `pilot` (everything above, unchanged) or `family_alpha`. Any other
value (a typo, `true`, a different case) is ambiguous: the folder is not offered, no folder request is taken and queued
folder work is withdrawn before any write. It is still development and test only, on the same dedicated marked root, with
synthetic documents only. Setting it needs migration `0054_filing_alpha_consent`, which the owner approved on 18 December 2026
(`DECISIONS.md`, `specs/114-family-alpha-filing-without-prelisted-hashes/spec.md`). The approval covers the migration only: it
does not activate the mode, a private deployment or acceptance, and nothing here activates it.

In `family_alpha` mode a request may carry a separate, one-time consent next to the two acknowledgements:

```json
{"alpha_consent": {"acknowledge_exact_pdf": true, "source_sha256": "<64 hex>", "source_byte_size": 204800,
                    "relative_path": "<the approved plan's path>", "folder_root_id": "<the activated root's id>"}}
```

Together with the exact document revision and approved plan revision the request already names, the session's owner and
scope, it binds one reviewed PDF revision, its original bytes and digest, one plan and path and one root. Every value
must equal the current record (`filing.consent_mismatch`, 409, otherwise); without it an unlisted hash is refused
(`filing.alpha_consent_required`), and in `pilot` mode the consent is refused (`filing.alpha_not_enabled`). The request
stores a digest of the consent. The worker recomputes it at the claim and again at the publication, under the same locks
as every other check, together with the digest and size of the stored bytes.

- A request made without a consent stays a pilot request: it needs its hash on the allowlist in either mode, so a mode
  change never widens queued work. A queued alpha request is withdrawn (`plan_changed`) when the mode goes back to
  `pilot` or becomes ambiguous, even if its hash is later listed.
- Revocation, a later activation and a database restore behave as before: a request is bound to the activation current
  when it was made and is never revived (`authority_expired`). Asking again needs a re-approved plan and a new consent.
- The bounds are unchanged: 8 MiB, 64 MiB retained per owner, 12 digital pages. No overwrite, no adoption of a foreign
  identical file. Forgetting the source scrubs the stored consent digest and keeps the filed copy.
- To switch the mode off, set it back to `pilot` (or empty) and restart the API and the folder worker.

### Filing the unchanged original of a copy-restricted PDF (spec 119)

A PDF that opens without a password but forbids copying is reported as `encrypted`: Butler extracts no text from it and
cannot review it as an invoice. In the family-alpha mode its owner may still file its **unchanged original** with one
explicit action, "File original" (`POST /api/v1/filing/request-original`). It needs migration
`0055_filing_opaque_original` (the owner approved it for this branch; applying it to a database is a separate rollout step).

- Only the status `encrypted` qualifies, only for an active, unreviewed document of the caller, only in the same marked
  root. No text, page or metadata is read; nothing is converted, decrypted or changed, so the copy keeps every restriction.
- The destination is derived, never typed: `invoices/originals/<document id>.pdf`. A different file at that name is a
  collision and is never overwritten or adopted.
- The consent is the same one-time envelope as above under another sealed purpose (`family-alpha-opaque-v1`,
  `opaque-original`): owner, scope, document, exact revision, request revision, SHA-256, size, path and root, plus the
  activation epoch. An invoice consent and an original consent never authorize each other.
- A request that ended (`cancelled`, `failed`, `authority_expired`) is never revived by a restore, rollback or a new
  activation; while authority is current the owner makes a **fresh** request (next request revision, at most three per
  document revision). A request that is pending, unknown or filed is replayed, never duplicated.
- Forgetting the document scrubs the request and keeps the filed copy. The migration's downgrade refuses while any such
  request exists.
- A disposable real-browser case exercises the whole action on a throwaway family stack with synthetic data only:
  `bash scripts/original-filing-browser/run.sh --destination <new empty unsynced directory outside the repository>`. It
  generates the synthetic restricted PDF, marks and activates the folder, presses the real "File original" button, lets the
  real folder worker file it, compares the copy on the host, stops and starts the whole stack and checks the receipt again.
  It needs Docker Desktop and cannot share a machine with the Spec 117 harness at the same moment. It is not a hosted-CI
  step; its result is whatever its own output and run folder show.

### One dedicated family installation (spec 117): `BUTLER_ENV=family_alpha`

Source engineering only; nothing here deploys, activates or accepts anything. Real filing for the one family installation
runs under its own closed environment value, not as `development` or `test`. Every key below must be set, otherwise the
folder is closed (not advertised, no request taken, no claim or publication, the init and authority commands refuse):

- `BUTLER_ENV=family_alpha` (for every service of the stack, including `role_setup`, `migrate` and the authority command);
- `BUTLER_FILING_FOLDER_MODE=family_alpha` (exactly this text; `pilot`, empty and any other value close it);
- `BUTLER_FILING_FOLDER_ROOT_ID` is the id printed once by `filing_folder_init` for the one marked, dedicated root;
- `BUTLER_FILING_FOLDER_ALLOWED_SHA256` empty (a family installation has no fixture list);
- the API and the filing worker run as `butler_runtime`; the worker runs `--destination folder` only. Memory and durable
  destinations are refused there, a `synthetic` filing request is refused (`filing.destination_closed`), and
  `mvp01-owner.override.yml` (the synthetic ledger worker) is not part of this stack;
- the usual separate database step still applies: `folder_authority activate` with a technical-admin operator, per root
  and epoch. A restored or older database is not activated and never revives older requests.

Staging and production stay refused: the API will not start under them. All other development/test-only features
(calendar, reminders, notifications, routines, the generic worker, work adapters, the archive, restore commands) stay
closed on `family_alpha`. The databases of this environment have no `butler_test` name rule: use a dedicated database.

#### Local accounts on the family installation (spec 118)

`app.manage` accepts `--environment family_alpha` (and still refuses staging and production). There is no public
bootstrap, default password or invitation endpoint. Run it only in a terminal on the host, through the privileged
migration container (the one that owns the `users` table, never `butler_runtime`):

```bash
compose run --rm migrate python -m app.manage --environment family_alpha --database <dedicated database> \
  create-user --slug <operator> --display-name '<name>' --scope technical_admin
compose run --rm migrate python -m app.manage --environment family_alpha --database <dedicated database> \
  create-user --slug <owner> --display-name '<name>' --scope household_shared
```

The command asks for the password twice without echo and needs an interactive terminal (no password argument). It refuses
unless `--database` equals the configured database name, the connection reaches that database and its role owns
`public.users`. It accepts only the scopes `household_shared`, `technical_admin` and `parents_child` on `create-user`
and `grant-scope`.
`set-password` (recovery; ends all of the user's sessions), `disable-user`, `enable-user`, `grant-scope` and `revoke-scope`
work as in development and write the same `admin.*` audit events, now with environment `family_alpha`.

#### Childcare journal operator command (spec 121)

`parents_child` gives a parent no access by itself: the parent must also be an active member of a journal, and only the
operator command can create journals and memberships (there is no web route for it). It has the same guards as
`app.manage` and the same terminal and container rules; it asks for no password.

```bash
compose run --rm migrate python -m app.care_provisioning --environment family_alpha --database <dedicated database> \
  create-journal --timezone Europe/Paris
compose run --rm migrate python -m app.care_provisioning --environment family_alpha --database <dedicated database> \
  add-member --journal-id <journal id printed above> --slug <parent account>
compose run --rm migrate python -m app.care_provisioning --environment family_alpha --database <dedicated database> \
  revoke-member --journal-id <journal id> --slug <parent account>
compose run --rm migrate python -m app.care_provisioning --environment family_alpha --database <dedicated database> list
```

It refuses unless `--environment` equals the configured environment, `--database` equals the configured database, the
connection reaches that database and its role owns `public.users` (the runtime role and any other login are refused,
before anything is read or written). `add-member` needs an active account that holds `parents_child` and refuses a
second membership, even after one ended; `revoke-member` ends the membership under the same per-journal lock a
confirmation takes. `list` shows journals, timezones and members by account name, never entry content. Each change
writes an `admin.care_*` audit event with ids only. Outside `family_alpha`, use `--environment development` or `test`
and no `--database`. This procedure was only exercised on disposable databases; whether, when and by whom it is used on
the family installation is the owner's decision (spec 121, Q6). The journal tables exist only after the owner approves
migration `0057`.

## Guarantees and limits

- The exact original bytes of the reviewed source revision are written, only if they are a PDF of at most 8 MiB (128 KiB before spec 112)
  whose SHA-256 is on the allowlist, or (family-alpha mode only) the request carries its own matching consent.
  Anything else is refused at request time and again at claim time.
- A name is created by `link(2)` from an evidence file (`.evidence/<proof>`), never by replace. A taken name is a
  `collision` and is never overwritten. Identical bytes under the name are **not** adopted.
- Filed is reported only when the exact approved pathname is the same file as the intact evidence, with the exact
  bytes. A moved, deleted, replaced, unsafe or unreadable export or proof leaves the filing unknown
  (`ownership_unproven`) and preserves whatever is on disk.
- The proof is chosen with the first claim and committed before any disk effect. A publication marker is synced before
  the link is attempted; once it exists nothing is written again automatically. A retry happens only when
  non-publication is proven (no marker; evidence confirmed missing or a complete, never-linked copy). A process killed
  between marker and link therefore leaves the filing unknown although nothing was written. Proofs are never removed;
  a partial scratch file from a killed attempt also stays.
- The disk effect runs inside the database transaction that holds the owner, source, review and filing locks, so
  forgetting or revoking waits for it and one that committed first means nothing is written. The root also has an
  exclusive `flock` (5 second bound) for other writers of the folder.
- Forgetting the document scrubs the records and cannot recall the copy. Deleting or editing a copy already recorded
  as filed never replays it.
- Evidence is process-level (SIGKILL). It is not a power-loss claim, it was observed on one Docker bind mount, and
  extended attributes are unsupported there (so they are not used). A person with write access to the folder is
  outside the threat model of this single-owner pilot.

## Write authority and restoring a database

Writes need one current activation, held twice: an append-only database row bound to the database as it
physically exists (cluster identifier, database and filing-table object ids, inserting transaction), and a file in
the pilot folder, outside every database backup. Each request is bound to the activation that was current when the
owner made it. A request whose activation is no longer current is never written, retried or revived.

**Supported restore: a logical `pg_dump` / `pg_restore` of the whole database**, into the same or a new database.
The restored database is closed by itself, with no step to remember: its activation row is not current, so the
worker writes nothing (also after restarts), the API accepts no folder request, and rows from a backup older than
migration 0040 carry no binding at all.

Procedure:

1. Stop `filing_folder_worker` and the API. Withdraw writes (recommended; required before any other kind of
   restore): `... python -m app.folder_authority revoke --database DB --operator UUID --decision revoke_folder_writes`.
   It removes the folder file first, so the folder side is withdrawn even if the database step fails.
2. Restore, apply migrations and runtime roles, and complete the other restore steps (`BACKUP_RESTORE.md`,
   including restored-session quarantine). Re-apply forgetting and revocations made after the backup: a restore
   brings back documents, plans and sign-ins, and the folder fence does not undo that.
3. Optionally resolve unknown filings by lookup: `... app.filing_worker --once --destination folder
   --reconcile-only`. An exact published copy is recorded as filed without writing. Proven non-publication ends the
   request (`authority_expired`) instead of retrying it.
4. Activate again only when new filing is wanted. Restored requests are then cancelled (`authority_expired`), never
   written. Each document that should still be filed needs its plan approved again and a new request.

**Not detected:** a physical rollback of the database (volume or filesystem snapshot, copied data directory,
virtual-machine snapshot), or rows rewritten out of band with guards disabled. Such a copy is indistinguishable from
the original if no activation or revocation happened after it was taken, and always if the pilot folder is rolled
back with it. The only protection is step 1 **before** such a restore, then a new activation afterwards. Do not use
those restore methods on a pilot whose writes were not withdrawn first.

As before, the worker also refuses to write while the folder holds proof names the database does not know. A new
activation does not release that quarantine: use a new disposable project and root.

## Commands

- `python -m app.folder_destination init --root DIR` marks an empty directory; `status` prints counts only.
- `python -m app.folder_authority status|activate|revoke`; changes need `--database`, `--operator`, `--decision`.
- `python -m app.filing_worker --once|--loop --destination folder [--reconcile-only]`.

## One-screen invoice review (synthetic prototype, off by default)

A disposable synthetic build can add a one-screen review beside the standard one. Build the web image with
`--build-arg VITE_BUTLER_INVOICE_PROTOTYPE=1`; without it the control does not exist. It uses the same invoice and
filing endpoints and adds no authority: **Save review and plan** saves the review and approves the shown plan and writes
no file; **File this PDF** is a separate, explicitly authorized folder request, offered only when the server advertises
a configured pilot folder. Its "sample background drafts" come from
no model: they replay the extracted candidates after a delay, appear only on fields not yet decided, and are discarded
when late for the source or review, not exactly one of that field's candidates, or no longer permitted (the access
recheck has its own deadline). Any other drafter needs its own grounding contract first. If a save fails and the saved
review has moved or cannot be read, saving and filing wait until the owner loads it or explicitly replaces it. It is a prototype for review, not an accepted flow.

### Owner walkthrough (disposable project, synthetic fixture only)

Prerequisite: the Setup above is complete and the fixture's SHA-256 is on the allowlist. This is an operating
guide, not a result: nothing here is verified or accepted, and owner acceptance of the prototype is still pending.

1. **Import twice.** Import the published `invoice-pdf.eml` (attachment `invoice-MVP01-2026-003.pdf`) once, then again.
   Use the standard review route; to try the one-screen route, use a web image built with the opt-in flag above. Both use
   the same endpoints and give the same result.
2. **Review real content.** Check the fields against the real original (and the OCR text, for a scan fixture). Leave any
   field you cannot confirm **Unknown**; do not fill it to proceed. In the one-screen build, sample background drafts are
   replayed extractor candidates, not inference from a model, and they never decide a field for you.
3. **Plan only.** Save the review and approve the plan. Check that the filing panel shows no request and that the
   folder contains no exported PDF. The initialized root already contains pilot metadata.
4. **Consent to the exact file.** Confirm the destination shown is the local folder and the filename matches the
   approved plan. Submit the separate filing request (**File this PDF** in the one-screen build).
5. **Confirm in Finder.** Open the one exported PDF under `invoices/` and compare it with the reviewed original.
   Its SHA-256 should match the fixture row above.
6. **Return to the receipt.** Reopen the same invoice from the duplicate import and check that Butler still shows
   the same filing and Finder still contains one export. The exact request control disappears once the receipt is
   known. Automated replay tests exercise the API path. If the receipt is Unknown or unavailable, leave the files in
   place and follow the safe next action shown. Withdraw writes and stop only the disposable project as in Setup step 5.

### Browser consent (family-alpha mode)

When the mode is `family_alpha` and the folder is configured, the filing panel adds a separate fieldset, "File this exact reviewed PDF (family alpha)", next to the pilot one. It shows the destination path and marked root, the reviewed source (name, revision, size, SHA-256) and the approved plan, has its own two checkboxes and sends the `alpha_consent` described above, built from that record. The pilot button never sends it. The page proves nothing about the server: every value is compared again under lock. The query answer carries `local_folder_alpha.root_id` only in this mode. Still synthetic, development/test only, and the browser wording is the engineer's, not the owner's. Migration `0054` is owner-approved; activation of the mode, a private deployment and acceptance are still pending.
