// Spec 096: strict capacity status parser (mocked; unit level).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./operations-api";

const actor = "11111111-1111-4111-8111-111111111111";
const session = { user: { id: actor, slug: "synthetic", display_name: "Synthetic", scopes: ["technical_admin"] }, csrfToken: "synthetic-csrf" } as Session;
const now = "2026-12-08T12:00:00Z";
const fixture = () => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: now, valid_until: "2026-12-08T12:01:00Z",
  fresh_within_seconds: 86400, clock_skew_seconds: 5,
  categories: [
    { key: "database_storage", state: "observed", recorded_at: "2026-12-08T11:59:40Z", value_bytes: 4096, age_seconds: 20 },
    { key: "disk_headroom", state: "not_observed", recorded_at: null, value_bytes: null, age_seconds: null },
  ],
});
function mock(value: unknown, status = 200) { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(value), { status })); vi.stubGlobal("fetch", fetch); return fetch; }
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("accepts observed, not observed, old and ahead-of-clock samples", () => {
  expect(api.parseCapacityStatus(fixture(), session).categories).toEqual(fixture().categories);
  const value: any = fixture();
  value.categories = [
    { key: "database_storage", state: "stale", recorded_at: "2026-12-06T12:00:00Z", value_bytes: 0, age_seconds: 172800 },
    { key: "disk_headroom", state: "stale", recorded_at: "2026-12-08T12:00:06Z", value_bytes: 1, age_seconds: null },
  ];
  expect(api.parseCapacityStatus(value, session).categories).toEqual(value.categories);
});
it.each([
  ["another actor", (v: any) => { v.actor_id = "22222222-2222-4222-8222-222222222222"; }],
  ["extra path", (v: any) => { v.categories[0].path = "synthetic"; }],
  ["changed bound", (v: any) => { v.fresh_within_seconds = 1; }],
  ["unknown state", (v: any) => { v.categories[0].state = "healthy"; }],
  ["reordered categories", (v: any) => { v.categories.reverse(); }],
  ["missing category", (v: any) => { v.categories.pop(); }],
  ["observed beyond the bound", (v: any) => { v.categories[0].age_seconds = 86401; }],
  ["stale within the bound", (v: any) => { v.categories[0].state = "stale"; }],
  ["no age for a past record", (v: any) => { v.categories[0].state = "stale"; v.categories[0].age_seconds = null; }],
  ["negative value", (v: any) => { v.categories[0].value_bytes = -1; }],
  ["inexact value", (v: any) => { v.categories[0].value_bytes = 2 ** 53; }],
  ["not observed with a value", (v: any) => { v.categories[1].value_bytes = 0; }],
  ["expired", (v: any) => { v.valid_until = "2026-12-08T11:59:00Z"; }],
  ["schema version", (v: any) => { v.schema_version = 2; }],
  ["validity longer than 60 seconds", (v: any) => { v.valid_until = "2026-12-09T12:00:00Z"; }],
  ["validity shorter than 60 seconds", (v: any) => { v.valid_until = "2026-12-08T12:00:30Z"; }],
  ["check time in the future", (v: any) => { v.checked_at = "2026-12-08T12:00:10Z"; v.valid_until = "2026-12-08T12:01:10Z"; v.categories[0].age_seconds = 30; }],
  ["negative age", (v: any) => { v.categories[0].age_seconds = -1; }],
  ["fractional age", (v: any) => { v.categories[0].age_seconds = 1.5; }],
  ["text age", (v: any) => { v.categories[0].age_seconds = "20"; }],
  ["age off by five seconds", (v: any) => { v.categories[0].age_seconds = 25; }],
  ["observed without an age", (v: any) => { v.categories[0].age_seconds = null; }],
  ["not observed with a time", (v: any) => { v.categories[1].recorded_at = now; }],
  ["not observed with an age", (v: any) => { v.categories[1].age_seconds = 0; }],
  ["text value", (v: any) => { v.categories[0].value_bytes = "4096"; }],
  ["fractional value", (v: any) => { v.categories[0].value_bytes = 1.5; }],
  ["extra top-level key", (v: any) => { v.host = "synthetic"; }],
  ["another scope", (v: any) => { v.scope = "household_shared"; }],
  ["changed skew bound", (v: any) => { v.clock_skew_seconds = 6; }],
])("rejects a capacity status with %s", (_name, mutate) => {
  const value: any = fixture(); mutate(value);
  expect(() => api.parseCapacityStatus(value, session)).toThrow();
});
it("sends one protected no-store POST with only the scope", async () => {
  const fetch = mock(fixture());
  await api.readCapacityStatus(session, new AbortController().signal);
  expect(fetch).toHaveBeenCalledTimes(1);
  const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(path).toBe("/api/v1/operations/capacity-status");
  expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
  expect(JSON.parse(String(init.body))).toEqual({ scope: "technical_admin" });
  expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("synthetic-csrf");
});
it("makes no request without the grant", async () => {
  const fetch = mock(fixture());
  await expect(api.readCapacityStatus({ ...session, user: { ...session.user, scopes: ["finance_private"] } }, new AbortController().signal)).rejects.toMatchObject({ status: 403 });
  expect(fetch).not.toHaveBeenCalled();
});
it.each([401, 403, 422, 500, 503])("sanitizes status %s and never retries", async status => {
  const fetch = mock({ detail: "synthetic private traceback" }, status);
  const error = await api.readCapacityStatus(session, new AbortController().signal).catch(e => e);
  expect(error).toMatchObject({ status });
  expect(String(error.message)).not.toContain("synthetic");
  expect(fetch).toHaveBeenCalledTimes(1);
});
