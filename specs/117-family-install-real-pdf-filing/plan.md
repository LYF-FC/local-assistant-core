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

## Checks against the contract

Spec table rows 1-16 each map to a task below; the rows that are "unchanged" are covered by existing suites, which are rerun (see convergence).
