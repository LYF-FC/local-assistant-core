# Tasks

- [x] T1 Model, migration, runtime grant (contract 1)
- [x] T2 Policy module and routes (contract 1-3)
- [x] T3 Send gate and approvals (contract 4-6)
- [x] T4 Worker wiring (contract 4-8)
- [x] T5 SQLite tests with a recording connector stub
- [x] T6 PostgreSQL, migration and restore coverage (written; PostgreSQL integration suite passed
  at `78f1992`; restore drill not run)
- [x] T7 Leakage inventory, `make check`, convergence (backend target fails here; see convergence)
- [x] T8 Negative tests for audit failure (contract 9; SQLite only)
- [x] T9 Missing session and bad or absent CSRF token on `query`, `grant` and `revoke`; leakage
  inventory claim tied to that test (contract 3)
- [x] T10 Another member's rejection blocks the effect (contract 6)
- [x] T11 List `approvals.policy_not_found` and assert it on a failed revoke (SQLite)
- [x] T12 Deny an external filing lookup after scope loss; negative and positive filing tests (SQLite)
- [x] T13 Rename the migration file to `0049_connector_policy.py` (name only)
- [x] T14 Record the owner decision of 11 December 2026 in `DECISIONS.md`
- [x] T15 Administrator-only `external_send` grant for a designated person; ordinary users refused,
  themselves included (contract 3)
- [x] T16 Sender-only approve and reject for send approvals; non-sender, same-scope member,
  unrelated person and administrator refused with no state change (contract 6)
- [x] T17 Regression tests (SQLite) for T15 and T16, existing gate tests moved to the administrator
  grant; audit failure on grant and on the refusal
- [x] T18 PostgreSQL gate test grants through an administrator (written; not run in this session)
