# Convergence: spec 117

Written after the implementation. It records what exists, what was tested at which level, and what remains. Nothing here is an acceptance or a gate decision. PostgreSQL, browser, container, Compose and Mini tests were **not run** where this was authored (no Docker, PostgreSQL or browser here). Base and expected head `74df659841a608bf00cf13ce63b0ac4c1704e7f1`, branch `codex/family-pdf-filing`. Specification, plan and tasks were written before the code and checked against each other (every spec row 1-16 has a task; rows 2, 12, 14, 15, 16 are "unchanged" rows covered by the existing suites, rerun below).

## Implemented

- `Settings.env` accepts `family_alpha` (default unchanged; unknown values still fail validation, tested).
- `app/family_profile.py`: `folder_environment_ok()` is true for `development`/`test`, and for `family_alpha` only when the mode is exactly `family_alpha`, the root id is a canonical non-nil UUID and the hash list is empty; false for everything else including `staging` and `production`.
- Predicate used at: advertisement (`filing.folder_advertised`), request (`filing.folder_refusal` first check, `filing.folder_environment_closed`), claim and publication (`filing.consent_authorizes`, which on the family environment also never authorises a row without a consent digest), the destination's byte acceptance (`acceptable_original`) and its constructor, init and authority CLI guard (`guard_environment`).
- `filing.request` refuses a `synthetic` destination on `family_alpha` (`filing.destination_closed`).
- `main.create_app`: `staging`/`production` still refused; `family_alpha` needs `butler_runtime` like `development`.
- `filing_worker.main`: accepts `family_alpha` with `butler_runtime` and `--destination folder` only; the `butler_test` rule still applies to `test` only.
- `runtime_role.main`: accepts `family_alpha`; the SQL is unchanged.
- `local-folder-pilot.override.yml`: init and authority services pass the mode and list; header text; `docs/LOCAL_FOLDER_PILOT.md` section for the family environment.
- No migration, grant, role, trigger or frontend change.

## Tested

| Level | What | Result |
|---|---|---|
| In-process (SQLite), `test_family_profile.py`, 42 tests | predicate truth table (14 rows); the API still refuses staging and production and needs `butler_runtime` on development and family; unknown env values rejected; an unlisted reviewed PDF filed byte for byte once with replay and `family_alpha` in the audit environment; listing names the root only while the profile holds; eight misconfigurations (wrong, empty or typo mode, absent or nil root id, a list, staging, production) each refused with a denial, no row, nothing on disk, and the destination refuses to construct; synthetic destination refused on family and still accepted on test; destination byte acceptance closed with the profile; queued work withdrawn before any write when the profile closes; a row without a consent never written on family; consent value mismatches, stale review revision, absent consent, another owner; revocation then re-activation never revives the older request while a re-approved plan with a new consent files; a foreign file at the name is never replaced; worker start-up refusals (staging, production, owner role, memory and durable destinations, `test` database rule kept) and a family start with a non-`butler_test` name; role provisioning (staging and production refused, family passes the environment guard, `test` prefix rule kept); other dev/test-only features closed on family (calendar, synthetic ledger, generic worker, archive) | passed locally |
| Existing filing suites, rerun unchanged | `test_filing_alpha.py` (55), `test_filing*.py`, `test_folder_destination.py` and the rest of the non-integration backend through `make check` | passed locally, see next row |
| Whole backend, non-integration | `make check` backend step: 3,363 passed, 51 failed, 652 errors | **fails locally for reasons that predate this change**: the same 51 failures and 652 errors that specs 112 and 114 recorded on this macOS host (`recovery_set*`, `recovery_staging*` use Linux-only `os.O_PATH`; one `test_calendar_fetch` environment assertion). None is in a file this slice touches; a clean-base run for comparison was not made. `make check` therefore stopped at the backend step, so the other steps were run separately |
| Lint, format | `ruff check` and `ruff format --check` (438 files, part of `make check`) | passed locally |
| Repository policy | `make policy` | passed locally |
| Frontend | `make frontend` (tests and build; no frontend file changed) | passed locally |
| PostgreSQL | `integration/test_family_profile_postgres.py` (8 cases, fresh-database `ws` fixture, restricted runtime role, family environment: unlisted PDF filed once with byte equality and replay, refusals leave no row, five closed profiles withdraw queued work and write nothing, revocation and an older epoch cannot publish, synthetic destination refused) | **written, not run** (8 skipped locally for lack of PostgreSQL). It reuses `ws`, so it creates no sealed row in the shared migrated database |
| Compose configuration | `docker compose config` of the family file set | **not run** (no Docker here) |
| Browser | none added | **none**: the new behaviour is server-side; the upload, Home, review and consent browser path is Spec 112's and 114's and unchanged; `scripts/test-containers.sh` is not changed. Real-stack browser filing on the Mini remains A1's evidence |
| Real stack, disposable bind mount, Mini | upload through Home to worker filing under `BUTLER_ENV=family_alpha` | **not run** |

## Not covered, and open risks

- **No PostgreSQL, Docker or bind-mount evidence.** The in-process tests borrow the SQLite epoch fallback by switching the environment value around it; on the real stack the epoch is decided by `butler_folder_epoch()` and the fallback is never used. That is what the disposable-database case must show.
- **Closed unrelated features.** Every other development/test-only feature is closed on `family_alpha`; the owner has not been asked (spec open question 1). A family install that expected, say, reminders or the document archive will not get them.
- **Allow-list must be empty** on the family environment; a leftover fixture list closes the folder (fails closed, but may surprise an operator).
- **The simulation fieldset** still renders in the filing panel for a family install; the server refuses it. No frontend change was made.
- **API start-up** does not refuse an unconfigured `family_alpha` install (so the init and role steps can run with the same image); it exposes nothing new until the mode, root id and database activation exist.
- **Spec number 117** is a guess to avoid `116` on another branch.
- **Owner questions unanswered**: spec.md, "Open questions". Nothing here activates a family install, picks the Mini root or accepts the gate.

## What remains

Master, register and generated views, and DECISIONS.md, are updated in the A6 step. A1 runs the real-stack synthetic validation (disposable PostgreSQL under the restricted role, dedicated marked bind mount, binary upload to filing, negative cases); A5 and the independent A4 may add cases. Nothing is published, merged or deployed from this worktree.
