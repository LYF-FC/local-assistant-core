# Plan: spec 118

## Approach

Reuse `app.manage` as it is. Widen the accepted `--environment` set by exactly `family_alpha` and put every extra requirement behind `if family`, so the development/test command line and code path are unchanged. No new module, table, grant, migration, route, UI, setting or dependency.

## Changes (in order)

1. `backend/app/manage.py`:
   - `FAMILY_SCOPES = {household_shared, technical_admin}`;
   - `require_owner_connection(db, database)`: PostgreSQL only; `current_database()` and the configured name equal `--database`; `current_user` is the owner of `public.users` and is not `butler_runtime` (imports only the `ROLE` constant from `runtime_role`);
   - `--environment` choices add `family_alpha`; new `--database`;
   - `main`: after the existing environment match, for `family_alpha` check `--database`, the scope allow-list for `create-user`/`grant-scope`, then the owner check in a short session **before** the password prompt; repeat the owner check at the start of the action transaction; `--database` on development/test is an argument error.
2. `backend/tests/test_manage_family.py` (new, in-process).
3. `backend/tests/integration/test_manage_family_postgres.py` (new, disposable PostgreSQL, `ws` fresh database, a disposable login role for the non-owner case).
4. `docs/LOCAL_FOLDER_PILOT.md`: a short "Local accounts on the family installation" subsection.
5. Spec folder: `spec.md`, `plan.md`, `tasks.md`, `convergence.md`.

## Decisions and why

- Connection check, not a web login, is the operator control: the first operator cannot already exist, and the connection is already the trust boundary for migrations and `folder_authority activate`. Alternatives are an open question in `spec.md`.
- Owner check by `pg_class.relowner` of `public.users` against `current_user` is the same test the Spec 117 browser seed uses, so the two stay consistent. It is checked twice (before the prompt, and inside the transaction) to avoid prompting for a refused command and to keep the check on the transaction's own connection.
- The scope allow-list is applied on grant and create only, so a mistaken grant can still be undone by `revoke-scope`.
- No audit-schema change: the `environment` column is a free string, so `family_alpha` rows need nothing. The PostgreSQL test is the evidence.
- PostgreSQL test placement: it creates audit rows nobody can delete, so it runs only in a fresh `ws` database (never the shared migrated one). The disposable login role it creates is dropped (`DROP OWNED BY`, `DROP ROLE`) in `finally`, in the fresh database, before that database is dropped.
- CI: `backend/tests/integration/` is collected by the existing `pytest -m integration` job (module-level `pytestmark = pytest.mark.integration`), so no workflow or `scripts/test-containers.sh` edit is needed; this is not a browser test.

## Risks

- A disposable role must be created by a role with CREATEROLE; the hosted job connects as the fixed `postgres` superuser, as the other `fresh_database` tests assume.
- `DROP OWNED BY` inside the fresh database also revokes the probe's grants; the role itself is cluster-wide, so a crash between create and drop could leave a stale `butler_probe_*` role in a throwaway cluster (no data, no password kept).
