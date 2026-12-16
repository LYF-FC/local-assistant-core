// Spec 110: strict asset version status parser (mocked; unit level).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./operations-api";

const actor = "11111111-1111-4111-8111-111111111111";
const session = { user: { id: actor, slug: "synthetic", display_name: "Synthetic", scopes: ["technical_admin"] }, csrfToken: "synthetic-csrf" } as Session;
const now = "2026-12-08T12:00:00Z";
const empty = (key: string, target: string | null = null) => ({ key, state: "not_observed", status: null, observed_version: null, recorded_at: null, age_seconds: null, target_version: target, relation: "not_comparable" });
const status = () => ({
  schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: now, valid_until: "2026-12-08T12:01:00Z", fresh_within_seconds: 86400, clock_skew_seconds: 5,
  assets: [
    { key: "application_backend", state: "observed", status: "reported", observed_version: "2.0", recorded_at: "2026-12-08T11:59:40Z", age_seconds: 20, target_version: "2.0", relation: "matches_target" },
    { key: "application_frontend", state: "observed", status: "reported", observed_version: "1.9", recorded_at: "2026-12-08T11:59:40Z", age_seconds: 20, target_version: "2.0", relation: "differs_from_target" },
    empty("database_engine", "16.4"),
    empty("local_answer_model"),
  ],
});
function mock(value: unknown, code = 200) { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(value), { status: code })); vi.stubGlobal("fetch", fetch); return fetch; }
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("accepts matching, differing, not observed, stale, absent and ahead-of-clock statements", () => {
  expect(api.parseAssetVersionStatus(status(), session).assets).toEqual(status().assets);
  const v: any = status();
  v.assets[0] = { key: "application_backend", state: "stale", status: "absent", observed_version: null, recorded_at: "2026-12-06T12:00:00Z", age_seconds: 172800, target_version: "2.0", relation: "not_comparable" };
  v.assets[1] = { key: "application_frontend", state: "stale", status: "unreadable", observed_version: null, recorded_at: "2026-12-08T12:00:06Z", age_seconds: null, target_version: null, relation: "not_comparable" };
  expect(api.parseAssetVersionStatus(v, session).assets).toEqual(v.assets);
});
it.each([
  ["another actor", (v: any) => { v.actor_id = "22222222-2222-4222-8222-222222222222"; }],
  ["extra top-level key", (v: any) => { v.host = "synthetic"; }],
  ["another scope", (v: any) => { v.scope = "household_shared"; }],
  ["schema version", (v: any) => { v.schema_version = 2; }],
  ["changed bound", (v: any) => { v.fresh_within_seconds = 1; }],
  ["changed skew bound", (v: any) => { v.clock_skew_seconds = 6; }],
  ["expired", (v: any) => { v.valid_until = "2026-12-08T11:59:00Z"; }],
  ["validity longer than 60 seconds", (v: any) => { v.valid_until = "2026-12-09T12:00:00Z"; }],
  ["extra row key", (v: any) => { v.assets[0].path = "synthetic"; }],
  ["unknown asset", (v: any) => { v.assets[0].key = "other"; }],
  ["reordered rows", (v: any) => { v.assets.reverse(); }],
  ["missing row", (v: any) => { v.assets.pop(); }],
  ["extra row", (v: any) => { v.assets.push(empty("database_engine")); }],
  ["unknown state", (v: any) => { v.assets[0].state = "healthy"; }],
  ["observed beyond the bound", (v: any) => { v.assets[0].age_seconds = 86401; }],
  ["age off by five seconds", (v: any) => { v.assets[0].age_seconds = 25; }],
  ["unknown status", (v: any) => { v.assets[0].status = "approved"; }],
  ["observed without a status", (v: any) => { v.assets[0].status = null; }],
  ["reported without a version", (v: any) => { v.assets[0].observed_version = null; }],
  ["absent with a version", (v: any) => { v.assets[0].status = "absent"; v.assets[0].relation = "not_comparable"; }],
  ["version with a path", (v: any) => { v.assets[0].observed_version = "../etc"; }],
  ["version with a space", (v: any) => { v.assets[0].target_version = "2 0"; }],
  ["version too long", (v: any) => { v.assets[0].observed_version = "1".repeat(33); }],
  ["relation contradicting the versions", (v: any) => { v.assets[0].relation = "differs_from_target"; }],
  ["match claimed without a target", (v: any) => { v.assets[0].target_version = null; }],
  ["unknown relation", (v: any) => { v.assets[0].relation = "approved"; }],
  ["not observed with a status", (v: any) => { v.assets[3].status = "reported"; }],
  ["not observed with a version", (v: any) => { v.assets[3].observed_version = "1.0"; }],
  ["not observed with a time", (v: any) => { v.assets[3].recorded_at = now; }],
  ["not observed with a relation", (v: any) => { v.assets[3].relation = "matches_target"; }],
])("rejects an asset version status with %s", (_name, mutate) => {
  const value: any = status(); mutate(value);
  expect(() => api.parseAssetVersionStatus(value, session)).toThrow();
});
it("sends one protected no-store POST with only the scope", async () => {
  const fetch = mock(status());
  await api.readAssetVersionStatus(session, new AbortController().signal);
  expect(fetch).toHaveBeenCalledTimes(1);
  const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("/api/v1/operations/asset-version-status");
  expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
  expect(JSON.parse(String(init.body))).toEqual({ scope: "technical_admin" });
  expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("synthetic-csrf");
});
it("makes no request without the grant", async () => {
  const fetch = mock(status());
  await expect(api.readAssetVersionStatus({ ...session, user: { ...session.user, scopes: ["finance_private"] } }, new AbortController().signal)).rejects.toMatchObject({ status: 403 });
  expect(fetch).not.toHaveBeenCalled();
});
it.each([401, 403, 422, 500, 503])("sanitizes status %s and never retries", async code => {
  const fetch = mock({ detail: "synthetic private traceback" }, code);
  const error = await api.readAssetVersionStatus(session, new AbortController().signal).catch(e => e);
  expect(error).toMatchObject({ status: code });
  expect(String(error.message)).not.toContain("synthetic");
  expect(fetch).toHaveBeenCalledTimes(1);
});
