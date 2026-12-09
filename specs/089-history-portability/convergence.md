# Spec 089 convergence

## Requirements

- FR1, approval history export: implemented for `household_shared`, `member_a_private` and `member_b_private` (`test_history_portability_matrix.py`, `test_history_portability_postgres.py`).
- FR2, notification history export: implemented, one delivery per request (same files).
- FR3, audit history: **excluded, blocked**. The runtime role cannot read `audit_events`; the PostgreSQL test proves it. Merging as a partial slice is the owner's decision; an audit export needs its own spec and a migration.
- FR4, contract test: covers 13 fixed domains; work is not exercised there.

## Gaps

- No audit history export.
- Approvals in `finance_private`, `parents_child`, `member_business` and `technical_admin` can be created but not exported.
- The approval payload and requester and approver identifiers are not exported.
- No server-rendered Markdown for nine domains.
- Memory, tasks, documents and reminders exports carry current records only; the documents export has no text or original.
- Filing executions, durable jobs and recovery observations have no export.
- Paging is not a snapshot.

## State

Implemented and tested on SQLite and disposable PostgreSQL with synthetic data. Not merged, not verified, not accepted. CORE-03 stays partial and Gate 1 open. CI results are recorded in the pull request.
