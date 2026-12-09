import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Session } from "./api";
import * as api from "./record-search";

const owner = "22222222-2222-4222-8222-222222222222", other = "33333333-3333-4333-8333-333333333333";
const id = "11111111-1111-4111-8111-111111111111", later = "44444444-4444-4444-8444-444444444444";
const workspace = "55555555-5555-4555-8555-555555555555", source = "66666666-6666-4666-8666-666666666666";
const now = "2026-11-10T20:00:00Z", until = "2026-11-10T20:00:30Z";
const session: Session = { user: { id: owner, display_name: "Synthetic", scopes: ["member_a_private", "household_shared"] }, csrfToken: "synthetic-csrf" };
const selection: api.SearchSelection = { scope: "member_a_private", query: "Synthetic", workspace };
const signal = () => new AbortController().signal;

const entry = () => ({ id, owner_id: owner, scope: "member_a_private", kind: "preference", state: "active", revision: 1, created_at: now, updated_at: now, title: "Synthetic memory" });
const memoryPage = (after: string | null = null) => ({ schema_version: 1, mode: "memory_search_page", actor_id: owner, checked_at: now, filters: { scope: "member_a_private", kind: null, search: "Synthetic", after }, items: [entry()], next_cursor: null as string | null });
const noteRow = () => ({ id, revision: 1, state: "draft", label: "Synthetic note", content_available: true, retain_until: until });
const workFrame = (mode: string) => ({ schema_version: 1, mode, workspace_id: workspace, checked_at: now, valid_until: until, features: { capture: false, review: false, confirmation: false, changes: false, export: false }, model_invoked: false, execution_allowed: false, real_ingestion_allowed: false });
const workPage = () => ({ ...workFrame("synthetic_notes_search"), pages: { notes: { items: [noteRow()], next_cursor: null as string | null } } });

