// Spec 107: compose one on-demand operations report from the existing, already authorized operations
// reads (audit summary 24h and 7d, work status, capacity status). Pure functions: no request, no
// storage, no derived count, trend or health. A stream whose read failed is "unavailable", never zero.
import { OperationsError, type AuditSummary, type AuditWindow, type CapacityStatus, type WorkStatus } from "./operations-api";

export type Coverage = "complete" | "partial" | "unavailable";
export type Read<T> = { ok: true; value: T } | { ok: false };
export type ReportInputs = { audit24h: Read<AuditSummary>; audit7d: Read<AuditSummary>; work: Read<WorkStatus>; capacity: Read<CapacityStatus> };
export type Counts = { success: number; denied: number; other: number };
export type AuditWindowPart =
  | { window: AuditWindow; state: "loaded"; checked_at: string; window_start: string; window_end: string; totals: Counts; access_change: Counts; denied_access: Counts }
  | { window: AuditWindow; state: "unavailable" };
export type Report = {
  expires_at: number;
  audit: { coverage: Coverage; windows: AuditWindowPart[] };
  work: { coverage: Coverage; checked_at: string | null; queues: WorkStatus["queues"]; not_observed: readonly WorkStatus["not_observed"][number][] };
  capacity: { coverage: Coverage; checked_at: string | null; categories: CapacityStatus["categories"] };
};
function auditPart(window: AuditWindow, read: Read<AuditSummary>): AuditWindowPart {
  if (!read.ok) return { window, state: "unavailable" };
  const row = (key: string): Counts | null => { const r = read.value.categories.find(c => c.key === key); return r ? { success: r.success, denied: r.denied, other: r.other } : null; };
  const access = row("access_change"), denied = row("denied_access");
  if (!access || !denied) return { window, state: "unavailable" };
  return { window, state: "loaded", checked_at: read.value.checked_at, window_start: read.value.window_start, window_end: read.value.window_end, totals: { ...read.value.totals }, access_change: access, denied_access: denied };
}
export function composeReport(inputs: ReportInputs, started: number): Report {
  const windows = [auditPart("24h", inputs.audit24h), auditPart("7d", inputs.audit7d)];
  const loaded = windows.filter(w => w.state === "loaded").length;
  const audit = { coverage: (loaded === 2 ? "complete" : loaded === 1 ? "partial" : "unavailable") as Coverage, windows };
  const work: Report["work"] = inputs.work.ok
    ? { coverage: inputs.work.value.not_observed.length > 0 ? "partial" : "complete", checked_at: inputs.work.value.checked_at, queues: inputs.work.value.queues, not_observed: inputs.work.value.not_observed }
    : { coverage: "unavailable", checked_at: null, queues: [], not_observed: [] };
  let capacity: Report["capacity"] = { coverage: "unavailable", checked_at: null, categories: [] };
  if (inputs.capacity.ok) {
    const rows = inputs.capacity.value.categories, observed = rows.filter(r => r.state === "observed").length, seen = rows.filter(r => r.state !== "not_observed").length;
    // A status in which nothing was ever sampled has no capacity observation to report: unavailable, not zero.
    capacity = { coverage: seen === 0 ? "unavailable" : observed === rows.length ? "complete" : "partial", checked_at: inputs.capacity.value.checked_at, categories: rows };
  }
  const limits: number[] = [];
  for (const r of [inputs.audit24h, inputs.audit7d]) if (r.ok) limits.push(Date.parse(r.value.valid_until));
  if (inputs.work.ok) limits.push(Date.parse(inputs.work.value.valid_until));
  if (inputs.capacity.ok) limits.push(Date.parse(inputs.capacity.value.valid_until));
  return { expires_at: Math.min(started + 60000, ...limits), audit, work, capacity };
}

// The outcome of one generate. Every branch other than "report" leaves no report on screen.
export type Outcome = { kind: "report"; report: Report } | { kind: "discarded" } | { kind: "expired" } | { kind: "unauthorized" } | { kind: "access_lost" } | { kind: "unavailable" };
export type ReportReads = { audit: (window: AuditWindow) => Promise<AuditSummary>; work: () => Promise<WorkStatus>; capacity: () => Promise<CapacityStatus> };
const accessStatuses = [403, 404, 410];
function settle<T>(s: PromiseSettledResult<T>): Read<T> { return s.status === "fulfilled" ? { ok: true, value: s.value } : { ok: false }; }
// Issue the four reads together, then decide. A response that arrives after the signal aborted (sign-out, scope
// or CSRF change, hiding, unmount) or after a newer generate is discarded before it is read. A 401 signs out, a
// 403/404/410 from any read means access was lost and nothing already loaded is kept, and one other failure leaves
// only that stream unavailable. All four failing is its own outcome. Expiry is binding: a report whose limit has
// already passed is never returned.
export async function runReport(reads: ReportReads, started: number, signal: AbortSignal, current: () => boolean, now: () => number = Date.now): Promise<Outcome> {
  const [a24, a7, w, c] = await Promise.allSettled([reads.audit("24h"), reads.audit("7d"), reads.work(), reads.capacity()]);
  if (signal.aborted || !current()) return { kind: "discarded" };
  const statuses = [a24, a7, w, c].flatMap(s => s.status === "rejected" && s.reason instanceof OperationsError ? [s.reason.status] : []);
  if (statuses.includes(401)) return { kind: "unauthorized" };
  if (statuses.some(s => accessStatuses.includes(s))) return { kind: "access_lost" };
  if ([a24, a7, w, c].every(s => s.status === "rejected")) return { kind: "unavailable" };
  const report = composeReport({ audit24h: settle(a24), audit7d: settle(a7), work: settle(w), capacity: settle(c) }, started);
  return now() >= report.expires_at ? { kind: "expired" } : { kind: "report", report };
}
