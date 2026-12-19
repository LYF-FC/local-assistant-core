# Spec 117: real PDF filing for one dedicated family installation (`BUTLER_ENV=family_alpha`)

Follow-up to specs 081 (local-folder pilot), 112 (binary PDF upload) and 114 (family-alpha consent). Synthetic data only. No provider, model, connector, deployment or production access. This document claims no gate acceptance and no status change; the master, register and generated views are updated in the A6 step.

## Source of this contract

The slice brief is task `t_c6e61e1c` (base and expected head `74df659841a608bf00cf13ce63b0ac4c1704e7f1`, branch `codex/family-pdf-filing`). It comes from the slice planner and was released by standing delegation. It is called "the slice brief" here and is not an owner approval of anything beyond the owner direction it quotes: fix what is needed for real PDF filing in the private family alpha on the Mini, as source engineering and isolated synthetic validation only. The A2 environment inventory (comment on the task, scope document SHA-256 `c96c4f1aecf4ca26b270e2ca2e3ce9ff61c3bf9996648bb3831718505fef628e`) was read; the table below was re-derived from this tree with `grep`.

## Problem

Spec 114 made an unlisted reviewed PDF fileable, but every folder component still refuses any environment other than `development` and `test`, and the whole API refuses `staging` and `production` (`main.create_app`). A family installation can therefore only run the real folder filing by pretending to be `test`, which also switches on other development/test-only behaviour (synthetic destinations, the synthetic ledger, the test-only SQLite epoch fallback, the disposable-database prefix rule). The direction is to enable real filing for the one family install without making `development`/`test` an operational bypass and without enabling production or staging.

## Behaviour

### One new closed environment value

`BUTLER_ENV` gains exactly one value, `family_alpha` (`config.Settings.env`). `development` stays the default. `staging` and `production` stay refused by `create_app` and are accepted by no component below. Nothing is derived from a host name, request, header or role; the value is configuration only.

`family_alpha` is **not** a general production-like mode. It opens one thing: the Spec 114 family-alpha folder filing of an exact reviewed PDF into the one marked root. Every other `development`/`test`-only feature (calendar, notification, reminder, routine, generic worker, work-* adapters, archive, synthetic ledger, recovery/restore commands, `manage`) keeps its own guard, which this slice does not touch, so each of them is **closed** on `family_alpha`.

### The folder profile

`app/family_profile.py` (new, depends only on settings) answers `folder_environment_ok()`:

| Environment | Answer |
|---|---|
| `development`, `test` | true (unchanged Spec 081/114 behaviour) |
| `family_alpha` | true only when **all** hold: `BUTLER_FILING_FOLDER_MODE` is exactly `family_alpha` (the default `pilot`, empty and every other value close it); `BUTLER_FILING_FOLDER_ROOT_ID` is a canonical, non-nil UUID; `BUTLER_FILING_FOLDER_ALLOWED_SHA256` is empty |
| anything else | false |

On `family_alpha` the feature is therefore default off: the environment value alone changes nothing. It also needs the explicit mode, the explicit root id of an initialised marked root, and the existing database authority activation (`folder_authority activate` with a technical-admin operator), which Spec 081 still requires per root and epoch.

### Where each check lives (defense in depth)

| # | Site | Before | Now |
|---|---|---|---|
| 1 | `config.Settings.env` | four literals | five: adds `family_alpha` (default unchanged) |
| 2 | `main.create_app` refusal of `staging`/`production` | refused | **unchanged** |
| 3 | `main.create_app` restricted-role rule | `development` needs `butler_runtime` | `development` and `family_alpha` need `butler_runtime` |
| 4 | `filing.folder_advertised` | env in {dev, test} | `family_profile.folder_environment_ok()` |
| 5 | `filing.folder_refusal` (request) | no env check (the API could not start outside dev/test) | refuses `filing.folder_environment_closed` (422, denied audit) first when the profile does not hold |
| 6 | `filing.request` destination | `synthetic` or `local_folder` | on `family_alpha` a `synthetic` destination is refused `filing.destination_closed` (422, denied audit): no synthetic destination in family mode; dev/test unchanged |
| 7 | `filing.consent_authorizes` (claim and publication, via `filing_worker.folder_original`) | mode and digest | also `folder_environment_ok()`; on `family_alpha` a row without a consent digest is never authorised. Pending work is cancelled before any effect (`plan_changed`) as for a mode change |
| 8 | `folder_destination.acceptable_original` | mode or list | also `folder_environment_ok()`; no caller can bypass it |
| 9 | `folder_destination.guard_environment` (constructor, `init`, authority CLI) | dev/test only | `folder_environment_ok()` |
| 10 | `filing_worker.main` | dev/test and `butler_runtime`; `test` needs a `butler_test` database | dev/test/`family_alpha`; `family_alpha` additionally needs `butler_runtime` and `--destination folder` (memory and durable destinations refused); the `butler_test` rule remains for `test` only |
| 11 | `runtime_role.main` (provisioning) | dev/test only | also `family_alpha`; the SQL it issues is **identical** (no new grant, no wider privilege); the `butler_test` rule remains for `test` only |
| 12 | `folder_authority` | SQLite epoch fallback only when `env == "test"`; PostgreSQL epoch path environment-independent | **unchanged**; on `family_alpha` the epoch exists only on PostgreSQL (`butler_folder_epoch()`); the CLI reaches `FolderDestination()` and so row 9 |
| 13 | Compose `local-folder-pilot.override.yml` | pilot services | same services; init, authority and worker now also pass `BUTLER_FILING_FOLDER_MODE` and the (empty) list so row 9 sees the API's configuration; header and `docs/LOCAL_FOLDER_PILOT.md` state the family profile and that `mvp01-owner.override.yml` (synthetic ledger worker) is **not** combined with it |
| 14 | Local PDF upload, review and plan | no environment check | **unchanged**; they work under any value the API starts under and need the PDF worker socket (`pdf-ingestion.override.yml`) |
| 15 | All other `development`/`test`-only guards (A2 item 10, `document_archiving`, `synthetic_ledger`, `worker`, work-*, `manage`, restore commands) | closed outside dev/test | **unchanged, therefore closed on `family_alpha`** |
| 16 | Audit `environment` column | carries `settings.env` (`String(32)`, no CHECK in any migration) | carries `family_alpha`; **no migration** |

