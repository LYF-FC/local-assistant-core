# Tasks: spec 117

Each task names the spec row it covers. `[x]` means the work was done; the test level is stated and in `convergence.md`.

- [x] T1 (row 1) `config.py`: add `family_alpha` to `Settings.env`.
- [x] T2 (rows 4, 5, 7, 8, 9) `family_profile.py` and its use in `filing.py`, `folder_destination.py`.
- [x] T3 (row 3) `main.py` restricted-role rule.
- [x] T4 (row 6) synthetic destination refused on `family_alpha`.
- [x] T5 (row 10) `filing_worker.main`: `family_alpha` folder-only, runtime role.
- [x] T6 (row 11) `runtime_role.main`.
- [x] T7 (row 13) Compose override and `docs/LOCAL_FOLDER_PILOT.md` (edited; `docker compose config` not run).
- [x] T8 (rows 1-12) In-process tests, `backend/tests/test_family_profile.py` (42 tests, passed locally):
  - predicate truth table (dev, test, family with each missing condition, staging, production);
  - `create_app` still refuses staging and production, requires `butler_runtime` on `development` and `family_alpha`;
  - full filing on `family_alpha` (unlisted synthetic PDF, byte equality, replay once);
  - negative: wrong or absent mode, empty or nil root id, non-empty list, wrong root, synthetic destination, stale consent, wrong owner, revoked/older epoch, mode switched after request;
  - worker `main` and `runtime_role.main` environment guards;
  - existing `test_filing_alpha.py` and other filing suites rerun unmodified.
- [x] T9 PostgreSQL case, **written only, NOT run** (no PostgreSQL here): `integration/test_family_profile_postgres.py`, fresh-database `ws` fixture, restricted role, `family_alpha` environment.
- [x] T11 (follow-up `t_11a413c6`) `scripts/family-alpha-browser/`: runner, Dockerfile, network override, `check_stack.py`, `seed.py`, `verify_report.py` written. **Not run** (no Docker here); Python files parse (`ast.parse`), `run.sh` was not syntax-checked (`bash -n` needed an approval that was not available).
- [x] T12 (follow-up) `frontend/family-alpha/`: Playwright config and one case. **Not run, not type-checked** (no browser, Node 22 here, `tsc` needed an approval that was not available).
- [x] T13 (follow-up) Spec, plan and this list amended before the files they describe were considered done; the finding on `filing_folder_init` recorded in spec.md.
- [ ] T14 (follow-up) Run on the Mini by A5/A1: `bash scripts/family-alpha-browser/run.sh --destination <fresh empty dir> --expect-head <sha>`. **Open.**
- [x] T15 (follow-up `t_4e7b0ad4`) Spec, plan and tasks written before the code: `folder_init_environment_ok`, `initialize()` uses it.
- [x] T16 (follow-up) Focused negative tests in `backend/tests/test_family_profile.py` (init predicate, empty-root marking, refusals, runtime still closed without the real id, CLI). Run in-process.
- [x] T17 (follow-up) `run.sh`: required `--pdf`, measured hash/size, no private path, workaround removed. **Not run** (no Docker here).
- [ ] T14 is still open: the Mini run now uses `--pdf <synthetic PDF>`.
- [x] T10 `make check` (backend step fails only on failures that predate this slice, see convergence), `make policy`, `make frontend`, convergence record.
