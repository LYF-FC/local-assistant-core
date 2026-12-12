import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Session } from "./api";
import { taskScopes, type TaskScope } from "./tasks-api";
import { ContentView } from "./MemoryContent";
import type { WorkPage } from "./work-api";
import { calendarState, loadSearchWorkspaces,readLibrarySource, readSearchSource, SearchDenied, searchPage, searchRecords, targetOf, validQuery, type CurrentSource, type Library, type LibrarySource, type SearchHit, type SearchResult, type SearchSelection, type SearchSection, type SourceTarget } from "./record-search";

const libraries = {
  task: { key: "tasks", label: "Task", noun: "task" },
  document: { key: "documents", label: "Document", noun: "document" },
  memory: { key: "memory", label: "Memory", noun: "memory" },
  work: { key: "work", label: "Work note", noun: "work note" },
  calendar: { key: "calendars", label: "Calendar", noun: "calendar" },
  routine: { key: "routines", label: "Routine", noun: "routine" },
  approval: { key: "approvals", label: "Approval", noun: "approval" },
} as const;

export default function RecordSearchPanel({ session, onUnauthorized, onOpen, initialQuery, initialScope }: { session: Session; onUnauthorized: () => void; onOpen: (target: SourceTarget) => void; initialQuery?: string; initialScope?: TaskScope }) {
  const scopes = session.user.scopes.filter((scope): scope is TaskScope => Object.hasOwn(taskScopes, scope));
  const [scope, setScope] = useState<TaskScope>(scopes[0] ?? "household_shared"), [query, setQuery] = useState(""), [data, setData] = useState<SearchResult | null>(null), [source, setSource] = useState<CurrentSource | LibrarySource | null>(null), [workspaces, setWorkspaces] = useState<WorkPage | null>(null), [workspace, setWorkspace] = useState(""), [busy, setBusy] = useState(false), [message, setMessage] = useState("Choose one granted scope and enter keywords."), [until, setUntil] = useState<number | null>(null);
  const pending = useRef<AbortController | null>(null), generation = useRef(0), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); setBusy(false); }
  function clear(note: string, eraseQuery = false) { cancel(); setData(null); setSource(null); setUntil(null); if (eraseQuery) setQuery(""); setMessage(note); }
  function forgetWorkspaces() { setWorkspaces(null); setWorkspace(""); }
  function arm(end: number) { clearTimeout(timer.current); setUntil(end); timer.current = setTimeout(() => { clear("Search expired. Enter keywords and search again.", true); forgetWorkspaces(); }, Math.max(0, end - Date.now())); }
  // Work labels may expire before the search does; the shorter deadline then applies to everything.
  function shorten(end: number, started: number, lifetime: number | undefined) { if (lifetime !== undefined && started + lifetime < end) arm(started + lifetime); }
  async function run<T>(end: number, operation: (signal: AbortSignal) => Promise<T>, accept: (value: T) => void) {
    cancel(); setMessage("");
    if (document.hidden || !scopes.includes(scope) || Date.now() >= end) { clear("Search unavailable or expired. Search again explicitly.", true); return; }
    const controller = new AbortController(), id = ++generation.current; pending.current = controller; setBusy(true); arm(end);
    try {
      const value = await operation(controller.signal);
      if (controller.signal.aborted || id !== generation.current || document.hidden || Date.now() >= end) return;
      accept(value);
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof SearchDenied ? error.message : "Search source unavailable or invalid. Search again explicitly.", error instanceof SearchDenied);
      if (error instanceof SearchDenied) forgetWorkspaces(); else arm(end);
      if (error instanceof SearchDenied && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  function submit(event: FormEvent) {
    event.preventDefault(); clear("");
    if (!validQuery(query)) { setMessage("Enter printable keywords, at most 160 characters."); arm(Date.now() + 60000); return; }
    const selection: SearchSelection = { scope, query: query.trim(), workspace: workspace || null }, end = Date.now() + 60000;
    void run(end, signal => searchRecords(session, selection, signal), value => { setData(value); setMessage("Search checked separately in each library. Select a result to read its current source."); if (value.work.state === "available") shorten(end, value.startedAt, value.work.page.lifetimeMs); });
  }
  function next(kind: Library) {
    if (!data || !until) return;
    const key = libraries[kind].key, section = data[key];
    if (section.state !== "available" || section.page.nextCursor === null) return;
    const saved = data, started = Date.now(); setSource(null); setData({ ...saved, [key]: { state: "unavailable" } });
    void run(until, async signal => { try { return { state: "available", page: await searchPage(session, saved.selection, kind, section.page.nextCursor, signal) } as SearchSection; } catch (error) { if (error instanceof SearchDenied || signal.aborted) throw error; return { state: "unavailable" } as SearchSection; } }, value => { setData({ ...saved, [key]: value }); setMessage("Only the selected library page changed. The original search deadline still applies."); if (kind === "work" && value.state === "available") shorten(until, started, value.page.lifetimeMs); });
  }
  function read(target: Exclude<SearchHit["target"], { kind: "approval" }>) {
    if (!data || !until) return;
    const started = Date.now(); setSource(null);
    void run<CurrentSource | LibrarySource>(until, signal => target.kind === "memory" || target.kind === "work" || target.kind === "calendar" || target.kind === "routine" ? readLibrarySource(session, target, signal) : readSearchSource(session, target, signal), value => { setSource(value); setMessage("Current source reread. A changed record can differ from the earlier match."); if (value.kind === "work") shorten(until, started, Date.parse(value.record.valid_until) - Date.parse(value.record.checked_at)); });
  }
  function loadWorkspaces(after: string | null) {
    clear("Choose a Work workspace, then search explicitly."); forgetWorkspaces();
    void run(Date.now() + 60000, signal => loadSearchWorkspaces(after, signal), value => { setWorkspaces(value); setMessage("Choose a Work workspace, then search explicitly."); });
  }
  function open() {
    if (source && source.kind !== "task" && source.kind !== "document") return;
    if (!source || !until || Date.now() >= until || document.hidden) { clear("Search expired. Search again.", true); return; }
    const target = targetOf(source); clear("", true); onOpen(target);
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear("Choose one granted scope and enter keywords.", true); forgetWorkspaces(); setScope(initialScope && scopes.includes(initialScope) ? initialScope : scopes[0] ?? "household_shared");
    // Hand-off from Home: prefill only. The person runs the search, so it keeps its own deadline and explicit submit.
    if (initialQuery && validQuery(initialQuery)) { setQuery(initialQuery); setMessage("Keywords were carried over from Home and have not been searched. Press Search records to run them."); arm(Date.now() + 60000); }
    const hidden = () => { if (document.hidden) { clear("Search hidden. Search again when you return.", true); forgetWorkspaces(); } };
    document.addEventListener("visibilitychange", hidden);
    return () => { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  function results(kind: Library, section: SearchSection) {
    const { label, noun } = libraries[kind];
    return <section aria-label={`${label} search results`}><h3>{label} results — one page</h3>{section.state === "not_searched" ? <p>Work not searched: no workspace was chosen. This is not an empty result.</p> : section.state === "unavailable" ? <p>{label} search unavailable. This is not an empty result.</p> : <><p>{section.page.items.length} shown, at most 25. {section.page.nextCursor ? "More matching records exist; request the next page explicitly." : "No additional page reported for this library query."} Checked {section.page.checkedAt}.</p><ul>{section.page.items.map(({ target, title, status, source }) => <li key={target.id}>{target.kind === "approval" ? <p>Pending approval: {title}. Review it in the Approvals view.</p> : <button disabled={busy} onClick={() => read(target)}>Read current {noun}: {title}</button>}<p>{status}{target.revision === undefined ? "" : ` · revision ${target.revision}`} · {source}</p></li>)}</ul>{section.page.nextCursor && <button disabled={busy} onClick={() => next(kind)}>Next {noun} search page</button>}</>}</section>;
  }
  function preview(current: CurrentSource | LibrarySource) {
    if (current.kind === "memory") {
      const record = current.record;
      return <><h3>{record.title}</h3><p>memory · revision {record.revision} · {record.id} · {taskScopes[record.scope as TaskScope]}</p><p>Source: {record.source_reference} · {record.assessment}</p><ContentView value={record.content} /><p>Read-only here. Use the Memory view for history, corrections or forgetting.</p></>;
    }
    if (current.kind === "work") {
      const { item, references } = current.record;
      return <><h3>{item.marker.slice(10)}</h3><p>work note · {item.kind} · {item.state} · revision {item.revision} · {item.id}</p><p>Sources: {references.sources.map(s => s.label).join(", ") || "None selected"}</p><p>Owner: {references.owner?.label ?? (item.owner_id ? "Previous owner unavailable" : "Unknown")} · Due: {item.due_at ?? "Unknown"} · Expiry: {item.retain_until}</p><p>Read-only here. Use Work Companion for confirmation, corrections or forgetting.</p></>;
    }
    if (current.kind === "routine") {
      const record = current.record, values = record.data.values;
      return <><h3>{values.title}</h3><p>routine · {record.state} · revision {record.revision} · {record.id} · {taskScopes[record.scope]}</p><p>{values.details}</p><p>Source: {values.source_reference}</p><p>{values.frequency} at {values.local_time} {values.timezone} · {values.starts_on} to {values.ends_on} · Next: {record.next_at ?? "none scheduled"}</p><p>Read-only here. Use the Routines view to change, pause or forget it.</p></>;
    }
    if (current.kind === "calendar") {
      const record = current.record, { label, status, window } = record.data;
      const synced = record.mode === "provider";
      return <><h3>{label}</h3><p>calendar source · {synced ? calendarState(record) : status} · revision {record.revision} · {record.id} · {taskScopes[record.scope]}</p>{synced ? <p>Synchronized events are not listed in this preview. The Calendar view's daily agenda shows them.</p> : window ?<><p>Snapshot fetched {window.fetched_at}; covers {window.start_date} to {window.end_date}.</p><ul>{window.events.map(event => <li key={JSON.stringify([event.uid, event.recurrence_id])}>{event.title} · {event.status} · {event.kind === "timed" ? event.start : event.start_date}{event.description && ` · ${event.description}`}</li>)}</ul></> : <p>No stored snapshot to show here. Open the Calendar view for this source.</p>}<p>Read-only here. Use the Calendar view to import, export or forget it.</p></>;
    }
    return <><h3>{current.record.title}</h3><p>{current.kind} · revision {current.record.revision} · {current.record.id} · {taskScopes[current.record.scope]}</p><p>Source: {current.record.source_reference}</p>{current.kind === "task" ? <><p>Status: {current.record.status} · Due: {current.record.due_at ?? "Unknown"}</p><p>{current.record.details}</p></> : <><p>{current.record.reviewed ? "Reviewed text" : "Text review needed"} · {current.record.filename}</p><p>Original hash: {current.record.sha256}. Text origin: {current.record.text_origin}. Extracted lines: {current.record.line_count}.</p>{current.record.extraction && <p>Extraction: {current.record.extraction.status}.</p>}<p>Original and extracted bodies are not retained in this preview. Open the document to inspect authorized lines.</p></>}<p>{current.record.can_edit ? "You own this record; edits remain in its source view." : "Read-only shared record; creator review is required."}</p><button disabled={busy} onClick={open}>Open full {current.kind} record</button></>;
  }
  return <section className="memory-panel record-search-panel" aria-label="Scoped record search"><h2>Search local records</h2><p>Search one granted scope at a time. Tasks match title/details across all statuses; documents match title/extracted text, including unreviewed text; memory matches title, content and entry type of current entries; Work matches note text in one chosen workspace; calendars match event titles and descriptions; routines match title and details; pending approvals match their action type only, never the payload. This is literal keyword search, with separate library pages and no combined rank or global count.</p><p>Finance, notifications and other libraries are not searched here. No model, automatic action or source-link fetch.</p><p role="status">{message}</p>
    {!scopes.length ? <p>No supported search scope is currently granted.</p> : <><form onSubmit={submit}><label>Search scope<select aria-label="Search scope" value={scope} onChange={e => { clear("Scope changed. Enter keywords again.", true); setScope(e.target.value as TaskScope); }}>{scopes.map(s => <option key={s} value={s}>{taskScopes[s]}</option>)}</select></label><label>Keywords<input aria-label="Search keywords" maxLength={320} value={query} onChange={e => { clear("Query changed. Search explicitly."); setQuery(e.target.value); arm(Date.now() + 60000); }} required/></label><button disabled={busy}>Search records</button></form>
      <div><button type="button" disabled={busy} onClick={() => loadWorkspaces(null)}>Load Work workspaces</button>{workspaces && (workspaces.items.length ? <label>Work workspace<select aria-label="Work workspace" value={workspace} onChange={e => { clear("Workspace changed. Search explicitly."); setWorkspace(e.target.value); }}><option value="">Do not search Work</option>{workspaces.items.map(w => <option key={w.id} value={w.id}>{w.slug}</option>)}</select></label> : <p>No active Work workspaces are assigned to your account.</p>)}{workspaces?.next_cursor && <button type="button" disabled={busy} onClick={() => loadWorkspaces(workspaces.next_cursor)}>Next Work workspaces</button>}</div>
      <p>Queries, results and current-source previews clear within 60 seconds, on hidden tab or when you leave. Paging and source reads do not extend the original deadline. {until ? `Privacy deadline: ${new Date(until).toLocaleTimeString()}.` : ""}</p></>}
    {data && <><p>Checked query: {data.selection.query} · {taskScopes[data.selection.scope]}. A failed library and later pages are not included in shown counts.</p>{results("task", data.tasks)}{results("document", data.documents)}{results("memory", data.memory)}{results("work", data.work)}{results("calendar", data.calendars)}{results("routine", data.routines)}{results("approval", data.approvals)}</>}
    {source && <article className="memory-detail" aria-label="Current search source">{preview(source)}</article>}
  </section>;
}
