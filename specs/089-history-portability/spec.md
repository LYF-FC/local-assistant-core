# Spec 089: history portability (Gate 1 / CORE-03)

## Goal

Add exports for MVP record domains that had none and make the portability matrix machine-checked.

## Requirements

- FR1: bounded approval-history export, all states, versioned JSON and Markdown, scope authority as `/approvals/query`.
- FR2: per-delivery notification-history export for its owner, same formats, with source links.
- FR3: audit history is exported or excluded with a written reason. **Result: excluded, blocked** (the runtime role cannot read `audit_events`; owner decision and migration needed).
- FR4: a contract test covering the fixed domain registry, and leakage classification of the new routes.

## Non-goals

No migration, grant, permission type, frontend, status or register change, connector or real data. Original-document portability and domain profiles are separate.

## Known gaps

The approved scope asked the matrix to assert Markdown for every export. Only approvals, notifications and finance render it on the server; the test records the others as open gaps rather than adding formats to existing routes.

Contract, routes and evidence: [history portability](../../docs/HISTORY_PORTABILITY.md).
