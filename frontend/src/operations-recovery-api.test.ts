// Spec 084: strict recovery observation parser (mocked; unit level).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./operations-api";

const actor = "11111111-1111-4111-8111-111111111111";
const session = { user: { id: actor, slug: "synthetic", display_name: "Synthetic", scopes: ["technical_admin"] }, csrfToken: "synthetic-csrf" } as Session;
const now = "2026-11-10T12:00:00Z";
const fixture = () => ({ schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: now, valid_until: "2026-11-10T12:01:00Z", backup_age: "stale", last_restore: { state: "recorded", outcome: "quarantined", age: "older" }, not_observed: [...api.recoveryNotObserved] });
function mock(value: unknown, status = 200) { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(value), { status })); vi.stubGlobal("fetch", fetch); return fetch; }
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("accepts each recovery category", () => {
  for (const backup_age of api.backupAges) expect(api.parseRecoveryStatus({ ...fixture(), backup_age }, session).backup_age).toBe(backup_age);
  expect(api.parseRecoveryStatus(fixture(), session).last_restore).toEqual({ state: "recorded", outcome: "quarantined", age: "older" });
  const none = { state: "none_observed", outcome: null, age: null };
  expect(api.parseRecoveryStatus({ ...fixture(), last_restore: none }, session).last_restore).toEqual(none);
});
it.each([
  ["another actor", (v: any) => { v.actor_id = "22222222-2222-4222-8222-222222222222"; }],
  ["extra path", (v: any) => { v.path = "/synthetic"; }],
  ["restore time", (v: any) => { v.last_restore.recorded_at = now; }],
  ["unknown backup age", (v: any) => { v.backup_age = "healthy"; }],
  ["unknown outcome", (v: any) => { v.last_restore.outcome = "succeeded"; }],
  ["unknown age", (v: any) => { v.last_restore.age = "2h"; }],
  ["outcome without record", (v: any) => { v.last_restore.state = "none_observed"; }],
  ["record without outcome", (v: any) => { v.last_restore.outcome = null; }],
  ["changed not observed", (v: any) => { v.not_observed.pop(); }],
  ["expired", (v: any) => { v.valid_until = "2026-11-10T11:59:00Z"; }],
  ["wrong validity", (v: any) => { v.valid_until = "2026-11-10T12:02:00Z"; }],
  ["schema version", (v: any) => { v.schema_version = 2; }],
])("rejects a recovery status with %s", (_name, mutate) => {
  const value: any = fixture(); mutate(value);
  expect(() => api.parseRecoveryStatus(value, session)).toThrow();
});
it("sends one protected no-store POST with only the scope", async () => {
  const fetch = mock(fixture());
  await api.readRecoveryStatus(session, new AbortController().signal);
  expect(fetch).toHaveBeenCalledTimes(1);
  const [path, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(path).toBe("/api/v1/operations/recovery-status");
  expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
  expect(JSON.parse(String(init.body))).toEqual({ scope: "technical_admin" });
  expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("synthetic-csrf");
});
it("makes no request without the grant", async () => {
  const fetch = mock(fixture());
  await expect(api.readRecoveryStatus({ ...session, user: { ...session.user, scopes: ["finance_private"] } }, new AbortController().signal)).rejects.toMatchObject({ status: 403 });
  expect(fetch).not.toHaveBeenCalled();
});
it.each([401, 403, 422, 500, 503])("sanitizes status %s and never retries", async status => {
  const fetch = mock({ detail: "synthetic private traceback" }, status);
  const error = await api.readRecoveryStatus(session, new AbortController().signal).catch(e => e);
  expect(error).toMatchObject({ status });
  expect(String(error.message)).not.toContain("synthetic");
  expect(fetch).toHaveBeenCalledTimes(1);
});
