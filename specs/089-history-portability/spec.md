# Spec 089: history portability (Gate 1 / CORE-03)

## Goal

Add exports for approval and notification history, which had none, and make the portability matrix machine-checked. This does not complete CORE-03.

## Requirements

- FR1: bounded approval-history export, all states, versioned JSON and Markdown, scope authority as `/approvals/query`, for its three scopes (`household_shared`, `member_a_private`, `member_b_private`).
- FR2: per-delivery notification-history export for its owner, same formats, with source links.
- FR3: audit history is exported or excluded with a written reason. **Result: excluded, blocked** (the runtime role cannot read `audit_events`; owner decision and migration needed).
- FR4: a contract test covering the fixed domain registry, and leakage classification of the new routes.

## Non-goals

No migration, grant, permission type, frontend, connector or real data. Original-document portability and domain profiles are separate.

## Data leaving the environment

Butler sends nothing anywhere. A download is an unmanaged copy the caller takes.

## Known gaps

The memory, tasks, documents and reminders exports carry current records only.

The approved scope asked the matrix to assert Markdown for every export. Only approvals, notifications and finance render it on the server; the test records the others as open gaps rather than adding formats to existing routes.

Contract, routes and evidence: [history portability](../../docs/HISTORY_PORTABILITY.md).
