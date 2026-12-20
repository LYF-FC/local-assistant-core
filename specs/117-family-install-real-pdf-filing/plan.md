# Plan: spec 117

## Approach

One new closed environment value, one small predicate module, and each existing guard replaced by (or ANDed with) that predicate. No logic of the Spec 081/114 filing, consent, lock, evidence or authority code is edited. No migration, grant or frontend change.

## Changes (in order)

1. `backend/app/config.py`: `env` literal adds `family_alpha`.
2. `backend/app/family_profile.py` (new): `FAMILY_ENV`, `is_family()`, `folder_environment_ok()` (rules in spec.md, "The folder profile"). Reads only settings; the mode is compared as the raw string `family_alpha` so the module has no import of `filing` (no cycle).
3. `backend/app/main.py`: the restricted-role rule covers `family_alpha`; the staging/production refusal stays.
4. `backend/app/filing.py`: `folder_advertised` uses the predicate; `folder_refusal` refuses first with `filing.folder_environment_closed`; `request` refuses a synthetic destination on `family_alpha` with `filing.destination_closed`; `consent_authorizes` requires the predicate and, on `family_alpha`, a consent digest.
5. `backend/app/folder_destination.py`: `guard_environment` and `acceptable_original` use the predicate.
6. `backend/app/filing_worker.py`: `main` accepts `family_alpha` with `butler_runtime` and only the folder destination; the `butler_test` prefix rule is unchanged for `test`.
7. `backend/app/runtime_role.py`: `main` accepts `family_alpha`; the SQL and the `test` prefix rule are unchanged.
8. `infra/core/local-folder-pilot.override.yml`: init and authority services pass the mode and list; header and `docs/LOCAL_FOLDER_PILOT.md` describe the family profile, the exact env file keys, and the services that must not be combined.
9. Tests (in-process, SQLite): `backend/tests/test_family_profile.py` (see tasks). PostgreSQL evidence (written, not run here): `backend/tests/integration/test_family_profile_postgres.py` in the fresh-database `ws` fixture, restricted role.
10. Convergence record.

## Design decisions

- **Predicate in one place, enforced at four independent sites** (advertise, request, claim/publish, destination guard) plus worker and role startup. A wrong value at any one site cannot cause a write because each site that touches the disk checks again.
- **Raw mode string, not `filing.folder_mode()`** in the predicate, so `family_alpha` env with `pilot`, empty, padded or unknown mode is closed (the Spec 114 parser tolerates whitespace around `pilot`; the family profile does not need that tolerance).
- **Empty list required** on `family_alpha`, so the only authority is the per-request consent.
- **Role and test-prefix**: `family_alpha` is never treated as `test`, so it never gets the SQLite epoch fallback and does not need a `butler_test` database name; the safety it loses (disposable-name check) is replaced by the explicit root id, mode and the database authority activation.
- **Zero migration** because the audit `environment` column is free text.

## Risks

- A family operator who sets `BUTLER_ENV=family_alpha` but forgets the mode sees no folder; documented, and the failure is closed.
- Unrelated features are closed on this value; a future need to enable one must be a separate decision.
- The API start-up does not refuse a `family_alpha` install that is not folder-configured; it just exposes nothing new (kept so the same image can start for the pre-activation steps, such as the init command).

## Disposable browser harness (follow-up task `t_11a413c6`)

Written after the spec section of the same name and before the files it describes.

Files, all test-only: `scripts/family-alpha-browser/{run.sh, Dockerfile, network.override.yml, check_stack.py, seed.py, verify_report.py}` and `frontend/family-alpha/{playwright.config.ts, family-filing.spec.ts}`. The browser files sit outside `frontend/e2e` so the default e2e run and `test-ci-browser.sh` never pick them up; `tsc -b` only covers `frontend/src`.

Decisions:

- **Reuse, don't invent.** UI steps are those of the recorded, passing Spec 114 case; the compose files are the repository's; recording uses `recording.config.ts`, `recording-env.sh` and `recording.py docker-args`. The recorded harness lives outside the repository, is pinned to Spec 114's head and `BUTLER_ENV=test`, and runs host Chromium, so it cannot show this profile or use a Node 26 image.
- **Browser in a container, stack on the host loopback.** The container resolves `localhost` to `host.docker.internal` (`--host-resolver-rules`), so the page origin stays `https://localhost:29788`, which the API and the certificate require. This works on Docker Desktop for macOS; a Linux engine would need the stack's ports reachable from the container and is not supported here.
- **CA pinned, not installed.** `--ignore-certificate-errors-spki-list` with this run's CA and leaf public keys; verification stays on.
- **Whole stack is `family_alpha`.** `check_stack.py config` refuses any other environment value, a prelisted hash, a non-runtime role, a forbidden service or an API-side folder mount before anything starts.
- **Seed through the privileged `migrate` container.** `app.manage.provision` has no environment guard, so no development/test value is needed.
- **Init workaround (first delivery; removed by `t_4e7b0ad4`).** The one-off `filing_folder_init` container used to get `-e BUTLER_FILING_FOLDER_ROOT_ID=<random non-nil uuid>`. Now the harness runs the supported service unchanged.

## Follow-up `t_4e7b0ad4`: plan

- `family_profile.folder_init_environment_ok()`: development/test true; `family_alpha` true only for mode `family_alpha` and an empty list; else false. `initialize()` calls it instead of `guard_environment()`. `FolderDestination`, API, worker and authority keep `folder_environment_ok()` (real non-nil root id).
- Tests in `backend/tests/test_family_profile.py`: init predicate truth table (root id irrelevant); marking works with root id absent, empty or nil; still refuses a non-empty or missing directory, wrong/empty/mixed-case mode, a listed hash, staging, production, and writes nothing when refused; a marked root is still unusable at runtime (guard refuses) with absent, empty, nil or malformed id, opens with the real id and is not recognised under another well-formed id; the CLI `init` exits 2 when closed.
- `run.sh`: required `--pdf`, measured hash and size, no built-in path; nil placeholder; supported init service; no workaround.
- No Compose, migration, grant or frontend `src` change. Hosted CI is still not wired (see above): this harness needs Docker Desktop, a bind mount and a caller-supplied PDF.
- **Not wired into `scripts/test-containers.sh`.** That script is `BUTLER_ENV=test` throughout and its browser phases run on the hosted Linux runner; a `family_alpha` phase with a bind mount and a browser container could not be tried here, and an untried phase could break hosted CI. Left as an open question in the spec.
- **Checks outside the browser.** Host `shasum` and `cmp`, an audit-row check through `psql`, and `verify_report.py` (exactly one test, no skip or retry, video and trace on disk).

## Checks against the contract

Spec table rows 1-16 each map to a task below; the rows that are "unchanged" are covered by existing suites, which are rerun (see convergence).
