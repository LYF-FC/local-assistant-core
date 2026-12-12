// Spec 107: report composition over already-parsed reads (synthetic, unit level).
import { expect, it } from "vitest";
import { OperationsError, type AuditSummary, type CapacityStatus, type WorkStatus } from "./operations-api";
import { composeReport, runReport, type ReportInputs, type ReportReads } from "./operations-report";

const actor = "11111111-1111-4111-8111-111111111111";
const at = "2026-12-08T12:00:00Z", until = "2026-12-08T12:01:00Z", started = Date.parse(at);
const zero = { success: 0, denied: 0, other: 0 };
const audit = (window: "24h" | "7d", n: number): AuditSummary => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: at, valid_until: until, window,
  window_start: window === "24h" ? "2026-12-07T12:00:00Z" : "2026-12-01T12:00:00Z", window_end: at,
  categories: ["sign_in", "denied_access", "access_change", "recovery_admin", "other_admin", "operations_read", "other_security"].map(key => ({ key, ...zero, ...(key === "access_change" ? { success: n } : {}), ...(key === "denied_access" ? { denied: n + 1 } : {}) })) as AuditSummary["categories"],
  totals: { success: n, denied: n + 1, other: 0 }, excludes: ["content_domain_events", "overdue_jobs", "capacity", "per_event_detail"],
});
const work = (state: "none_observed" | "overdue" = "none_observed", valid = until): WorkStatus => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: at, valid_until: valid,
  queues: [{ key: "approved_jobs", state }, { key: "reminders", state: "none_observed" }, { key: "notifications", state: "none_observed" }, { key: "filing", state: "none_observed" }],
  not_observed: ["calendar_sync", "routines", "work"], excludes: ["counts", "ages", "owners_and_scopes", "items", "worker_liveness", "capacity", "backups", "restore"],
});
const sample = { recorded_at: "2026-12-08T11:59:40Z", value_bytes: 4096, age_seconds: 20 } as const;
const capacity = (a: "observed" | "not_observed", b: "observed" | "not_observed"): CapacityStatus => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: at, valid_until: until, fresh_within_seconds: 86400, clock_skew_seconds: 5,
  categories: [
    a === "observed" ? { key: "database_storage", state: "observed", ...sample } : { key: "database_storage", state: "not_observed", recorded_at: null, value_bytes: null, age_seconds: null },
    b === "observed" ? { key: "disk_headroom", state: "observed", ...sample } : { key: "disk_headroom", state: "not_observed", recorded_at: null, value_bytes: null, age_seconds: null },
  ],
});
const gone = { ok: false } as const;
const all = (): ReportInputs => ({ audit24h: { ok: true, value: audit("24h", 2) }, audit7d: { ok: true, value: audit("7d", 9) }, work: { ok: true, value: work() }, capacity: { ok: true, value: capacity("observed", "observed") } });

it("reports both audit windows separately without adding or comparing them", () => {
  const r = composeReport(all(), started);
  expect(r.audit.coverage).toBe("complete");
  const [d, w] = r.audit.windows;
  expect(d).toMatchObject({ window: "24h", state: "loaded", access_change: { success: 2 }, denied_access: { denied: 3 }, totals: { success: 2, denied: 3 } });
  expect(w).toMatchObject({ window: "7d", state: "loaded", access_change: { success: 9 }, totals: { success: 9, denied: 10 } });
  expect(JSON.stringify(r)).not.toMatch(/actor_id|excludes|schema_version/);
});
it("marks one failed audit window partial and the other unavailable without a count", () => {
  const r = composeReport({ ...all(), audit7d: gone }, started);
  expect(r.audit.coverage).toBe("partial");
  expect(r.audit.windows[1]).toEqual({ window: "7d", state: "unavailable" });
  expect(composeReport({ ...all(), audit24h: gone, audit7d: gone }, started).audit.coverage).toBe("unavailable");
});
it("never calls the work stream complete while queues are not observed, and keeps an unavailable one empty", () => {
  expect(composeReport(all(), started).work).toMatchObject({ coverage: "partial", checked_at: at, not_observed: ["calendar_sync", "routines", "work"] });
  expect(composeReport({ ...all(), work: { ok: true, value: work("overdue") } }, started).work.queues[0]).toEqual({ key: "approved_jobs", state: "overdue" });
  expect(composeReport({ ...all(), work: gone }, started).work).toEqual({ coverage: "unavailable", checked_at: null, queues: [], not_observed: [] });
});
it("treats a latest capacity sample as a sample, never a trend, and unsampled as unavailable", () => {
  expect(composeReport(all(), started).capacity.coverage).toBe("complete");
  expect(composeReport({ ...all(), capacity: { ok: true, value: capacity("observed", "not_observed") } }, started).capacity.coverage).toBe("partial");
  expect(composeReport({ ...all(), capacity: { ok: true, value: capacity("not_observed", "not_observed") } }, started).capacity.coverage).toBe("unavailable");
  expect(composeReport({ ...all(), capacity: gone }, started).capacity).toEqual({ coverage: "unavailable", checked_at: null, categories: [] });
  expect(Object.keys(composeReport(all(), started).capacity).sort()).toEqual(["categories", "checked_at", "coverage"]);
});
it("expires at the earliest of sixty seconds and every loaded stream's validity", () => {
  expect(composeReport(all(), started).expires_at).toBe(started + 60000);
  expect(composeReport({ ...all(), work: { ok: true, value: work("none_observed", "2026-12-08T12:00:20Z") } }, started).expires_at).toBe(started + 20000);
  expect(composeReport({ ...all(), work: gone, capacity: gone }, started + 5000).expires_at).toBe(started + 60000);
});

