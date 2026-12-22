# Tasks: spec 118

`[x]` means the work was done; the test level is stated and in `convergence.md`.

- [x] T1 (guard 4) `manage.require_owner_connection`.
- [x] T2 (command, guards 1-3) `manage.main`: `family_alpha` choice, `--database`, scope allow-list, owner preflight before the prompt, owner check in the transaction.
- [x] T3 In-process tests `backend/tests/test_manage_family.py` (passed locally).
- [x] T4 PostgreSQL tests `backend/tests/integration/test_manage_family_postgres.py` (written; **not run**: no PostgreSQL here):
  - operator and owner provisioned on the table-owning connection and signed in through the runtime role; audit environment and content;
  - duplicate slug; recovery (`set-password`) and role changes with audit rows and session revocation; disable/enable;
  - runtime role refused; disposable privileged non-owner login role refused; wrong or unreachable database refused;
  - scope outside the allow-list, staging and production refused; development/test unchanged.
- [x] T5 `docs/LOCAL_FOLDER_PILOT.md` subsection.
- [x] T6 Cross-check spec.md, plan.md, tasks.md, code and tests (see convergence).
- [x] T7 Local checks: ruff, new unit tests, `make check` (see convergence for the exact result).
- [ ] T8 Hosted CI run of the PostgreSQL module: not possible here; happens on push by someone else.
