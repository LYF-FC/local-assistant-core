// Spec 101: calendar, routine and approval searches. Synthetic data only.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./record-search";

const owner = "22222222-2222-4222-8222-222222222222", other = "33333333-3333-4333-8333-333333333333";
const id = "11111111-1111-4111-8111-111111111111", later = "44444444-4444-4444-8444-444444444444";
const now = "2026-11-10T20:00:00Z", until = "2026-11-10T20:30:00Z";
const session: Session = { user: { id: owner, display_name: "Synthetic", scopes: ["member_a_private", "household_shared"] }, csrfToken: "synthetic-csrf" };
const selection: api.SearchSelection = { scope: "member_a_private", query: "Synthetic" };
const signal = () => new AbortController().signal;
const json = (value: unknown) => new Response(JSON.stringify(value));

const meta = () => ({ id, owner_id: owner, scope: "member_a_private", revision: 1, created_at: now, updated_at: now, can_edit: true });
const calendarHit = () => ({ ...meta(), state: "active", label: "Synthetic calendar", status: "ready", fetched_at: now, match_count: 6, matches: Array(5).fill({ title: "Synthetic visit", status: "confirmed", starts: now }) });
const routineHit = () => ({ ...meta(), state: "active", title: "Synthetic routine", next_at: now });
const approvalRow = () => ({ id, scope: "member_a_private", action_type: "validation.noop", status: "pending", requested_at: now, expires_at: until, requested_by_you: true });
const found = (items: unknown[], change: object = {}) => json({ schema_version: 1, scope: "member_a_private", search: "Synthetic", checked_at: now, items, next_cursor: null, ...change });
const approvalFound = (change: object = {}) => json({ schema_version: 1, mode: "approval_page", checked_at: now, page_limit: 25, items: [approvalRow()], next_cursor: null, search: "Synthetic", ...change });

