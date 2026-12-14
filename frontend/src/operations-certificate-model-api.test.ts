// Spec 109: strict certificate and model status parsers (mocked; unit level).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./operations-api";

const actor = "11111111-1111-4111-8111-111111111111";
const session = { user: { id: actor, slug: "synthetic", display_name: "Synthetic", scopes: ["technical_admin"] }, csrfToken: "synthetic-csrf" } as Session;
const now = "2026-12-08T12:00:00Z";
const envelope = () => ({ schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: now, valid_until: "2026-12-08T12:01:00Z", fresh_within_seconds: 86400, clock_skew_seconds: 5 });
const certificates = () => ({
  ...envelope(), expiring_within_seconds: 2592000,
  certificates: [
    { key: "local_https", state: "observed", recorded_at: "2026-12-08T11:59:40Z", expires_at: "2027-03-08T12:00:00Z", validity: "valid", age_seconds: 20 },
    { key: "remote_access", state: "not_observed", recorded_at: null, expires_at: null, validity: null, age_seconds: null },
  ],
});
const models = () => ({
  ...envelope(),
  models: [
    { key: "local_answer_model", state: "observed", recorded_at: "2026-12-08T11:59:40Z", availability: "available", age_seconds: 20 },
    { key: "embedding_model", state: "not_observed", recorded_at: null, availability: null, age_seconds: null },
  ],
});
function mock(value: unknown, status = 200) { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(value), { status })); vi.stubGlobal("fetch", fetch); return fetch; }
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("accepts observed, not observed, old and ahead-of-clock statements", () => {
  expect(api.parseCertificateStatus(certificates(), session).certificates).toEqual(certificates().certificates);
  expect(api.parseModelStatus(models(), session).models).toEqual(models().models);
  const c: any = certificates();
  c.certificates = [
    { key: "local_https", state: "stale", recorded_at: "2026-12-06T12:00:00Z", expires_at: "2026-12-07T12:00:00Z", validity: "expired", age_seconds: 172800 },
    { key: "remote_access", state: "stale", recorded_at: "2026-12-08T12:00:06Z", expires_at: "2026-12-20T12:00:00Z", validity: "expiring", age_seconds: null },
  ];
  expect(api.parseCertificateStatus(c, session).certificates).toEqual(c.certificates);
  const m: any = models();
  m.models = [
    { key: "local_answer_model", state: "stale", recorded_at: "2026-12-06T12:00:00Z", availability: "unavailable", age_seconds: 172800 },
    { key: "embedding_model", state: "stale", recorded_at: "2026-12-08T12:00:06Z", availability: "available", age_seconds: null },
  ];
  expect(api.parseModelStatus(m, session).models).toEqual(m.models);
});
const common: [string, (v: any, rows: string) => void][] = [
  ["another actor", v => { v.actor_id = "22222222-2222-4222-8222-222222222222"; }],
  ["extra top-level key", v => { v.host = "synthetic"; }],
  ["another scope", v => { v.scope = "household_shared"; }],
  ["schema version", v => { v.schema_version = 2; }],
  ["changed bound", v => { v.fresh_within_seconds = 1; }],
  ["changed skew bound", v => { v.clock_skew_seconds = 6; }],
  ["expired", v => { v.valid_until = "2026-12-08T11:59:00Z"; }],
  ["validity longer than 60 seconds", v => { v.valid_until = "2026-12-09T12:00:00Z"; }],
  ["extra row key", (v, rows) => { v[rows][0].path = "synthetic"; }],
  ["unknown state", (v, rows) => { v[rows][0].state = "healthy"; }],
  ["reordered rows", (v, rows) => { v[rows].reverse(); }],
  ["missing row", (v, rows) => { v[rows].pop(); }],
  ["observed beyond the bound", (v, rows) => { v[rows][0].age_seconds = 86401; }],
  ["stale within the bound", (v, rows) => { v[rows][0].state = "stale"; }],
  ["no age for a past record", (v, rows) => { v[rows][0].state = "stale"; v[rows][0].age_seconds = null; }],
  ["negative age", (v, rows) => { v[rows][0].age_seconds = -1; }],
  ["text age", (v, rows) => { v[rows][0].age_seconds = "20"; }],
  ["age off by five seconds", (v, rows) => { v[rows][0].age_seconds = 25; }],
  ["observed without an age", (v, rows) => { v[rows][0].age_seconds = null; }],
  ["not observed with a time", (v, rows) => { v[rows][1].recorded_at = now; }],
  ["not observed with an age", (v, rows) => { v[rows][1].age_seconds = 0; }],
];
it.each(common)("rejects a certificate status with %s", (_name, mutate) => {
  const value: any = certificates(); mutate(value, "certificates");
  expect(() => api.parseCertificateStatus(value, session)).toThrow();
});
it.each(common)("rejects a model status with %s", (_name, mutate) => {
  const value: any = models(); mutate(value, "models");
  expect(() => api.parseModelStatus(value, session)).toThrow();
});
it.each([
  ["validity disagreeing with the expiry", (v: any) => { v.certificates[0].validity = "expired"; }],
  ["unknown validity", (v: any) => { v.certificates[0].validity = "fine"; }],
  ["changed expiring bound", (v: any) => { v.expiring_within_seconds = 1; }],
  ["not observed with an expiry", (v: any) => { v.certificates[1].expires_at = now; }],
  ["not observed with a validity", (v: any) => { v.certificates[1].validity = "valid"; }],
  ["observed without an expiry", (v: any) => { v.certificates[0].expires_at = null; }],
])("rejects a certificate status with %s", (_name, mutate) => {
  const value: any = certificates(); mutate(value);
  expect(() => api.parseCertificateStatus(value, session)).toThrow();
});
it.each([
  ["unknown availability", (v: any) => { v.models[0].availability = "healthy"; }],
  ["not observed with an availability", (v: any) => { v.models[1].availability = "available"; }],
  ["observed without an availability", (v: any) => { v.models[0].availability = null; }],
])("rejects a model status with %s", (_name, mutate) => {
  const value: any = models(); mutate(value);
  expect(() => api.parseModelStatus(value, session)).toThrow();
});
it.each([
  ["certificate", "/api/v1/operations/certificate-status", certificates, api.readCertificateStatus],
  ["model", "/api/v1/operations/model-status", models, api.readModelStatus],
] as const)("sends one protected no-store POST with only the scope for %s", async (_name, path, fixture, read) => {
  const fetch = mock(fixture());
  await read(session, new AbortController().signal);
  expect(fetch).toHaveBeenCalledTimes(1);
  const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe(path);
  expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
  expect(JSON.parse(String(init.body))).toEqual({ scope: "technical_admin" });
  expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("synthetic-csrf");
});
it.each([api.readCertificateStatus, api.readModelStatus])("makes no request without the grant", async read => {
  const fetch = mock(certificates());
  await expect(read({ ...session, user: { ...session.user, scopes: ["finance_private"] } }, new AbortController().signal)).rejects.toMatchObject({ status: 403 });
  expect(fetch).not.toHaveBeenCalled();
});
it.each([401, 403, 422, 500, 503])("sanitizes status %s and never retries", async status => {
  const fetch = mock({ detail: "synthetic private traceback" }, status);
  const error = await api.readModelStatus(session, new AbortController().signal).catch(e => e);
  expect(error).toMatchObject({ status });
  expect(String(error.message)).not.toContain("synthetic");
  expect(fetch).toHaveBeenCalledTimes(1);
});
