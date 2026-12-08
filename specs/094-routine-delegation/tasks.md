# Plan and tasks

Plan: one nullable column (`0043_routine_delegation`, after `0042_task_delegation`), one route beside the existing routine operations, one worker assignment, one read-only recipient route, one shared React control used by both panels.

Checklist: permission negatives (non-owner, outsider, inactive, unknown, private, CSRF, strict body); audit count; migration round trip; leakage inventory entry; restore head.

- [x] Migration, model, route, service, worker
- [x] Recipient route
- [x] Unit tests and PostgreSQL integration test (written)
- [x] API clients, `DelegateControl`, both panels, client tests, browser case (written)
- [x] Documentation and register row