function mock(change?: (path: string) => Response | undefined) {
  const fetch = vi.fn(async (path: string, _options: RequestInit) => {
    const changed = change?.(path);
    if (changed) return changed;
    if (path === "/api/v1/calendars/query") return found([calendarHit()]);
    if (path === "/api/v1/routines/query") return found([routineHit()]);
    if (path === "/api/v1/approvals/query") return approvalFound();
    return new Response("Synthetic failure", { status: 503 });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("searches calendars, routines and approvals and keeps what a hit shows", async () => {
  const fetch = mock();
  const result = await api.searchRecords(session, selection, signal());
  expect(result.calendars).toMatchObject({ state: "available", page: { items: [{ title: "Synthetic calendar", target: { kind: "calendar", id } }] } });
  expect(result.routines).toMatchObject({ state: "available", page: { items: [{ title: "Synthetic routine", status: "Routine · active" }] } });
  expect(result.approvals).toMatchObject({ state: "available", page: { items: [{ title: "validation.noop", target: { kind: "approval", id } }] } });
  const calls = fetch.mock.calls.filter(([path]) => /(calendars|routines|approvals)/.test(path));
  expect(calls).toHaveLength(3);
  for (const [path, options] of calls) {
    expect(path).not.toContain("Synthetic");
    expect(JSON.parse(options.body as string)).toEqual({ scope: "member_a_private", search: "Synthetic", after: null });
  }
});

it.each([
  ["calendars", { search: "other" }], ["calendars", { scope: "household_shared" }], ["calendars", { checked_at: "2020-01-01T00:00:00Z" }],
  ["calendars", { items: [{ ...calendarHit(), owner_id: other }] }], ["calendars", { items: [{ ...calendarHit(), matches: [] }] }], ["calendars", { items: [{ ...calendarHit(), state: "forgotten" }] }],
  ["routines", { search: undefined }], ["routines", { items: [{ ...routineHit(), state: "forgotten" }] }], ["routines", { items: [{ ...routineHit(), title: "" }] }], ["routines", { next_cursor: later }],
] as const)("treats a mismatched %s answer as unavailable, never empty: %j", async (library, change) => {
  mock(path => path === `/api/v1/${library}/query` ? found([library === "calendars" ? calendarHit() : routineHit()], change) : undefined);
  const result = await api.searchRecords(session, selection, signal());
  expect(result[library]).toEqual({ state: "unavailable" });
  expect(result.approvals.state).toBe("available");
});

it.each([{ search: "other" }, { items: [{ ...approvalRow(), payload: {} }] }, { payload_hash: "a".repeat(64) }, { items: [{ ...approvalRow(), status: "approved" }] }])("refuses an approval answer carrying %j", async change => {
  mock(path => path === "/api/v1/approvals/query" ? approvalFound(change) : undefined);
  expect((await api.searchRecords(session, selection, signal())).approvals).toEqual({ state: "unavailable" });
});

it.each(["calendars", "routines", "approvals"])("withdraws the whole search when %s denies authority", async library => {
  for (const status of [401, 403, 404, 410]) {
    mock(path => path === `/api/v1/${library}/query` ? new Response("private denial", { status }) : undefined);
    await expect(api.searchRecords(session, selection, signal())).rejects.toMatchObject({ status });
  }
});

// A provider source never leaves the `setup_required` data it was created with; `sync` carries its state.
const sync = { status: "ok", last_success_at: now, blocked_reason: null, last_error_code: null };
const providerHit = (change: object = {}) => ({ ...calendarHit(), status: "setup_required", fetched_at: null, mode: "provider", sync: { ...sync, ...change } });
const calendarsAnswering = (hit: object) => mock(path => path === "/api/v1/calendars/query" ? found([hit]) : undefined);

it.each([
  ["healthy", {}, `Calendar · provider sync ok · last successful fetch ${now}`],
  ["blocked", { status: "blocked", blocked_reason: "synthetic_block", last_error_code: "synthetic_error" }, `Calendar · provider sync blocked (synthetic_block) · last successful fetch ${now}`],
  ["blocked, never fetched", { status: "blocked", last_success_at: null, blocked_reason: "synthetic_block" }, "Calendar · provider sync blocked (synthetic_block) · last successful fetch never"],
])("shows the sync state of a %s provider calendar hit", async (_name, change, status) => {
  calendarsAnswering(providerHit(change));
  const result = await api.searchRecords(session, selection, signal());
  expect(result.calendars).toMatchObject({ state: "available", page: { items: [{ status }] } });
  expect(JSON.stringify(result.calendars)).not.toMatch(/setup_required|synthetic_error/);
});

it.each([
  { ...providerHit(), sync: undefined }, { ...providerHit(), mode: undefined }, { ...providerHit(), mode: "other" },
  providerHit({ status: "healthy" }), providerHit({ last_success_at: "unknown" }), providerHit({ last_success_at: undefined }),
  providerHit({ blocked_reason: "x".repeat(33) }), providerHit({ last_error_code: 1 }),
])("treats a malformed provider calendar hit as unavailable: %j", async hit => {
  calendarsAnswering(hit);
  expect((await api.searchRecords(session, selection, signal())).calendars).toEqual({ state: "unavailable" });
});

const routineTarget: api.RoutineTarget = { kind: "routine", id, owner_id: owner, scope: "member_a_private", revision: 1, created_at: now };
const calendarTarget: api.CalendarTarget = { ...routineTarget, kind: "calendar" };
const values = { scope: "member_a_private", title: "Synthetic routine", details: "Synthetic details", source_reference: "Synthetic reference", timezone: "UTC", local_time: "10:00", frequency: "daily", interval: 1, weekdays: [], month_days: [], months: [], nth: null, weekday: null, exceptions: [], starts_on: "2026-11-11", ends_on: "2026-11-12", remind: false };
const currentRoutine = () => ({ ...meta(), delegate_id: null, state: "active", changes: 0, position: 0, next_at: "2026-11-11T10:00:00+00:00", data: { values, plan: [{ day: "2026-11-11", due_at: "2026-11-11T10:00:00+00:00" }] } });
const currentCalendar = () => ({ ...meta(), state: "active", data: { label: "Synthetic calendar", status: "setup_required", window: null, attempt_at: null, changes: null } });

it.each([
  ["synchronized", {}, `provider sync ok · last successful fetch ${now}`],
  ["blocked", { status: "blocked", blocked_reason: "synthetic_block", last_error_code: "synthetic_error" }, `provider sync blocked (synthetic_block) · last successful fetch ${now}`],
])("rereads a %s provider calendar with its sync state", async (_name, change, state) => {
  mock(() => json({ ...currentCalendar(), mode: "provider", sync: { ...sync, ...change } }));
  const source = await api.readLibrarySource(session, calendarTarget, signal());
  if (source.kind !== "calendar") throw new Error("calendar expected");
  expect(source.record.mode).toBe("provider");
  expect(api.calendarState(source.record)).toBe(state);
});

it.each([{ mode: "provider" }, { sync }, { mode: "provider", sync: { ...sync, status: "healthy" } }])("refuses a calendar reread with a malformed sync state: %j", async change => {
  mock(() => json({ ...currentCalendar(), ...change }));
  await expect(api.readLibrarySource(session, calendarTarget, signal())).rejects.toThrow();
});

it.each([["routine", routineTarget, currentRoutine], ["calendar", calendarTarget, currentCalendar]] as const)("rereads the current %s and rejects another identity", async (kind, target, current) => {
  const fetch = mock(() => json(current()));
  expect((await api.readLibrarySource(session, target, signal())).kind).toBe(kind);
  expect(fetch.mock.calls[0][0]).toBe(`/api/v1/${kind}s/${id}/read`);
  expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual({ scope: "member_a_private" });
  mock(() => json({ ...current(), owner_id: other }));
  await expect(api.readLibrarySource(session, target, signal())).rejects.toThrow();
  mock(() => json(current()));
  await expect(api.readLibrarySource(session, { ...target, revision: 2 }, signal())).rejects.toThrow();
  for (const status of [403, 404, 410]) {
    mock(() => new Response("private denial", { status }));
    await expect(api.readLibrarySource(session, target, signal())).rejects.toBeInstanceOf(api.SearchDenied);
  }
});
