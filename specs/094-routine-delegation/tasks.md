# Plan and tasks

Plan folded in: one nullable column (`0043_routine_delegation`, after `0042_task_delegation`), one route beside the existing routine operations, one worker assignment, one read-only recipient route, one shared React control used by both panels.

Decisions: lock the recipient before the routine row (spec.md); worker falls back to the creator for an unavailable delegate; the database enforces shared scope, non-forgotten state, counted change and history delegate (0043).

Checklist: permission negatives (non-owner, outsider, inactive, unknown, private, CSRF, strict body, revoked owner, scope mismatch, revoked recipient); audit count and audit-failure rollback; migration round trip; leakage inventory entry and sweep (shared peer delegating to the owner is refused); restore head.

- [x] Migration, model, route, service, worker: `test_routine_delegation.py`, `integration/test_routine_delegation_postgres.py`
- [x] Recipient route: unit and PostgreSQL directory tests
- [x] Database rules and seals: `test_database_treats_a_delegate_change_as_a_counted_change`, `test_database_refuses_a_delegate_on_a_private_or_forgotten_routine`
- [x] Lock order: `test_delegation_locks_the_recipient_before_the_routine_row`
- [x] Worker fallback: `test_unavailable_delegate_falls_back_to_the_creator`
- [x] API clients, `DelegateControl`, both panels, client tests (browser case written; runs in hosted CI only)
- [x] Documentation and register row
