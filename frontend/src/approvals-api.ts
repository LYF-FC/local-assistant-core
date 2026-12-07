// Client and decision flow for the Approvals screen (spec 088). It uses the existing approval routes
// only; the server stays the sole authority. There is deliberately no consume call here.
import type { Session } from "./api";
import { AttentionError, post } from "./attention-api";
import { taskScopes, type TaskScope } from "./tasks-api";

export { listApprovals, type ApprovalItem } from "./attention-api";

const STATUSES = ["pending", "approved", "rejected", "cancelled", "expired", "consumed"] as const;
export type ApprovalStatus = (typeof STATUSES)[number];
export type ApprovalRecord = {
  id: string; scope: TaskScope; action_type: string; payload: Record<string, unknown>; payload_hash: string | null;
  policy_version: string | null; status: ApprovalStatus; requested_by: string; approved_by: string | null; expires_at: string | null;
};
export type Operation = "approve" | "reject" | "cancel";
const RESULT: Record<Operation, ApprovalStatus> = { approve: "approved", reject: "rejected", cancel: "cancelled" };
const KEYS = ["id", "scope", "action_type", "payload", "payload_hash", "policy_version", "status", "requested_by", "approved_by", "expires_at"];

const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const word = (v: unknown, max = 128): v is string => typeof v === "string" && v.length > 0 && v.length <= max;
function invalid(): never { throw new Error("Invalid approval response"); }

export function parseApproval(v: unknown, scope: TaskScope, id: string): ApprovalRecord {
  if (!object(v) || !Object.hasOwn(taskScopes, scope) || Object.keys(v).length !== KEYS.length || KEYS.some(key => !Object.hasOwn(v, key))) invalid();
  if (v.id !== id || v.scope !== scope || !word(v.action_type) || !object(v.payload) || !STATUSES.includes(v.status as ApprovalStatus) || !word(v.requested_by)) invalid();
  if (!(v.payload_hash === null || (typeof v.payload_hash === "string" && /^[a-f0-9]{64}$/.test(v.payload_hash)))) invalid();
  if (!(v.policy_version === null || word(v.policy_version, 64)) || !(v.approved_by === null || word(v.approved_by))) invalid();
  if (!(v.expires_at === null || (word(v.expires_at, 40) && Number.isFinite(Date.parse(v.expires_at))))) invalid();
  return v as ApprovalRecord;
}
export async function readApproval(scope: TaskScope, id: string, signal: AbortSignal): Promise<ApprovalRecord> {
  const response = await fetch(`/api/v1/approvals/${encodeURIComponent(id)}`, { method: "GET", credentials: "same-origin", cache: "no-store", redirect: "error", signal });
  if (!response.ok) throw new AttentionError(response.status);
  return parseApproval(await response.json(), scope, id);
}

// A number outside the exact integer range is rounded by the browser, so the text on screen could
// differ from the sealed payload. Such a request must not be approved from here.
export function exactlyDisplayable(value: unknown): boolean {
  if (typeof value === "number") return Number.isFinite(value) && (!Number.isInteger(value) || Number.isSafeInteger(value));
  if (typeof value !== "object" || value === null) return true;
  return Object.values(value).every(exactlyDisplayable);
}
export function pastExpiry(row: ApprovalRecord, now = Date.now()): boolean {
  return row.expires_at !== null && Date.parse(row.expires_at) <= now;
}
// What the screen offers. The server re-checks every one of these.
export function available(row: ApprovalRecord, userId: string, now = Date.now()): Operation[] {
  if (row.action_type !== "validation.noop" || !row.payload_hash || !row.policy_version || !row.expires_at || pastExpiry(row, now)) return [];
  const offered: Operation[] = row.status === "pending" ? (exactlyDisplayable(row.payload) ? ["approve", "reject"] : ["reject"]) : [];
  if ((row.status === "pending" || row.status === "approved") && row.requested_by === userId) offered.push("cancel");
  return offered;
}
// Echoes exactly the binding values of the record that was shown.
export async function operate(row: ApprovalRecord, operation: Operation, session: Session, signal: AbortSignal): Promise<ApprovalRecord> {
  if (!row.payload_hash || !row.policy_version) invalid();
  const binding = { payload_hash: row.payload_hash, policy_version: row.policy_version };
  const path = `/api/v1/approvals/${encodeURIComponent(row.id)}/${operation === "cancel" ? "cancel" : "decide"}`;
  const result = parseApproval(await post(path, operation === "cancel" ? binding : { ...binding, decision: operation }, session, signal), row.scope, row.id);
  if (result.status !== RESULT[operation] || result.payload_hash !== row.payload_hash || result.policy_version !== row.policy_version) invalid();
  return result;
}

export const DENIED_TEXT = "Approval access is not available: the request is missing or outside your current access, or your session changed. Its state is unknown here.";
export const UNREADABLE_TEXT = "This request could not be read. Its state is unknown.";
export const REFUSED_TEXT = "The server refused this action: the request may be expired, already resolved, or no longer match what you reviewed. Nothing was applied by this attempt.";
export const UNCONFIRMED_TEXT = "The outcome is unknown: no valid confirmation was received. Read the request again before repeating anything.";
export const NOT_RECHECKED_TEXT = "The current state could not be read and is unknown.";
export const statusOf = (error: unknown): number | null => (error instanceof AttentionError ? error.status : null);
export const isDenial = (status: number | null): boolean => status !== null && [401, 403, 404, 410].includes(status);

export type Outcome =
  | { kind: "applied"; record: ApprovalRecord }
  | { kind: "refused"; record: ApprovalRecord | null; message: string }
  | { kind: "denied"; status: number; message: string }
  | { kind: "unconfirmed"; message: string };
export async function decide(row: ApprovalRecord, operation: Operation, session: Session, signal: AbortSignal): Promise<Outcome> {
  try {
    return { kind: "applied", record: await operate(row, operation, session, signal) };
  } catch (error) {
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    const status = statusOf(error);
    if (isDenial(status)) return { kind: "denied", status: status!, message: DENIED_TEXT };
    if (status !== 409) return { kind: "unconfirmed", message: UNCONFIRMED_TEXT };
  }
  // A refusal is final for this attempt; one read shows what the record says now.
  try {
    const record = await readApproval(row.scope, row.id, signal);
    return { kind: "refused", record, message: `${REFUSED_TEXT} ${record.status === "expired" ? "The request has expired." : `The server now reports status: ${record.status}.`}` };
  } catch (error) {
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    const status = statusOf(error);
    if (isDenial(status)) return { kind: "denied", status: status!, message: DENIED_TEXT };
    return { kind: "refused", record: null, message: `${REFUSED_TEXT} ${NOT_RECHECKED_TEXT}` };
  }
}