// Generate outcomes (Spec 107 review correction): binding expiry, missing and stale streams, all reads failing,
// access loss and discard. Reads are injected, so these run without a browser.
const reads = (over: Partial<ReportReads> = {}): ReportReads => ({ audit: async w => audit(w, w === "24h" ? 2 : 9), work: async () => work(), capacity: async () => capacity("observed", "observed"), ...over });
const fail = (status: number) => async (): Promise<never> => { throw new OperationsError(status); };
const invalid = async (): Promise<never> => { throw new Error("Invalid operations observations"); };
const live = new AbortController().signal;
const yes = () => true;
const early = () => work("none_observed", "2026-12-08T12:00:10Z");

it("returns a report that expires at sixty seconds and never later than the earliest read limit", async () => {
  const o = await runReport(reads(), started, live, yes, () => started + 59999);
  expect(o.kind === "report" && o.report.expires_at).toBe(started + 60000);
  const e = await runReport(reads({ work: async () => early() }), started, live, yes, () => started + 9999);
  expect(e.kind === "report" && e.report.expires_at).toBe(started + 10000);
});
it("refuses to return a report whose limit has already passed, at the limit and after it", async () => {
  expect((await runReport(reads(), started, live, yes, () => started + 60000)).kind).toBe("expired");
  expect((await runReport(reads(), started, live, yes, () => started + 61000)).kind).toBe("expired");
  expect((await runReport(reads({ work: async () => early() }), started, live, yes, () => started + 10000)).kind).toBe("expired");
});
it("shows a missing stream as unavailable and a stale capacity sample as partial, never as zero or healthy", async () => {
  const missing = await runReport(reads({ work: fail(503), capacity: invalid }), started, live, yes, () => started);
  expect(missing.kind === "report" && [missing.report.work, missing.report.capacity]).toEqual([{ coverage: "unavailable", checked_at: null, queues: [], not_observed: [] }, { coverage: "unavailable", checked_at: null, categories: [] }]);
  const stale: CapacityStatus = { ...capacity("observed", "observed"), categories: [{ key: "database_storage", state: "stale", recorded_at: "2026-12-06T12:00:00Z", value_bytes: 1024, age_seconds: 172800 }, { key: "disk_headroom", state: "stale", recorded_at: "2026-12-06T12:00:00Z", value_bytes: 2048, age_seconds: null }] };
  const o = await runReport(reads({ capacity: async () => stale }), started, live, yes, () => started);
  expect(o.kind === "report" && o.report.capacity).toMatchObject({ coverage: "partial", categories: [{ state: "stale", value_bytes: 1024 }, { state: "stale", age_seconds: null }] });
});
it("reports one fixed outcome, and no report, when all four reads fail", async () => {
  expect(await runReport(reads({ audit: fail(503), work: fail(500), capacity: invalid }), started, live, yes, () => started)).toEqual({ kind: "unavailable" });
  const one = await runReport(reads({ audit: async w => { if (w === "7d") throw new OperationsError(503); return audit(w, 2); } }), started, live, yes, () => started);
  expect(one.kind === "report" && one.report.audit.coverage).toBe("partial");
});
it("clears everything on a 403 scope loss from any one read, signs out on 401, and prefers 401", async () => {
  for (const status of [403, 404, 410]) expect(await runReport(reads({ capacity: fail(status) }), started, live, yes, () => started)).toEqual({ kind: "access_lost" });
  expect(await runReport(reads({ work: fail(401) }), started, live, yes, () => started)).toEqual({ kind: "unauthorized" });
  expect(await runReport(reads({ work: fail(403), capacity: fail(401) }), started, live, yes, () => started)).toEqual({ kind: "unauthorized" });
});
it("discards a response that arrives after sign-out, scope change, hiding or a newer generate, whatever it holds", async () => {
  const controller = new AbortController();
  let release!: () => void;
  const gate = new Promise<void>(r => { release = r; });
  const pending = runReport(reads({ work: async () => { await gate; return work(); }, capacity: fail(403) }), started, controller.signal, yes, () => started);
  controller.abort(); release();
  expect(await pending).toEqual({ kind: "discarded" });
  expect(await runReport(reads({ capacity: fail(401) }), started, live, () => false, () => started)).toEqual({ kind: "discarded" });
});
it("issues each existing read exactly once and only for the 24h and 7d windows", async () => {
  const seen: string[] = [];
  await runReport({ audit: async w => { seen.push(`audit:${w}`); return audit(w, 1); }, work: async () => { seen.push("work"); return work(); }, capacity: async () => { seen.push("capacity"); return capacity("observed", "observed"); } }, started, live, yes, () => started);
  expect([...seen].sort()).toEqual(["audit:24h", "audit:7d", "capacity", "work"]);
});