Rows 7, 8 and 9 are independent of row 4, so a mis-set advertisement can never cause a write.

### Everything Spec 114 guarantees stays

Separate consent object; exact source and plan revision, hash, size, path and root binding by the consent digest recomputed under lock at claim and publication; one-time use (`authorization_consumed_at`, one request per document and plan revision, replay returns the first result, a changed consent is a conflict); owner, scope and tenant denial; no overwrite; current authority and revocation (a request bound to an earlier activation epoch ends `authority_expired`; a restored older database is not activated and never revives older requests); audit before effect; the 8 MiB / 64 MiB / 12-page bounds. None of that logic is edited. This slice only changes which environment value reaches it, and narrows what `family_alpha` may do.

## Database change

**None.** No migration, grant, role, trigger or CHECK. `runtime_role.py` changes only its Python environment guard; the SQL is the same text. If a reviewer finds a migration is needed, that is a stop condition awaiting the owner's decision, not something this slice does. The audit `environment` column is a plain `String(32)` (`models.py`), with no CHECK in `backend/alembic`.

## Security

- The new value is closed by default: `family_alpha` without the explicit mode or root id, or with a list, opens nothing; unknown values still fail settings validation.
- `staging` and `production` still fail closed at API start; the filing worker, role setup and folder destination do not accept them.
- `development`/`test` behaviour is unchanged, including the `butler_test` rule for `test`. The family install is told not to use them.
- The family profile never reaches the synthetic destination, the synthetic ledger, the test-only SQLite epoch fallback or any other worker.
- No path, hash, name or byte is added to a response or audit event; the new refusals are fixed event names.

## Not in this slice

Deployment, the live database, the real filing root, connectors, any real document, generic staging/production enablement, automatic filing, a frontend change, recovery-set changes, wider limits.

## Clarifications

1. **Why a new value and not `development`.** `development` also enables the synthetic destinations and other dev-only features; the brief forbids a dev/test bypass. A distinct closed value lets every component ask "is this the family install and is it configured for filing" without widening the old ones.
2. **Allow-list must be empty on `family_alpha`.** The brief says no arbitrary adapters and scope to one intentional configuration; a pilot hash list is a fixture mechanism. A non-empty list closes the folder there rather than being silently honoured.
3. **Simulation fieldset.** The query answer has no flag telling the browser to hide the simulated destination. The server refusal (row 6) is the guard; hiding it is a frontend change outside the brief (open question 2).
4. **Spec number.** `117` avoids `116`, in use on `codex/alpha-cited-answers`; the planner may renumber.
5. **A1/A5 evidence.** Disposable PostgreSQL, the marked bind mount and the binary-upload Home flow need Docker and PostgreSQL, which this worktree lacks. `convergence.md` records what was and was not run.
6. **No browser test is added.** The browser path (upload, Home, review, consent) is Spec 112 and 114's and is unchanged; the new behaviour is server-side. There is therefore no `scripts/test-containers.sh` change.

## Open questions (not answered by the owner)

1. Whether the owner accepts that every other `development`/`test`-only feature is closed on the family install.
2. Whether the family install should hide the simulation fieldset in the filing panel (frontend, outside the brief).
3. The root path, host, database name and technical-admin operator for the Mini activation: not part of this slice.
4. Whether `family_alpha` may ever be used for more than the folder filing; nothing here allows it.
5. Whether the pilot allow-list should be retired (Spec 114 question 4).
6. Acceptance of the family alpha gate: only the owner, after A1 verifies.
