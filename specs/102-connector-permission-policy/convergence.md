# Convergence

Spec, plan and tasks were checked against the code. Contract items 1-9 are implemented. The
migration, runtime grant and audit event names in `spec.md` are **not approved**; they await the
owner, as do the open clarifications.

## Tested

SQLite, in process (`test_connector_policy.py`, recording stubs): deny on an empty table; person,
connector and action-class independence; own-person privacy and refused changes; paging; grant,
revoke and re-grant with audit; zero stub calls without permission or approval; one call per
approval, for the notification and the filing worker; expiry, rejection, retry, wrong member,
wrong effect or connector, forged and API-consumed approvals; `read` before a lookup. Existing
approval, notification and filing tests pass unchanged. The route inventory, migration head and
history-portability matrix checks were extended.

Added after the integrator's review of `c7d3c04`, also SQLite in process: a forced audit insert
failure on grant, re-grant, revoke and query (503, no row changed, no items released), on the
notification claim (`approvals.policy_allow`, `approval.consumed`, `approval.created`), on the filing
claim (`approvals.policy_allow`, `approval.consumed`) and on a lookup (no stub call, no consumed
approval); a missing session and a wrong or absent CSRF token on all three routes; another member's
rejection. No application code changed. `test_connector_policy.py` and
`test_mvp_leakage_inventory.py`: 43 passed (run with `--allow-unix-socket`, as `make check` does).
At this head `make check` stops in `backend` with 51 failed and 652 errors, the same counts the
integrator recorded for `c7d3c04`; `policy` and `frontend` pass when run on their own.
The audit-failure cases have **not** been exercised on PostgreSQL.

Added after the integrator's review of `78f1992`: `spec.md` now lists
`approvals.policy_not_found`, and the grant/revoke test asserts that a failed revoke records it once,
for that person, as `denied` (SQLite in process). No application code changed.
`test_connector_policy.py` and `test_mvp_leakage_inventory.py`: 43 passed; `ruff check`,
`ruff format --check`, `policy` and `frontend` pass. `make check` stops in `backend` with 51 failed,
2859 passed and 652 errors, the same failure and error counts as before.

## Merge of `main` at `0b857c1` (specs 100 and 101)

Source conflicts were the migration head checks only. The connector migration now follows spec 100's
(revision `0049_connector_policy`), and the spec 102 round-trip step downgrades to
`0048_needs_calendar_rule`. On the merged tree: `alembic heads` reports the single head
`0049_connector_policy`; the calendar schema, connector policy, leakage inventory, calendar-derived
needs and record search tests give 115 passed (SQLite, in process); `policy` and `frontend` pass.
`make check` stops in `backend` with 51 failed, 2931 passed and 652 errors, the same failure and
error counts as before the merge, all in the recovery-set, recovery-staging and calendar-fetch test
files. The PostgreSQL suite (including the changed migration round-trip), restore drill and browser
tests were not run on the merged tree. The migration and runtime grant remain unapproved.

## `make check`

`policy` and `frontend` targets pass (frontend: 1177 tests, build). The `backend` target **fails on
this Mac**: the errors and failures are in the recovery-set, recovery-staging and calendar-fetch
tests. The recovery-set code uses `os.O_PATH` (`app/recovery_set/fsset.py`), which is Linux-only.
This branch does not change those modules; the calendar-fetch failure was not traced, and no
comparison run on `main` was made. Lint and format pass.

## Earlier evidence and checks still due

A5 recorded a passing disposable PostgreSQL suite at `c7d3c043`. The later full validation run at
`78f199220aab2e4fff08a455f97c7ad4d10801d3` also passed it ("postgres integration suite (disposable
container)"). Neither run covers any later commit, and the SQLite-only cases above, including the
audit-failure cases, are not PostgreSQL evidence. A disposable PostgreSQL run at the new head and
hosted CI remain due. The restore drill and browser tests have not run. No new browser test exists.

## Remains and limits

- No real connector exists. Nothing in the running application constructs an external adapter; the
  gate is exercised only by test stubs.
- Subclasses of the built-in synthetic adapters count as built-in.
- A denied row stays due. Each pass re-audits it, and enough denied rows (100) would crowd others
  out of a bounded pass. Needs a parked state before a real connector.
- A revoke that commits after a claim does not stop that claim's call.
- A rejected request leaves its delivery or filing pending until cancelled or its source closes;
  deliveries have no owner cancel.
- The approvals screen lists a send approval but offers decisions for `validation.noop` only;
  deciding one needs the API or a later UI slice.
- Policy rows have no export.
- The migration revision is now `0049_connector_policy`, after spec 100's
  `0048_needs_calendar_rule`. The file is still named `0048_connector_policy.py`: the rename was not
  permitted in the session that made this change and remains to be done.
- The CORE-04 row in `docs/FEATURE_REGISTER.md` and the Gate 1 entry in `PROJECT_MASTER.md` record this as branch engineering.
