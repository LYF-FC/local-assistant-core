import { afterEach, describe, expect, it, vi } from "vitest";
import type { Session } from "./api";
import { VIEW_LIFETIME_MS } from "./attention-inbox";
import { componentKeys, softwareKeys } from "./operations-api";
import { deadline, expired, FAILURE_KEYS, failureText, HomeDenied, loadHome, searchHandoff, type Home } from "./home-dashboard";
import { approval, approvalPage, filingPage, filingRow, me, notificationPage, notificationRow, other, reminderPage, reminderRow, scope, SECRET, session, soon, uid } from "./test-support/attention";

const day = { day: "2026-10-25", timezone: "UTC" };
const admin: Session = { ...session, user: { ...session.user, scopes: [scope, "household_shared", "technical_admin"] } };
const adminOnly: Session = { ...session, user: { ...session.user, scopes: ["technical_admin"] } };
const iso = (ms: number) => new Date(ms).toISOString();
function briefing(change: Record<string, unknown> = {}) {
  return { schema_version: 1, scope, day: day.day, timezone: day.timezone, checked_at: iso(Date.now()), valid_until: iso(Date.now() + 55_000), start_at: "2026-10-25T00:00:00Z", end_at: "2026-10-26T00:00:00Z", calendars: [], events: [], tasks: [], memories: [], truncated: { calendars: false, events: false, tasks: false, memories: false }, notice: "Synthetic bounded snapshot", ...change };
}
function snapshot(actor = me) {
  const checked = Date.now();
  return { schema_version: 1, scope: "technical_admin", actor_id: actor, checked_at: iso(checked), valid_until: iso(checked + 60_000), window_start: iso(checked - 86_400_000), window_end: iso(checked), components: componentKeys.map(key => ({ key, state: key === "api" || key === "database" ? "observed" : key === "local_answers" ? "disabled" : "unknown" })), software: softwareKeys.map(key => ({ key, version: "1.2.3", source: key === "api_build" ? "declared_build" : "runtime_metadata", assessment: "not_assessed" })), activity: { state: "not_available" }, jobs: { sampled: 0, has_more: false, counts: { queued: 0, running: 0, succeeded: 0, dead_letter: 0, other: 0 } } };
}
const reminders = (items: object[] = [reminderRow()]) => ({ ...reminderPage(items), state: "all" });
type Override = () => Response;
function route(path: string, body: { state?: string }, overrides: Record<string, Override>): Response {
  const key = `${path}:${body.state ?? ""}`;
  if (overrides[key]) return overrides[key]();
  if (overrides[path]) return overrides[path]();
  const state = body.state ?? "";
  const pages: Record<string, unknown> = {
    "/api/v1/calendars/briefing": briefing(),
    "/api/v1/approvals/query": approvalPage([approval(1), approval(2)]),
    "/api/v1/reminders/query": reminders(),
    "/api/v1/filing/query": filingPage(state),
    "/api/v1/notifications/query": notificationPage(state),
    "/api/v1/operations/read": snapshot(),
  };
  return new Response(JSON.stringify(pages[path]));
}
function mock(overrides: Record<string, Override> = {}) {
  const fetch = vi.fn(async (path: string, init: RequestInit) => route(path, JSON.parse(String(init.body)), overrides));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const calls = (fetch: ReturnType<typeof mock>) => fetch.mock.calls.map(([path, init]) => `${path}|${init.method}|${init.body}`).sort();
const signal = () => new AbortController().signal;
const load = (s: Session = session, c: typeof scope | null = scope, abort = signal()) => loadHome(s, c, abort, () => Date.now(), day);
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("reads", () => {
  it("issues exactly seven protected read queries for a session without technical_admin, and never an operations request", async () => {
    const fetch = mock();
    const home = await load();
    expect(calls(fetch)).toEqual([
      `/api/v1/approvals/query|POST|{"scope":"${scope}"}`,
      `/api/v1/calendars/briefing|POST|{"scope":"${scope}","day":"${day.day}","timezone":"${day.timezone}","horizon_days":1}`,
      `/api/v1/filing/query|POST|{"scope":"${scope}","state":"failed","document_id":null,"after":null}`,
      `/api/v1/filing/query|POST|{"scope":"${scope}","state":"unknown","document_id":null,"after":null}`,
      `/api/v1/notifications/query|POST|{"scope":"${scope}","state":"failed","after":null}`,
      `/api/v1/notifications/query|POST|{"scope":"${scope}","state":"unknown","after":null}`,
      `/api/v1/reminders/query|POST|{"scope":"${scope}","state":"all","after":null}`,
    ].sort());
    expect(fetch.mock.calls.some(([path]) => String(path).includes("operations"))).toBe(false);
    expect(home.infra).toEqual({ state: "not_granted" });
    for (const [, init] of fetch.mock.calls) {
      expect(init).toMatchObject({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error" });
      expect(init.headers).toMatchObject({ "X-CSRF-Token": "synthetic-csrf" });
    }
    expect([home.agenda, home.approvals, home.reminders, ...FAILURE_KEYS.map(key => home.failures[key])].every(widget => widget.state === "available")).toBe(true);
  });

  it("adds exactly one operations read for technical_admin", async () => {
    const fetch = mock();
    const home = await load(admin);
    expect(fetch).toHaveBeenCalledTimes(8);
    expect(calls(fetch)).toContain(`/api/v1/operations/read|POST|{"scope":"technical_admin"}`);
    expect(home.infra.state).toBe("available");
  });

  it("reads only the infrastructure observations for a technical administrator with no record scope", async () => {
    const fetch = mock();
    const home = await load(adminOnly, null);
    expect(calls(fetch)).toEqual([`/api/v1/operations/read|POST|{"scope":"technical_admin"}`]);
    expect(home.scope).toBeNull();
    expect([home.agenda, home.approvals, home.reminders].every(widget => widget.state === "unavailable")).toBe(true);
    expect(home.infra.state).toBe("available");
  });

  it.each([
    ["no record scope and not an administrator", session, null],
    ["a scope the session does not hold", session, "member_b_private"],
    ["a non-record scope", admin, "technical_admin"],
    ["finance scope", { ...session, user: { ...session.user, scopes: ["finance_private"] } }, "finance_private"],
  ] as const)("refuses %s before any request", async (_name, who, chosen) => {
    const fetch = mock();
    await expect(load(who as Session, chosen as typeof scope | null)).rejects.toBeInstanceOf(HomeDenied);
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([{ day: "2026-02-30" }, { day: "2026-1-01" }, { timezone: "No/Such_Zone" }])("rejects an invalid day or timezone %j without requests", async change => {
    const fetch = mock();
    await expect(loadHome(session, scope, signal(), () => Date.now(), { ...day, ...change })).rejects.toThrow();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("never uses a state-changing route", async () => {
    const fetch = mock();
    await load(admin);
    for (const [path] of fetch.mock.calls) expect(String(path)).toMatch(/^\/api\/v1\/(calendars\/briefing|approvals\/query|reminders\/query|filing\/query|notifications\/query|operations\/read)$/);
  });
});

describe("availability and validation", () => {
  const sources: [string, string, (home: Home) => string][] = [
    ["/api/v1/calendars/briefing", "", home => home.agenda.state],
    ["/api/v1/approvals/query", "", home => home.approvals.state],
    ["/api/v1/reminders/query", "", home => home.reminders.state],
    ["/api/v1/filing/query", "failed", home => home.failures.filing_failed.state],
    ["/api/v1/filing/query", "unknown", home => home.failures.filing_unknown.state],
    ["/api/v1/notifications/query", "failed", home => home.failures.notifications_failed.state],
    ["/api/v1/notifications/query", "unknown", home => home.failures.notifications_unknown.state],
    ["/api/v1/operations/read", "", home => home.infra.state],
  ];
  it.each(sources)("marks only %s %s unavailable when it fails and keeps the rest", async (path, state, pick) => {
    mock({ [state && path.includes("/query") && !path.includes("reminders") ? `${path}:${state}` : path]: () => new Response("secret provider traceback", { status: 503 }) });
    const home = await load(admin);
    expect(pick(home)).toBe("unavailable");
    const others = sources.filter(([p, s]) => `${p}:${s}` !== `${path}:${state}`).map(([, , read]) => read(home));
    expect(others.every(value => value === "available")).toBe(true);
    expect(JSON.stringify(home)).not.toContain("traceback");
  });

  it.each([
    ["approval for another scope", "/api/v1/approvals/query", () => approvalPage([approval(1, { scope: "household_shared" })]), (h: Home) => h.approvals.state],
    ["approval that is not pending", "/api/v1/approvals/query", () => approvalPage([approval(1, { status: "approved" })]), (h: Home) => h.approvals.state],
    ["approval with an unexpected payload field", "/api/v1/approvals/query", () => approvalPage([approval(1, { request_payload: { marker: SECRET } })]), (h: Home) => h.approvals.state],
    ["reminders owned by someone else", "/api/v1/reminders/query", () => ({ ...reminders(), owner_id: other }), (h: Home) => h.reminders.state],
    ["filing page for another owner", "/api/v1/filing/query", () => ({ ...filingPage("failed"), owner_id: other }), (h: Home) => h.failures.filing_failed.state],
    ["notification row for another state", "/api/v1/notifications/query", () => notificationPage("unknown", [notificationRow(5, "failed")]), (h: Home) => h.failures.notifications_unknown.state],
    ["operations snapshot for another actor", "/api/v1/operations/read", () => snapshot(other), (h: Home) => h.infra.state],
    ["briefing with another person's private calendar", "/api/v1/calendars/briefing", () => briefing({ calendars: [{ id: uid(70), owner_id: other, scope, state: "active", revision: 1, created_at: iso(Date.now()), updated_at: iso(Date.now()), can_edit: false, label: SECRET, status: "ready", fetched_at: null, start_date: null, end_date: null, timezone: null, covers_day: true, stale: false }] }), (h: Home) => h.agenda.state],
  ])("withholds %s as unavailable, not empty", async (_name, path, body, pick) => {
    const key = path.includes("filing") ? `${path}:failed` : path.includes("notifications") ? `${path}:unknown` : path;
    mock({ [key]: () => new Response(JSON.stringify(body())) });
    const home = await load(admin);
    expect(pick(home)).toBe("unavailable");
    expect(JSON.stringify(home)).not.toContain(SECRET);
  });

  it("drops a payload, hash and policy that an approval row might carry", async () => {
    mock();
    const home = await load();
    expect(JSON.stringify(home.approvals)).not.toMatch(/payload|policy|hash/);
    if (home.approvals.state === "available") expect(Object.keys(home.approvals.data.items[0]).sort()).toEqual(["action_type", "expires_at", "id", "requested_at", "requested_by_you", "scope", "status"]);
  });

  it("keeps acknowledged reminders out of the active list but counts them as examined", async () => {
    const row = reminderRow();
    const done = { ...row, reminder: { ...row.reminder, id: uid(61), state: "acknowledged" } };
    mock({ "/api/v1/reminders/query": () => new Response(JSON.stringify(reminders([row, done].sort((a, b) => a.reminder.id.localeCompare(b.reminder.id))))) });
    const home = await load();
    if (home.reminders.state !== "available") throw new Error("reminders unavailable");
    expect(home.reminders.data.examined).toBe(2);
    expect(home.reminders.data.active).toHaveLength(1);
  });

  it("counts failures per source and says when a full page means more exist", async () => {
    const full = Array.from({ length: 25 }, (_, i) => filingRow(100 + i, "failed"));
    mock({ "/api/v1/filing/query:failed": () => new Response(JSON.stringify({ ...filingPage("failed", full), next_cursor: full[24].id })), "/api/v1/notifications/query:unknown": () => new Response(JSON.stringify(notificationPage("unknown", [notificationRow(21, "unknown")]))) });
    const home = await load();
    expect(home.failures.filing_failed).toMatchObject({ state: "available", data: { shown: 25, more: true } });
    expect(failureText(home.failures.filing_failed)).toContain("not a complete count");
    expect(home.failures.notifications_unknown).toMatchObject({ data: { shown: 1, more: false } });
    expect(failureText(home.failures.notifications_unknown)).not.toContain("complete count");
    expect(failureText({ state: "unavailable" })).toBe("Unavailable. This is not an empty result.");
  });
});

describe("authority, abort and expiry", () => {
  it.each([401, 403, 404, 410])("discards the whole view when any source answers %s", async status => {
    for (const path of ["/api/v1/approvals/query", "/api/v1/calendars/briefing", "/api/v1/notifications/query", "/api/v1/operations/read"]) {
      mock({ [path]: () => new Response("Private internal error", { status }) });
      await expect(load(admin)).rejects.toMatchObject({ status, name: "Error", message: expect.not.stringContaining("Private") });
    }
  });

  it("does not turn a denial into an unavailable widget", async () => {
    mock({ "/api/v1/reminders/query": () => new Response("{}", { status: 403 }) });
    await expect(load()).rejects.toBeInstanceOf(HomeDenied);
  });

  it("rejects an aborted generation even if the transport resolves", async () => {
    mock();
    const controller = new AbortController(), pending = load(session, scope, controller.signal);
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });

  it("rejects an aborted infrastructure-only read", async () => {
    mock();
    const controller = new AbortController(), pending = load(adminOnly, null, controller.signal);
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
  });

  it("expires at one view lifetime, or earlier at the nearest source or approval expiry", async () => {
    mock({ "/api/v1/approvals/query": () => new Response(JSON.stringify(approvalPage([approval(1, { expires_at: soon() })]))) });
    const started = Date.now();
    const home = await loadHome(session, scope, signal(), () => started, day);
    expect(home.expiresAt).toBe(Math.min(started + VIEW_LIFETIME_MS, home.agenda.state === "available" ? Date.parse(home.agenda.data.valid_until) : Infinity));
    expect(home.expiresAt).toBeLessThanOrEqual(started + VIEW_LIFETIME_MS);
    const base = { startedAt: 1_000, agenda: { state: "unavailable" }, infra: { state: "not_granted" } } as const;
    const withApproval = (at: number) => ({ ...base, approvals: { state: "available", readAt: "x", data: { more: false, items: [{ ...approval(1), expires_at: iso(at) }] } } }) as unknown as Pick<Home, "startedAt" | "agenda" | "approvals" | "infra">;
    expect(deadline(withApproval(1_000 + 10_000))).toBe(11_000);
    expect(deadline(withApproval(1_000 + 600_000))).toBe(1_000 + VIEW_LIFETIME_MS);
    expect(expired({ expiresAt: 5_000 }, 4_999)).toBe(false);
    expect(expired({ expiresAt: 5_000 }, 5_000)).toBe(true);
  });

  it("pins expiry to the operations snapshot's validity", async () => {
    mock();
    const home = await load(admin);
    if (home.infra.state !== "available") throw new Error("infra unavailable");
    expect(home.expiresAt).toBeLessThanOrEqual(Date.parse(home.infra.data.valid_until));
  });
});

describe("search hand-off", () => {
  it("trims a valid query for a granted scope", () => { expect(searchHandoff(session, scope, "  synthetic needle ")).toEqual({ query: "synthetic needle", scope }); });
  it.each(["", "   ", "bad\u0007control", "x".repeat(161), "\ud800"])("refuses the query %j", query => { expect(searchHandoff(session, scope, query)).toBeNull(); });
  it("refuses a scope the session does not hold and a non-record scope", () => {
    expect(searchHandoff(session, "member_b_private", "needle")).toBeNull();
    expect(searchHandoff(admin, "technical_admin" as typeof scope, "needle")).toBeNull();
  });
  it("makes no request", () => {
    const fetch = mock();
    searchHandoff(session, scope, "needle");
    expect(fetch).not.toHaveBeenCalled();
  });
});
