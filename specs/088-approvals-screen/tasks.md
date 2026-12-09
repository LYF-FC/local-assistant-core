# Spec 088 plan and tasks

Recorded at review.

## Plan

Frontend only: `approvals-api.ts`, `ApprovalsPanel.tsx`, `RecordsWorkspace.tsx`, `attention-inbox.ts`, `AttentionInboxPanel.tsx`, `attention-api.ts` (exports `post`), `styles.css`, a test fixture, tests, a dedicated phase in `scripts/test-containers.sh`, and [approvals](../../docs/APPROVALS.md) and [inbox](../../docs/ATTENTION_INBOX.md) documentation. No backend change or migration. Rollback: revert the frontend; no data changes.

## Tasks

- [x] Strict response parsing and exact binding echo (`frontend/src/approvals-api.test.ts`)
- [x] Offered actions by status, requester, expiry, action type and displayable payload (`frontend/src/approvals-api.test.ts`)
- [x] Decision outcomes: applied, refused, denied, unconfirmed (`frontend/src/approvals-api.test.ts`)
- [x] Inbox approval card links to the screen (`frontend/src/attention-inbox.test.ts`)
- [x] Approve, reject, cancel, denial and expiry on the real stack (`frontend/e2e/approvals.spec.ts`)
- [x] Dedicated phase in the CI containers job (`scripts/test-containers.sh`)
- [x] Review fixes: refused, unconfirmed and denied handling, clearing on scope change and hidden tab, late responses, requester-only cancel and the inbox link are tested in the browser; a confirmed result is no longer called unknown when the tab is hidden during the list reread
- [x] Documentation and status records
