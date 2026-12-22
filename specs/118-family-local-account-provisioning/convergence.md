# Convergence: spec 118

Written after the implementation. Nothing here is an acceptance or a gate decision. PostgreSQL, browser, container and Compose tests were **not run** where this was authored (no PostgreSQL, Docker or browser here). Base and expected head `c21c115cb0e4bf0910a7507f671f8a05559f18ea`, branch `codex/family-local-provisioning`. Spec, plan and tasks were written together with the code and checked against each other: every guard 1-5 and every "does not change" item in `spec.md` has a task (T1-T2) and a test (T3-T4); the plan's changes 1-5 equal tasks T1-T5.

## Implemented

- `app.manage` accepts `--environment family_alpha` besides `development` and `test`; `staging`, `production` and anything else stay refused by the parser.
- For `family_alpha` only: `--database` must equal the configured database; `create-user` and `grant-scope` accept only `household_shared` and `technical_admin` (and `create-user` needs one); the connection must be PostgreSQL, reach the named database and be the owner of `public.users` and not `butler_runtime`, checked before the password prompt and again in the action transaction.
- `--database` on development/test is an argument error; otherwise their path is unchanged.
- Existing audited functions (`provision`, `replace_password`, `set_active`, `set_scope`) are untouched; audit rows carry `family_alpha`.
- `docs/LOCAL_FOLDER_PILOT.md`: subsection "Local accounts on the family installation (spec 118)".
- No migration, grant, role, route, UI, setting, dependency or workflow change.

## Tested

| Level | What | Result |
|---|---|---|
| In-process (SQLite) | `backend/tests/test_manage_family.py`, 19 tests: staging/production/unknown refused, environment mismatch, missing/different/empty database, scope allow-list at create and grant, non-PostgreSQL refused before any prompt and with no row, `--database` refused on test, development/test provisioning and audit unchanged, interactive-terminal-only password and mismatch | passed locally |
| Lint/policy | `ruff check`, `ruff format --check`, `scripts/check_repository.py`, `scripts/test_ci_scope.py` | passed locally |
| Backend unit suite | `uv run --locked pytest -m 'not integration' --allow-unix-socket` (part of `make check`) | 3613 passed, 51 failed, 652 errors, all in `test_recovery_set_*`, `test_recovery_staging.py` and one `test_calendar_fetch.py` test. The two I inspected fail on macOS process-environment differences (extra `__CF_USER_TEXT_ENCODING`/`LC_CTYPE` variables) and none of these files references `manage`; I did **not** run them on the base commit, so "pre-existing" is an inference, not a measurement. `make check` therefore did **not** finish green here. |
| Disposable PostgreSQL | `backend/tests/integration/test_manage_family_postgres.py`, 13 tests (provisioning and sign-in on the runtime role, audit content and environment, duplicate slug, recovery/role changes/session revocation/disable-enable, runtime role refused, a disposable privileged non-owner login role refused, wrong/unreachable database, scope allow-list, staging/production, dev/test unchanged) | **not run** (module skipped without `BUTLER_RUN_DB_TESTS=1`; the skip was observed) |
| Browser, Compose, host | none | not run; none were added |

## Remains

- Run the PostgreSQL module in hosted CI (collected by the existing `pytest -m integration` job; no workflow change was needed). Until then the owner-check SQL, the `family_alpha` audit insert and the non-owner-role case are unverified against a real server.
- Run the full backend suite on a Linux runner to confirm the recovery/calendar failures are environmental.
- Open questions 1-5 in `spec.md` are unanswered by the owner.
- Actual provisioning on a family installation, `folder_authority activate` and real filing are separate steps and not done.
- Status records, the master, register and generated views are updated in the A6 step.