type Override = (path: string, body: Record<string, unknown> | null) => Response | undefined;
const json = (value: unknown) => new Response(JSON.stringify(value));
function mock(change?: Override) {
  const fetch = vi.fn(async (path: string, options: RequestInit) => {
    const body = options.body ? JSON.parse(options.body as string) : null;
    const changed = change?.(path, body);
    if (changed) return changed;
    if (path === "/api/v1/memory/query") return json(memoryPage(body.after));
    if (path.endsWith("/notes/query")) return json(workPage());
    return new Response("Synthetic task or document failure", { status: 503 });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date(now)); });
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it("searches memory and the chosen workspace by protected POST without URL disclosure", async () => {
  const fetch = mock(), result = await api.searchRecords(session, selection, signal());
  expect(fetch).toHaveBeenCalledTimes(4);
  for (const [path, options] of fetch.mock.calls) {
    expect(path).not.toContain("Synthetic");
    expect(path).not.toContain("?");
    expect(options).toMatchObject({ method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error", headers: { "X-CSRF-Token": session.csrfToken } });
  }
  expect(result.memory).toMatchObject({ state: "available", page: { items: [{ title: "Synthetic memory" }] } });
  expect(result.work).toMatchObject({ state: "available", page: { lifetimeMs: 30000, items: [{ title: "Synthetic note" }] } });
  expect(result.tasks).toEqual({ state: "unavailable" });
});

it("reports Work as not searched, never empty, without a chosen workspace", async () => {
  const fetch = mock(), result = await api.searchRecords(session, { ...selection, workspace: null }, signal());
  expect(result.work).toEqual({ state: "not_searched" });
  expect(fetch).toHaveBeenCalledTimes(3);
});

it.each(["/api/v1/memory/query", "/notes/query"])("isolates a failing %s library", async failing => {
  mock(path => path.endsWith(failing) ? new Response("Synthetic private trace", { status: 503 }) : undefined);
  const result = await api.searchRecords(session, selection, signal());
  const [bad, good] = failing === "/notes/query" ? [result.work, result.memory] : [result.memory, result.work];
  expect(bad).toEqual({ state: "unavailable" });
  expect(good.state).toBe("available");
  expect(JSON.stringify(result)).not.toContain("trace");
});

it.each(["/api/v1/memory/query", "/notes/query"])("withdraws the search when %s denies authority", async denying => {
  for (const status of denying === "/notes/query" ? [401, 403] : [401, 403, 404]) {
    mock(path => path.endsWith(denying) ? new Response("private denial", { status }) : undefined);
    await expect(api.searchRecords(session, selection, signal())).rejects.toMatchObject({ status });
  }
});

it("marks only Work unavailable when its workspace is not searchable (404)", async () => {
  mock(path => path.endsWith("/notes/query") ? new Response("private denial", { status: 404 }) : undefined);
  const result = await api.searchRecords(session, selection, signal());
  expect(result.work).toEqual({ state: "unavailable" });
  expect(result.memory.state).toBe("available");
  expect(JSON.stringify(result)).not.toContain("private denial");
});

it.each(["actor", "owner", "scope", "filters", "cursor", "order", "stale", "overflow", "forgotten", "mode", "long title", "kind filter", "unknown kind", "duplicate"])("rejects a mismatched memory %s", async change => {
  mock(path => {
    if (path !== "/api/v1/memory/query") return;
    const value = memoryPage();
    if (change === "actor") value.actor_id = other;
    if (change === "owner") value.items = [{ ...entry(), owner_id: other }];
    if (change === "scope") value.items = [{ ...entry(), scope: "household_shared" }];
    if (change === "filters") value.filters.search = "foreign";
    if (change === "cursor") value.next_cursor = later;
    if (change === "order") value.items = [entry(), entry()];
    if (change === "stale") value.checked_at = "2020-01-01T00:00:00Z";
    if (change === "overflow") value.items = Array(26).fill(entry());
    if (change === "forgotten") value.items = [{ ...entry(), state: "forgotten" }];
    if (change === "mode") value.mode = "memory_page";
    if (change === "long title") value.items = [{ ...entry(), title: "x".repeat(161) }];
    if (change === "kind filter") value.filters.kind = "preference" as unknown as null;
    if (change === "unknown kind") value.items = [{ ...entry(), kind: "unknown" }];
    if (change === "duplicate") value.items = [entry(), { ...entry(), id }];
    return json(value);
  });
  expect((await api.searchRecords(session, selection, signal())).memory).toEqual({ state: "unavailable" });
});

it.each(["workspace", "mode", "lifetime", "hidden", "label", "execution", "sections", "state", "long label", "cursor"])("rejects a mismatched work %s", async change => {
  mock(path => {
    if (!path.endsWith("/notes/query")) return;
    const value = workPage() as Record<string, any>;
    if (change === "workspace") value.workspace_id = other;
    if (change === "mode") value.mode = "synthetic_notes_catalogue";
    if (change === "lifetime") value.valid_until = "2026-11-10T21:00:00Z";
    if (change === "hidden") value.pages.notes.items = [{ ...noteRow(), content_available: false }];
    if (change === "label") value.pages.notes.items = [{ ...noteRow(), label: "<script>" }];
    if (change === "execution") value.execution_allowed = true;
    if (change === "sections") value.pages.sources = { items: [], next_cursor: null };
    if (change === "state") value.pages.notes.items = [{ ...noteRow(), state: "forgotten" }];
    if (change === "long label") value.pages.notes.items = [{ ...noteRow(), label: "a".repeat(247) }];
    if (change === "cursor") value.pages.notes.next_cursor = later;
    return json(value);
  });
  expect((await api.searchRecords(session, selection, signal())).work).toEqual({ state: "unavailable" });
});

it("pages only the selected library", async () => {
  const fetch = mock(path => path === "/api/v1/memory/query" ? json({ ...memoryPage(id), items: [{ ...entry(), id: later }] }) : undefined);
  await api.searchPage(session, selection, "memory", id, signal());
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual({ scope: selection.scope, search: "Synthetic", after: id, limit: 25 });
});

it("does not accept aborted work or an unsafe workspace", async () => {
  const controller = new AbortController();
  mock();
  controller.abort();
  await expect(api.searchRecords(session, selection, controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  const fetch = mock();
  await expect(api.searchPage(session, { ...selection, workspace: "../../foreign" }, "work", null, signal())).rejects.toThrow();
  expect(fetch).not.toHaveBeenCalled();
});

const memoryTarget: api.MemoryTarget = { kind: "memory", id, owner_id: owner, scope: "member_a_private", revision: 1, created_at: now };
const current = () => ({ ...entry(), content: { text: "Current body" }, source_type: "manual", source_reference: "Synthetic reference", assessment: "confirmed", expires_at: null, expired: false, eligible_for_context: true });

it("rereads the current memory entry and rejects another identity", async () => {
  mock(() => json({ ...current(), revision: 2 }));
  expect((await api.readLibrarySource(session, memoryTarget, signal())).record).toMatchObject({ revision: 2 });
  mock(() => json({ ...current(), owner_id: other }));
  await expect(api.readLibrarySource(session, memoryTarget, signal())).rejects.toThrow();
});

it.each([401, 404, 410])("withdraws a memory source on %s", async status => {
  mock(() => new Response("private denial", { status }));
  await expect(api.readLibrarySource(session, memoryTarget, signal())).rejects.toBeInstanceOf(api.SearchDenied);
});

it("rereads the current work note and rejects a regressed revision", async () => {
  const inspection = { ...workFrame("synthetic_note_inspection"), payload_hash: "a".repeat(64), item: { id, workspace_id: workspace, policy_id: later, revision: 2, state: "draft", kind: "question", marker: "synthetic:Synthetic note", source_ids: [source], owner_id: null, due_at: null, retain_until: until, actor_id: owner, created_at: now, updated_at: now }, references: { sources: [{ id: source, label: "sample" }], owner: null, policy: { id: later, max_age_seconds: 3600 } } };
  const target: api.WorkTarget = { kind: "work", id, workspace, revision: 2 };
  const fetch = mock(() => json(inspection));
  expect((await api.readLibrarySource(session, target, signal())).kind).toBe("work");
  expect(fetch.mock.calls[0][0]).toBe(`/api/v1/work/workspaces/${workspace}/notes/${id}/inspect`);
  await expect(api.readLibrarySource(session, { ...target, revision: 3 }, signal())).rejects.toThrow();
});

it("maps a withdrawn workspace list to a search denial", async () => {
  mock(() => new Response("private denial", { status: 404 }));
  await expect(api.loadSearchWorkspaces(null, signal())).rejects.toBeInstanceOf(api.SearchDenied);
});
