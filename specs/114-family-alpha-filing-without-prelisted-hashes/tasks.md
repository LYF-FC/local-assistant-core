# Tasks: spec 114

Each task names its evidence. Status is recorded in convergence.md, not here.

| # | Task | Evidence |
|---|---|---|
| T1 | `filing_folder_mode` setting, default `pilot` | `test_filing_alpha.py::test_mode_defaults_and_ambiguous_values` |
| T2 | `FilingExecution.folder_consent` and `ck_filing_consent` in `models.py` | in-process suite; PostgreSQL `alembic check` (not run here) |
| T3 | Migration `0054_filing_alpha_consent` (owner-approved) (column, CHECK, binding function, refusing downgrade) | `test_filing_alpha_postgres.py` (not run here); offline text test |
| T4 | `AlphaConsent`, `Request.alpha_consent`, `consent_digest`, `consent_authorizes`, `folder_mode` | unit tests |
| T5 | `request()`: alpha branch, fixed refusals, digest stored, replay compared, advertising | request tests |
| T6 | `folder_destination.acceptable_original(consented=)`; `filing_worker.folder_original` checks provenance at claim and publication | worker tests |
| T7 | `scrub_for_document` clears the digest | forgetting test |
| T8 | Synthetic generator: unlisted PDF above 128 KiB with the invoice on page 1 | `alpha_support.py`, used by both suites |
| T9 | Negative cases: no consent, wrong owner and scope, stale revisions, wrong digest, size, path, root, changed bytes, collision, unmarked root, mode change with old pending work (both directions), revoked and re-activated, replay, 8 MiB bound | `test_filing_alpha.py` |
| T10 | PostgreSQL: sealed column, runtime role, migration round trip, consented filing on the restricted role, refusals leave no row (all in `ws`) | `test_filing_alpha_postgres.py` (not run here) |
| T11 | Head references to 0054 and the 0052 and 0053 round-trip tests stepping down through it | `test_calendar_schema.py` (runs), PostgreSQL tests (not run here) |
| T12 | `local-folder-pilot.override.yml`, `docs/LOCAL_FOLDER_PILOT.md` | repository policy check |
| T13 | `make check`; convergence.md | command output |
| T14 | Query names the marked root only in `family_alpha` mode (`t_330116a8`) | `test_filing_alpha.py::test_only_the_alpha_mode_names_the_root_for_the_browser_consent` |
| T15 | `requestFiling` builds the consent from the record, plan and root; refuses an inexact plan; parser accepts only a lone UUID root with the folder capability | `filing-api.test.ts` |
| T16 | Separate consent fieldset in the filing panel; pilot request unchanged | `invoice-ux.spec.ts` (mocked API; not run here) |
| T17 | Docs for the browser step | `docs/LOCAL_FOLDER_PILOT.md` |
