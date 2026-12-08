import type { ApprovalRecord } from "../approvals-api";
import { me, scope, soon, uid } from "./attention";

// Synthetic full approval record, as returned by the read and operate routes.
export const record = (change: Partial<ApprovalRecord> = {}): ApprovalRecord => ({
  id: uid(1), scope, action_type: "validation.noop", payload: { note: "synthetic approval" }, payload_hash: "b".repeat(64),
  policy_version: "v0.1-record-only-1", status: "pending", requested_by: me, approved_by: null, expires_at: soon(), ...change,
});
