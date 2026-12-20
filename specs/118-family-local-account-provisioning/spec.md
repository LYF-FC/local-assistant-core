# Spec 118: supported local account provisioning for the dedicated family installation (`BUTLER_ENV=family_alpha`)

Follow-up to spec 117 (family environment), the Spec 060 installation documentation ("existing trusted local account provisioning") and the audited local administration in `backend/app/manage.py`. Synthetic data only. No deployment, production access, real invoice or merge. This document claims no gate acceptance and no status change.

## Source of this contract

The slice brief is task `t_3350180d` (base and expected head `c21c115cb0e4bf0910a7507f671f8a05559f18ea`, branch `codex/family-local-provisioning`). It comes from the slice planner and was released by standing delegation; it is called "the slice brief" here and is not an owner approval of anything beyond the owner direction it quotes. A1 reported main CI green and no running dedicated family installation.

## Problem

Spec 117 needs an authenticated owner and an explicitly granted technical-admin operator before the marked-root authority can be activated. `docs/INSTALLATION_SETUP.md` says to use "existing trusted local account provisioning", but `app.manage` accepts only `--environment development` and `test`, so on `family_alpha` there is no supported way to create those two accounts. The only existing path, `scripts/family-alpha-browser/seed.py`, is hard-limited to the disposable database `butler_family_s117`.

## Behaviour

### Command

`python -m app.manage --environment family_alpha --database <name> <action> ...` is accepted in addition to `development` and `test`. `staging`, `production` and any other value stay refused by the argument parser (exit status 2). The actions, their audit events and their effects (`create-user`, `set-password`, `disable-user`, `enable-user`, `grant-scope`, `revoke-scope`) are the existing functions, unchanged; the audit rows carry `environment = settings.env`, so they read `family_alpha`.

### Guards that apply only to `family_alpha`

| # | Guard | Where |
|---|---|---|
| 1 | The configured environment (`BUTLER_ENV`) must equal `--environment` (existing check, unchanged). | `main` |
| 2 | `--database` is required and must equal the configured `BUTLER_POSTGRES_DB` (the exact dedicated database identity, repeated as in `folder_authority`). On `development`/`test` the flag is refused, so accepted dev/test command lines are unchanged. | `main` |
| 3 | `create-user` and `grant-scope` accept only the scopes `household_shared` and `technical_admin`, and `create-user` needs at least one `--scope`. Other scopes are refused before any prompt or database write. `revoke-scope` is not restricted. | `main`, `FAMILY_SCOPES` |
| 4 | The connection must be PostgreSQL, must reach the named database (`current_database()`), and its role (`current_user`) must be the owner of `public.users` and must not be `butler_runtime`. This is checked once before the password is requested and again inside the action transaction. A privileged non-owner and the restricted runtime role are refused with no write. | `require_owner_connection` |
| 5 | The password is read only from an interactive terminal with `getpass`, twice, never from an argument, environment variable or file (existing `read_password`, unchanged), and it is not shown or audited. | `read_password` |

There is no public endpoint, default password, bootstrap token or invitation. The first operator is created by whoever holds the host terminal and the privileged table-owning database credential, which is the same trust the migration and `folder_authority activate` already require. "Authenticated operator control" in the brief is read as exactly this: the reviewed privileged table-owning connection, not the web login. If the owner meant a different authentication of the operator, that is an open question below.

### What does not change

Password hashing and the 14-character minimum, slug and display-name rules, the one-user-per-slug rule, session revocation on password change and disablement, audit before commit in the same transaction, scope membership audit (`admin.scope_changed` with before/after). No new table, column, migration, grant, role, route, UI, environment value or dependency. The restricted runtime role keeps no privilege on `users`, `credentials`, `user_scopes` or `scopes` writes beyond what it has today.

### Account recovery, role changes and audit (checked, not extended)

- Recovery of a lost password is `set-password` on the same connection; it replaces the hash and revokes all active sessions. There is no self-service reset and none is added.
- Role changes are `grant-scope` / `revoke-scope`; each writes one `admin.scope_changed` audit row with the scopes before and after. Disable/enable write `admin.user_status_changed`.
- The audit `environment` column has no CHECK constraint (spec 117 row 16), so `family_alpha` rows are accepted without a migration. This is verified by the PostgreSQL test and not by an in-process test.

## Database change

None. No migration, grant or role change is made. The command runs with the privileged connection the installation already has for migrations (`migrate` service) and needs no new privilege. If the owner later wants a dedicated provisioning role or any grant for it, that is a migration/grant decision for the owner and is not made here; **no migration or grant is proposed, and none awaits approval** unless the owner asks for one.

## Open questions (not answered by the owner)

1. Is the privileged table-owning connection the intended meaning of "authenticated operator control", or must an existing active `technical_admin` web identity also authenticate the command (that would need a bootstrap exception for the first operator)? Implemented: the connection only.
2. Should one account be allowed to hold both `household_shared` and `technical_admin`? Implemented: allowed (not forbidden). Spec 117 and the browser seed use two separate accounts; separation is documented, not enforced.
3. Is the scope allow-list `household_shared` + `technical_admin` the right family set, and should `revoke-scope` stay unrestricted? Implemented as stated.
4. Should revoking the last active `technical_admin` or disabling the last owner be refused? Not implemented (no new feature); the command can lock the operator out, recoverable by the same command.
5. Is a longer family password minimum wanted than the existing 14 characters? Not changed.

## Out of scope

Password manager or recovery codes, invitation or self-service flows, a web provisioning screen, multi-user household onboarding, secret management, deployment on the Mini, folder-authority activation itself, any production, staging or real-data use.

## Test requirements

In-process (SQLite, no PostgreSQL): staging/production/unknown environments refused; environment mismatch refused; `--database` missing, different or empty refused; scope outside the allow-list refused at create and grant; non-PostgreSQL connection refused before any prompt; `--database` refused on development/test and development/test provisioning unchanged; password read only from an interactive terminal and mismatch refused.

Disposable PostgreSQL (fresh `ws` database only; audit rows can never be deleted): operator and owner provisioned by the table-owning connection and able to sign in through the restricted runtime role; audit rows carry `family_alpha` and no password; duplicate slug refused; recovery and role changes audited with session revocation; restricted runtime role refused with no row written; a disposable privileged non-owner login role refused with no row written; wrong or unreachable database refused; staging/production refused; development/test unchanged.
