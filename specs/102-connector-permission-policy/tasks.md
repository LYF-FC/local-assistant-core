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
- [ ] T13 Rename the migration file to `0049_connector_policy.py` (not permitted in this session)
