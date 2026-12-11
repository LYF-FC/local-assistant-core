import type { Session } from "./api";
import * as tasks from "./tasks-api";
import * as documents from "./documents-api";
import * as memory from "./memory-api";
import * as notes from "./work-notes-api";
import * as calendars from "./calendars-api";
import * as routines from "./routines-api";
import { AttentionError, parseApprovalPage } from "./attention-api";
import { listWorkspaces, WorkError, type WorkPage } from "./work-api";

export type SearchKind = "task" | "document";
export type Library = SearchKind | "memory" | "work" | "calendar" | "routine" | "approval";
export type SearchSelection = { scope: tasks.TaskScope; query: string; workspace?: string | null };
export type SourceTarget = { kind: SearchKind; id: string; owner_id: string; scope: tasks.TaskScope; revision: number; created_at: string };
export type MemoryTarget = { kind: "memory"; id: string; owner_id: string; scope: tasks.TaskScope; revision: number; created_at: string };
export type WorkTarget = { kind: "work"; id: string; workspace: string; revision: number };
export type CalendarTarget = { kind: "calendar"; id: string; owner_id: string; scope: tasks.TaskScope; revision: number; created_at: string };
export type RoutineTarget = { kind: "routine"; id: string; owner_id: string; scope: tasks.TaskScope; revision: number; created_at: string };
// An approval hit is evidence only: it is never reread here, because the read returns the payload.
export type ApprovalTarget = { kind: "approval"; id: string; revision?: undefined };
export type LibraryTarget = MemoryTarget | WorkTarget | CalendarTarget | RoutineTarget;
export type SearchHit = { target: SourceTarget | LibraryTarget | ApprovalTarget; title: string; source: string; status: string };
export type SearchPage = { checkedAt: string; items: SearchHit[]; nextCursor: string | null; lifetimeMs?: number };
export type SearchSection = { state: "available"; page: SearchPage } | { state: "unavailable" } | { state: "not_searched" };
export type SearchResult = { selection: SearchSelection; startedAt: number; tasks: SearchSection; documents: SearchSection; memory: SearchSection; work: SearchSection; calendars: SearchSection; routines: SearchSection; approvals: SearchSection };
export type LibrarySource = { kind: "memory"; record: memory.ActiveMemory } | { kind: "work"; record: notes.Inspection } | { kind: "calendar"; record: calendars.Source & { data: calendars.Data } } | { kind: "routine"; record: routines.Routine & { data: routines.Data } };
export type CurrentSource = { kind: "task"; record: tasks.ActiveTask } | { kind: "document"; record: documents.Document };
export class SearchDenied extends Error { constructor(public status: number) { super("Search access is no longer available. Reload your session before searching again."); } }
function invalid(): never { throw new Error("Invalid search source or receipt"); }
const uuid = (v: unknown): v is string => typeof v === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v);
const date = (v: unknown): v is string => typeof v === "string" && v.length <= 40 && Number.isFinite(Date.parse(v));
export function validQuery(value: string): boolean { return value.trim().length > 0 && Array.from(value).length <= 160 && !/[\u0000-\u001f\u007f\ud800-\udfff]/u.test(value); }
function allowed(session: Session, scope: tasks.TaskScope) { if (!Object.hasOwn(tasks.taskScopes, scope) || !session.user.scopes.includes(scope)) throw new SearchDenied(403); }
function checked(value: string) { if (!date(value) || Date.parse(value) < Date.now() - 60000 || Date.parse(value) > Date.now() + 5000) invalid(); }
function owner(session: Session, row: { owner_id: string; scope: tasks.TaskScope; can_edit: boolean }, scope: tasks.TaskScope) {
  if (row.scope !== scope || (scope !== "household_shared" && row.owner_id !== session.user.id) || row.can_edit !== (row.owner_id === session.user.id)) invalid();
}
export function targetOf(source: CurrentSource): SourceTarget { const row = source.record; return { kind: source.kind, id: row.id, owner_id: row.owner_id, scope: row.scope, revision: row.revision, created_at: row.created_at }; }
function code(error: unknown): number | null { return error instanceof tasks.TaskError || error instanceof documents.DocumentError || error instanceof memory.MemoryError || error instanceof notes.NotesError || error instanceof WorkError || error instanceof calendars.CalendarError || error instanceof routines.RoutineError || error instanceof AttentionError || error instanceof SearchDenied ? error.status : null; }
function rejectDenial(error: unknown) { const status = code(error); if (status !== null && [401,403,404,410].includes(status)) throw new SearchDenied(status); }
const record = (v: unknown): Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v) ? v as Record<string, unknown> : invalid();
const revision = (v: unknown): number => Number.isSafeInteger(v) && (v as number) >= 1 ? v as number : invalid();
async function post(path: string, body: object, session: Session, signal: AbortSignal, failure: new (status: number) => Error): Promise<Record<string, unknown>> {
  const response = await fetch(path, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify(body) });
  if (!response.ok) throw new failure(response.status);
  return record(await response.json());
}
// Ordered unique IDs after the requested cursor; a next cursor must be the last row shown.
function paged(items: unknown, next: unknown, after: string | null): [Record<string, unknown>[], string | null] {
  if (!Array.isArray(items) || items.length > 25) invalid();
  let last = after ?? "";
  const rows = items.map(item => { const row = record(item); if (!uuid(row.id) || row.id <= last) invalid(); last = row.id; return row; });
  if (next !== null && (!rows.length || next !== last)) invalid();
  return [rows, next as string | null];
}
async function memoryPage(session: Session, selection: SearchSelection, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  const value = await post("/api/v1/memory/query", { scope: selection.scope, search: selection.query, after, limit: 25 }, session, signal, memory.MemoryError);
  const filters = record(value.filters), checkedAt = value.checked_at as string;
  if (value.schema_version !== 1 || value.mode !== "memory_search_page" || value.actor_id !== session.user.id || filters.scope !== selection.scope || filters.kind !== null || filters.search !== selection.query || filters.after !== after) invalid();
  checked(checkedAt);
  const [rows, nextCursor] = paged(value.items, value.next_cursor, after);
  return { checkedAt, nextCursor, items: rows.map(row => {
    if (!uuid(row.owner_id) || row.scope !== selection.scope || (selection.scope !== "household_shared" && row.owner_id !== session.user.id) || row.state !== "active" || typeof row.kind !== "string" || !Object.hasOwn(memory.memoryKinds, row.kind) || !date(row.created_at) || typeof row.title !== "string" || row.title.length > 160) invalid();
    return { target: { kind: "memory", id: row.id as string, owner_id: row.owner_id, scope: selection.scope, revision: revision(row.revision), created_at: row.created_at }, title: row.title, source: memory.memoryKinds[row.kind as memory.Kind], status: "Memory" };
  }) };
}
async function workPage(session: Session, selection: SearchSelection, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  const workspace = selection.workspace;
  if (!uuid(workspace)) invalid();
  const value = await post(`/api/v1/work/workspaces/${workspace}/notes/query`, { search: selection.query, after, limit: 25 }, session, signal, notes.NotesError);
  const checkedAt = value.checked_at as string, until = value.valid_until;
  checked(checkedAt);
  if (value.schema_version !== 1 || value.mode !== "synthetic_notes_search" || value.workspace_id !== workspace || value.model_invoked !== false || value.execution_allowed !== false || value.real_ingestion_allowed !== false || !date(until)) invalid();
  const lifetimeMs = Date.parse(until) - Date.parse(checkedAt);
  if (lifetimeMs <= 0 || lifetimeMs > 60000) invalid();
  const pages = record(value.pages), notePage = record(pages.notes);
  if (Object.keys(pages).length !== 1) invalid();
  const [rows, nextCursor] = paged(notePage.items, notePage.next_cursor, after);
  return { checkedAt, nextCursor, lifetimeMs, items: rows.map(row => {
    if (!["draft", "confirmed"].includes(row.state as string) || row.content_available !== true || typeof row.label !== "string" || !/^[a-zA-Z0-9 _.-]{1,246}$/.test(row.label)) invalid();
    return { target: { kind: "work", id: row.id as string, workspace, revision: revision(row.revision) }, title: row.label, source: "Synthetic Work note", status: `Work note · ${row.state}` };
  }) };
}
const bounded = (v: unknown, max: number): v is string => typeof v === "string" && v.length > 0 && Array.from(v).length <= max;
// The envelope shared by the calendar and routine searches: it must answer this query, now.
function searched(value: Record<string, unknown>, selection: SearchSelection, after: string | null) {
  if (value.schema_version !== 1 || value.scope !== selection.scope || value.search !== selection.query) invalid();
  const checkedAt = value.checked_at as string;
  checked(checkedAt);
  const [rows, nextCursor] = paged(value.items, value.next_cursor, after);
  return { checkedAt, rows, nextCursor };
}
function identified(session: Session, row: Record<string, unknown>, scope: tasks.TaskScope) {
  if (!uuid(row.owner_id) || !date(row.created_at)) invalid();
  owner(session, row as { owner_id: string; scope: tasks.TaskScope; can_edit: boolean }, scope);
  return { id: row.id as string, owner_id: row.owner_id, scope, revision: revision(row.revision), created_at: row.created_at };
}
async function calendarPage(session: Session, selection: SearchSelection, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  const value = await post("/api/v1/calendars/query", { scope: selection.scope, search: selection.query, after }, session, signal, calendars.CalendarError);
  const { checkedAt, rows, nextCursor } = searched(value, selection, after);
  return { checkedAt, nextCursor, items: rows.map(row => {
    const target = identified(session, row, selection.scope), matches = row.matches, count = row.match_count;
    if (row.state !== "active" || !bounded(row.label, 160) || !["setup_required", "ready", "offline", "failed"].includes(row.status as string) || !(row.fetched_at === null || date(row.fetched_at)) || !Number.isSafeInteger(count) || (count as number) < 1 || !Array.isArray(matches) || matches.length !== Math.min(count as number, 5)) invalid();
    const events = matches.map(item => {
      const event = record(item);
      if (!bounded(event.title, 160) || !["confirmed", "tentative", "cancelled"].includes(event.status as string) || !(event.starts === null || date(event.starts))) invalid();
      return `${event.title} (${event.status}, starts ${event.starts ?? "unknown"})`;
    });
    return { target: { kind: "calendar", ...target }, title: row.label, source: `${count} matching event${count === 1 ? "" : "s"}: ${events.join("; ")}`, status: `Calendar · ${calendarState(row)}` };
  }) };
}
// A provider source keeps the `status` and `fetched_at` it was created with: only `sync` says how fresh it is.
// The sync error code is checked but not shown, as in the Calendar view.
export function calendarState(row: { mode?: unknown; sync?: unknown; status?: unknown; fetched_at?: unknown }): string {
  if (row.mode === undefined && row.sync === undefined) return `${row.status} · fetched ${row.fetched_at ?? "never"}`;
  if (row.mode !== "provider") invalid();
  const sync = record(row.sync);
  if (!["never", "ok", "retry_wait", "failed", "blocked"].includes(sync.status as string) || !(sync.last_success_at === null || date(sync.last_success_at)) || !(sync.blocked_reason === null || bounded(sync.blocked_reason, 32)) || !(sync.last_error_code === null || bounded(sync.last_error_code, 32))) invalid();
  return `provider sync ${sync.status}${sync.blocked_reason ? ` (${sync.blocked_reason})` : ""} · last successful fetch ${sync.last_success_at ?? "never"}`;
}
async function routinePage(session: Session, selection: SearchSelection, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  const value = await post("/api/v1/routines/query", { scope: selection.scope, search: selection.query, after }, session, signal, routines.RoutineError);
  const { checkedAt, rows, nextCursor } = searched(value, selection, after);
  return { checkedAt, nextCursor, items: rows.map(row => {
    const target = identified(session, row, selection.scope);
    if (!["active", "paused", "finished", "blocked"].includes(row.state as string) || !bounded(row.title, 160) || !(row.next_at === null || date(row.next_at))) invalid();
    return { target: { kind: "routine", ...target }, title: row.title, source: `Next occurrence: ${row.next_at ?? "none scheduled"}`, status: `Routine · ${row.state}` };
  }) };
}
async function approvalPage(session: Session, selection: SearchSelection, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  const { search, ...listed } = await post("/api/v1/approvals/query", { scope: selection.scope, search: selection.query, after }, session, signal, AttentionError);
  if (search !== selection.query) invalid();
  const page = parseApprovalPage(listed, selection.scope, after);
  checked(page.checked_at);
  return { checkedAt: page.checked_at, nextCursor: page.next_cursor, items: page.items.map(row => ({ target: { kind: "approval", id: row.id }, title: row.action_type, source: `Requested ${row.requested_at} by ${row.requested_by_you ? "you" : "another member"} · expires ${row.expires_at}`, status: "Approval · pending" })) };
}
export async function loadSearchWorkspaces(after: string | null, signal: AbortSignal): Promise<WorkPage> {
  try { return await listWorkspaces(after, signal); } catch (error) { rejectDenial(error); throw error; }
}
export async function searchPage(session: Session, selection: SearchSelection, kind: Library, after: string | null, signal: AbortSignal): Promise<SearchPage> {
  allowed(session, selection.scope);
  if (!validQuery(selection.query) || (after !== null && !uuid(after))) invalid();
  try {
    if (kind === "memory") return await memoryPage(session, selection, after, signal);
    if (kind === "calendar") return await calendarPage(session, selection, after, signal);
    if (kind === "routine") return await routinePage(session, selection, after, signal);
    if (kind === "approval") return await approvalPage(session, selection, after, signal);
    if (kind === "work") {
      // A 404 from the Work query means "this workspace is not searchable", not a withdrawn session:
      // only the Work section becomes unavailable. 401, 403 and 410 still withdraw the whole search.
      try { return await workPage(session, selection, after, signal); } catch (error) { if (error instanceof notes.NotesError && error.status === 404) throw new Error("Work workspace is not searchable"); throw error; }
    }
    if (kind === "task") {
      const page = await tasks.listTasks({ scope: selection.scope, search: selection.query, status: "all", due: "all", after }, session.csrfToken, signal);
      checked(page.checked_at);
      page.items.forEach(row => owner(session, row, selection.scope));
      return { checkedAt: page.checked_at, nextCursor: page.next_cursor, items: page.items.map(row => ({ target: targetOf({ kind, record: row }), title: row.title, source: row.source_reference, status: `Task · ${row.status}` })) };
    }
    if (kind !== "document") invalid();
    const page = await documents.list({ scope: selection.scope, search: selection.query, reviewed_only: false, after }, session.csrfToken, signal);
    checked(page.checked_at);
    if (page.actor_id !== session.user.id) invalid();
    page.items.forEach(row => { owner(session, row, selection.scope); if (row.state !== "active") invalid(); });
    return { checkedAt: page.checked_at, nextCursor: page.next_cursor, items: page.items.map(row => ({ target: targetOf({ kind, record: row }), title: row.title!, source: row.source_reference!, status: `Document · ${row.reviewed ? "reviewed text" : "text review needed"}${row.extraction && row.extraction.status !== "ready" ? ` · extraction ${row.extraction.status}` : ""}` })) };
  } catch (error) { rejectDenial(error); throw error; }
}
export async function searchRecords(session: Session, selection: SearchSelection, signal: AbortSignal): Promise<SearchResult> {
  allowed(session, selection.scope);
  if (!validQuery(selection.query)) invalid();
  const startedAt = Date.now();
  const libraries: Library[] = ["task", "document", "memory", ...(selection.workspace ? ["work" as const] : []), "calendar", "routine", "approval"];
  const results = await Promise.allSettled(libraries.map(kind => searchPage(session, selection, kind, null, signal)));
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  for (const result of results) if (result.status === "rejected") rejectDenial(result.reason);
  const section = (kind: Library): SearchSection => { const result = results[libraries.indexOf(kind)]; return result === undefined ? { state: "not_searched" } : result.status === "fulfilled" ? { state: "available", page: result.value } : { state: "unavailable" }; };
  return { selection: { ...selection }, startedAt, tasks: section("task"), documents: section("document"), memory: section("memory"), work: section("work"), calendars: section("calendar"), routines: section("routine"), approvals: section("approval") };
}
export async function readLibrarySource(session: Session, target: LibraryTarget, signal: AbortSignal): Promise<LibrarySource> {
  if (!uuid(target.id) || !Number.isSafeInteger(target.revision) || target.revision < 1) invalid();
  try {
    if (target.kind === "work") {
      if (!uuid(target.workspace)) invalid();
      const inspection = await notes.inspect(target.workspace, target.id, session, signal);
      checked(inspection.checked_at);
      if (inspection.item.revision < target.revision) invalid();
      return { kind: "work", record: inspection };
    }
    allowed(session, target.scope);
    if (target.kind === "calendar" || target.kind === "routine") {
      if (!uuid(target.owner_id) || !date(target.created_at) || (target.scope !== "household_shared" && target.owner_id !== session.user.id)) invalid();
      // Both clients check the identity of the answer against the row they are given.
      const row = target.kind === "calendar"
        ? await calendars.sourceAction({ ...target, state: "active", updated_at: target.created_at, can_edit: false }, "read", session.csrfToken, signal)
        : await routines.action({ ...target, delegate_id: null, state: "active", changes: 0, position: 0, next_at: null, data: null, updated_at: target.created_at, can_edit: false }, "read", session.csrfToken, signal);
      if (row.state === "forgotten") throw new SearchDenied(410);
      owner(session, row, target.scope);
      if (row.created_at !== target.created_at || row.revision < target.revision || !row.data) invalid();
      return { kind: target.kind, record: row } as LibrarySource;
    }
    if (target.kind !== "memory" || !uuid(target.owner_id) || !date(target.created_at) || (target.scope !== "household_shared" && target.owner_id !== session.user.id)) invalid();
    const entry = await memory.readMemory(target.id, false, signal);
    if (entry.state === "forgotten") throw new SearchDenied(410);
    if (entry.id !== target.id || entry.owner_id !== target.owner_id || entry.scope !== target.scope || entry.created_at !== target.created_at || entry.revision < target.revision) invalid();
    return { kind: "memory", record: entry };
  } catch (error) { rejectDenial(error); throw error; }
}
export async function readSearchSource(session: Session, target: SourceTarget, signal: AbortSignal, includeDocumentBody = false): Promise<CurrentSource> {
  allowed(session, target.scope);
  if (!["task", "document"].includes(target.kind) || !uuid(target.id) || !uuid(target.owner_id) || !Number.isSafeInteger(target.revision) || target.revision < 1 || !date(target.created_at) || (target.scope !== "household_shared" && target.owner_id !== session.user.id)) invalid();
  const response = await fetch(`/api/v1/${target.kind === "task" ? "tasks" : "documents"}/${target.id}/read`, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: target.scope }) });
  if (!response.ok) { if ([401,403,404,410].includes(response.status)) throw new SearchDenied(response.status); throw new Error("Current source unavailable"); }
  const value: unknown = await response.json();
  const row = target.kind === "task" ? tasks.parseTask(value) : documents.parseDocument(value, true);
  if (row.state === "forgotten") throw new SearchDenied(410);
  owner(session, row, target.scope);
  if (row.id !== target.id || row.owner_id !== target.owner_id || row.created_at !== target.created_at || row.revision < target.revision) invalid();
  if (target.kind === "task") return { kind: "task", record: row as tasks.ActiveTask };
  if (includeDocumentBody) return { kind: "document", record: row as documents.Document };
  // Existing read receipt includes the body; neither search state nor navigation retains it.
  const { content_text: _body, ...metadata } = row as documents.Document;
  return { kind: "document", record: metadata };
}
