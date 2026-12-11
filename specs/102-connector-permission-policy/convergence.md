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

## `make check`

`policy` and `frontend` targets pass (frontend: 1177 tests, build). The `backend` target **fails on
this Mac**: the errors and failures are in the recovery-set, recovery-staging and calendar-fetch
tests. The recovery-set code uses `os.O_PATH` (`app/recovery_set/fsset.py`), which is Linux-only.
This branch does not change those modules; the calendar-fetch failure was not traced, and no
comparison run on `main` was made. Lint and format pass.

## Earlier evidence and checks still due

A5 recorded a passing disposable PostgreSQL suite at `c7d3c043` before the correction. That run does not cover the new tests at `0ebe5fcb`. Exact-head disposable PostgreSQL and hosted CI remain due. The restore drill and browser and container tests have not run. No new browser test exists.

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
- Migration number 0048 collides with the unmerged spec 100 branch; whichever merges second must
  renumber and re-parent, including the head checks in tests and the restore drill.
- The CORE-04 register row and Gate 1 entry in `PROJECT_MASTER.md` record this as branch engineering.
