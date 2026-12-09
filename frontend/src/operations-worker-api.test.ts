// Spec 095: strict worker status parser (mocked; unit level).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./operations-api";

const actor = "11111111-1111-4111-8111-111111111111";
const session = { user: { id: actor, slug: "synthetic", display_name: "Synthetic", scopes: ["technical_admin"] }, csrfToken: "synthetic-csrf" } as Session;
const now = "2026-12-08T12:00:00Z";
const never = (key: string) => ({ key, state: "never_observed", last_heartbeat_at: null, age_seconds: null });
const fixture = () => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: now, valid_until: "2026-12-08T12:01:00Z",
  alive_within_seconds: 360, clock_skew_seconds: 5,
  workers: [
    { key: "routine_worker", state: "alive", last_heartbeat_at: "2026-12-08T11:59:40Z", age_seconds: 20 },
    { key: "reminder_worker", state: "stale", last_heartbeat_at: "2026-12-08T11:00:00Z", age_seconds: 3600 },
    { key: "notification_worker", state: "stale", last_heartbeat_at: "2026-12-08T12:00:06Z", age_seconds: null },
    never("filing_worker"), never("calendar_worker"),
  ],
  not_observed: [...api.unobservedWorkers],
});
function mock(value: unknown, status = 200) { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(value), { status })); vi.stubGlobal("fetch", fetch); return fetch; }
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("accepts each worker state", () => {
  expect(api.parseWorkerStatus(fixture(), session).workers).toEqual(fixture().workers);
});
it.each([
  ["another actor", (v: any) => { v.actor_id = "22222222-2222-4222-8222-222222222222"; }],
  ["extra host", (v: any) => { v.workers[0].host = "synthetic"; }],
  ["changed bound", (v: any) => { v.alive_within_seconds = 3600; }],
  ["unknown state", (v: any) => { v.workers[0].state = "healthy"; }],
  ["reordered workers", (v: any) => { v.workers.reverse(); }],
  ["missing worker", (v: any) => { v.workers.pop(); }],
  ["alive beyond the bound", (v: any) => { v.workers[0].age_seconds = 361; v.workers[0].last_heartbeat_at = "2026-12-08T11:53:59Z"; }],
  ["stale within the bound", (v: any) => { v.workers[1].age_seconds = 10; v.workers[1].last_heartbeat_at = "2026-12-08T11:59:50Z"; }],
  ["alive without age", (v: any) => { v.workers[2].state = "alive"; }],
  ["no age for a past record", (v: any) => { v.workers[1].age_seconds = null; }],
  ["alive with an age that contradicts its stamps", (v: any) => { v.workers[0].age_seconds = 200; }],
  ["age a few seconds off its stamps", (v: any) => { v.workers[0].age_seconds = 25; }],
  ["negative age", (v: any) => { v.workers[0].age_seconds = -1; }],
  ["never observed with a time", (v: any) => { v.workers[3].last_heartbeat_at = now; }],
  ["changed not observed", (v: any) => { v.not_observed.pop(); }],
  ["expired", (v: any) => { v.valid_until = "2026-12-08T11:59:00Z"; }],
  ["schema version", (v: any) => { v.schema_version = 2; }],
])("rejects a worker status with %s", (_name, mutate) => {
  const value: any = fixture(); mutate(value);
  expect(() => api.parseWorkerStatus(value, session)).toThrow();
});
it("sends one protected no-store POST with only the scope", async () => {
  const fetch = mock(fixture());
  await api.readWorkerStatus(session, new AbortController().signal);
  expect(fetch).toHaveBeenCalledTimes(1);
  const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(path).toBe("/api/v1/operations/worker-status");
  expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
  expect(JSON.parse(String(init.body))).toEqual({ scope: "technical_admin" });
  expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("synthetic-csrf");
});
it("makes no request without the grant", async () => {
  const fetch = mock(fixture());
  await expect(api.readWorkerStatus({ ...session, user: { ...session.user, scopes: ["finance_private"] } }, new AbortController().signal)).rejects.toMatchObject({ status: 403 });
  expect(fetch).not.toHaveBeenCalled();
});
it.each([401, 403, 422, 500, 503])("sanitizes status %s and never retries", async status => {
  const fetch = mock({ detail: "synthetic private traceback" }, status);
  const error = await api.readWorkerStatus(session, new AbortController().signal).catch(e => e);
  expect(error).toMatchObject({ status });
  expect(String(error.message)).not.toContain("synthetic");
  expect(fetch).toHaveBeenCalledTimes(1);
});
