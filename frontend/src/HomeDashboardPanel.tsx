import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Session } from "./api";
import { displayTimezone, eventFreshness, eventMarks, limitNotes, localDay, routineNote, sourceNote } from "./daily-overview";
import { canSearch, EXPIRED_NOTE, expired, FAILURE_KEYS, FAILURE_LABEL, failureText, hasInfrastructure, HomeDenied, IDLE_NOTE, loadHome, PREVIEW, recordScopes, searchHandoff, type Home, type HomeTarget, type SearchHandoff } from "./home-dashboard";
import { labels, stateLabels } from "./OperationsPanel";
import { assigneeText, taskScopes, type TaskScope } from "./tasks-api";

const lead = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

export default function HomeDashboardPanel({ session, onUnauthorized, onOpen, onSearch }: { session: Session; onUnauthorized: () => void; onOpen: (target: HomeTarget) => void; onSearch: (handoff: SearchHandoff) => void }) {
  const scopes = recordScopes(session);
  const [scope, setScope] = useState<TaskScope>(scopes[0] ?? "household_shared"), [query, setQuery] = useState("");
  const [data, setData] = useState<Home | null>(null), [busy, setBusy] = useState(false), [note, setNote] = useState(IDLE_NOTE), [message, setMessage] = useState("");
  const pending = useRef<AbortController | null>(null), generation = useRef(0), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function clear(why: string, eraseQuery = false) {
    ++generation.current;
    pending.current?.abort();
    clearTimeout(timer.current);
    setData(null); setBusy(false); setNote(why); setMessage(why === IDLE_NOTE ? "Choose a scope, then refresh Home. Nothing is read until you do." : why);
    if (eraseQuery) setQuery("");
  }
  async function refresh() {
    clear("");
    if ((scopes.length ? !scopes.includes(scope) : !hasInfrastructure(session)) || document.hidden) return;
    const controller = new AbortController(), id = ++generation.current;
    pending.current = controller;
    setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED_NOTE, true), 60_000);
    try {
      const result = await loadHome(session, scopes.length ? scope : null, controller.signal);
      if (controller.signal.aborted || id !== generation.current) return;
      const wait = result.expiresAt - Date.now();
      if (wait <= 0) { clear(EXPIRED_NOTE, true); return; }
      clearTimeout(timer.current); timer.current = setTimeout(() => clear(EXPIRED_NOTE, true), wait);
      setData(result); setMessage("Home loaded. Each widget was read separately and they are not one consistent snapshot.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clearTimeout(timer.current); setData(null);
      if (error instanceof HomeDenied) { clear(error.message, true); if (error.status === 401) onUnauthorized(); }
      else { setNote("Home unavailable. Refresh Home to try again."); setMessage("Home unavailable. Refresh Home to try again."); }
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE_NOTE, true);
    setScope(current => (session.user.scopes.includes(current) ? current : scopes[0] ?? "household_shared"));
    const hidden = () => { if (document.hidden) clear("Home hidden. Refresh Home when you return.", true); };
    document.addEventListener("visibilitychange", hidden);
    return () => { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); document.removeEventListener("visibilitychange", hidden); };
  }, [session.csrfToken, session.user.id, membership]);
  function open(target: HomeTarget) {
    if (data && (expired(data) || document.hidden || (data.scope !== null && !session.user.scopes.includes(data.scope)))) { clear(EXPIRED_NOTE, true); return; }
    if (target.type === "view" && target.view === "operations" && !hasInfrastructure(session)) return;
    onOpen(target);
  }
  function search(event: FormEvent) {
    event.preventDefault();
    if (data && (expired(data) || document.hidden)) { clear(EXPIRED_NOTE, true); return; }
    const handoff = searchHandoff(session, scope, query);
    if (!handoff) { setMessage("Enter printable keywords, at most 160 characters."); return; }
    setQuery(""); onSearch(handoff);
  }
  const link = (name: string, target: HomeTarget) => <button type="button" onClick={() => open(target)}>{name}</button>;
  const day = data?.day ?? localDay(), timezone = data?.timezone ?? displayTimezone();
  // A widget with no data says why: not read yet, expired, hidden, or this source failed.
  const frame = (title: string, body: ReactNode, action: ReactNode, needsScope = true) => <section className="memory-detail" aria-label={title}><h3>{title}</h3>{needsScope && !scopes.length ? <p>No supported record scope is granted to this account; nothing is read for this widget.</p> : body}<div className="memory-actions">{needsScope && !scopes.length ? null : action}</div></section>;
  const idle = <p>{note || "Loading…"}</p>;
  const agenda = data?.agenda, approvals = data?.approvals, reminders = data?.reminders, infra = data?.infra;
  return <section className="memory-panel home-dashboard" aria-label="Home dashboard">
    <h2>Home</h2>
    <p>One granted scope at a time. This view only reads and links: it cannot approve, reject, cancel, snooze, acknowledge, retry, file, send or complete anything. In-app records only; no live provider, external delivery or infrastructure health is checked except where the infrastructure widget says so.</p>
    {!scopes.length ? <p>No supported record scope is currently granted. Only the infrastructure widget can be read, and only for a technical administrator.</p> : <div className="overview-selection"><label>Home scope<select value={scope} onChange={event => { clear("Scope changed. Refresh Home to read current records.", true); setScope(event.target.value as TaskScope); }}>{scopes.map(value => <option key={value} value={value}>{taskScopes[value]}</option>)}</select></label></div>}
    <div className="memory-actions"><button disabled={busy || (!scopes.length && !hasInfrastructure(session))} onClick={() => void refresh()}>{busy ? "Loading Home…" : "Refresh Home"}</button></div>
    <p role="status">{message}</p>
    {data && <p className="hint">Reads started {new Date(data.startedAt).toISOString()}. Expires {new Date(data.expiresAt).toISOString()}. Each widget shows its own read time. First pages only: nothing here is a complete count.</p>}
    <div className="overview-grid">
      {frame("Agenda",
        !agenda ? idle : agenda.state === "unavailable" ? <p>Agenda unavailable. No empty-day or task-count claim can be made.</p> : (() => {
          const briefing = agenda.data;
          return <>
            <p>{briefing.day} · {briefing.timezone}. {briefing.notice} Read {agenda.readAt}.</p>
            {limitNotes(briefing).map(text => <p key={text}>{text}</p>)}
            {!briefing.calendars.length && <p>No calendar source is shown. This does not establish a free day.</p>}
            <ul>{briefing.calendars.map(row => <li key={row.id}>{row.label}{row.mode === "provider" ? " (synchronized)" : ""}: {sourceNote(row)}</li>)}</ul>
            <h4>Calendar occurrences shown: {briefing.events.length}</h4>
            {!briefing.events.length && <p>No occurrences in this bounded response. Check source coverage and freshness.</p>}
            <ul>{briefing.events.slice(0, PREVIEW).map(row => <li key={row.id}><strong>{row.title}</strong> · {row.kind === "timed" ? `${row.start}–${row.end}` : `${row.start_date}–${row.end_date} (end exclusive)`}. Source: {row.source_label}. {row.status === "tentative" ? "Tentative. " : ""}{eventFreshness(row)}{row.possible_conflict ? "Possible calendar overlap. " : ""}{eventMarks(row)}</li>)}</ul>
            {briefing.events.length > PREVIEW && <p>{briefing.events.length - PREVIEW} more shown in Calendar and briefing.</p>}
            {briefing.routines && <p>Routine occurrences recorded for this day: {briefing.routines.length}. {briefing.routines.slice(0, PREVIEW).map(row => `${row.title}: ${routineNote(row)}`).join(" ")}</p>}
            <h4>Open due tasks shown: {briefing.tasks.length}</h4>
            <ul>{briefing.tasks.slice(0, PREVIEW).map(row => <li key={row.id}>{row.title} · {row.overdue ? "Overdue before this day" : "Due in this day"} · {row.due_at}. {assigneeText(row, session.user.id)}</li>)}</ul>
            {briefing.tasks.length > PREVIEW && <p>{briefing.tasks.length - PREVIEW} more shown in Calendar and briefing.</p>}
          </>;
        })(),
        link("Open agenda in Calendar and briefing", { type: "destination", destination: { view: "calendar", selection: { scope, day, timezone } } }))}
      {frame("Pending approvals",
        !approvals ? idle : approvals.state === "unavailable" ? <p>Pending approvals unavailable. This is not an empty result.</p> : <>
          <p>{lead(approvals.data.items.length, "pending approval")} on the first page. Read {approvals.readAt}.{approvals.data.more && " More pending approvals exist than are shown; this is not a complete count."}</p>
          {!approvals.data.items.length && <p>None in this first page.</p>}
          <ul>{approvals.data.items.slice(0, PREVIEW).map(row => <li key={row.id}><strong>Approval request ({row.action_type})</strong> · Awaiting a decision · {row.requested_by_you ? "Requested by you" : "Requested by another member of this scope"}. Requested {row.requested_at}. Expires {row.expires_at}.</li>)}</ul>
          {approvals.data.items.length > PREVIEW && <p>{approvals.data.items.length - PREVIEW} more on this page are listed in Approvals.</p>}
          <p className="hint">Shown for awareness only; the stored status may change before it is opened. Decisions are made in the Approvals view.</p>
        </>,
        link("Open Approvals view", { type: "view", view: "approvals" }))}
      {frame("Reminders",
        !reminders ? idle : reminders.state === "unavailable" ? <p>Reminders unavailable. Delivery state is unknown.</p> : <>
          <p>First page: {reminders.data.examined} records examined; {reminders.data.active.length} scheduled or delivered. Only your own reminders are included, even in a shared scope. Read {reminders.readAt}.</p>
          <p>{reminders.data.enabled ? "In-app delivery preference enabled; this does not prove a worker is running." : "In-app delivery paused by your preference."} No external notification is implied.</p>
          {reminders.data.more && <p>More reminder records exist. This is not a complete pending count.</p>}
          {!reminders.data.active.length && <p>No scheduled or delivered reminder is shown on this page; other pages or current changes may differ.</p>}
          <ul>{reminders.data.active.slice(0, PREVIEW).map(({ reminder, task }) => <li key={reminder.id}>{task.state === "active" ? task.title : "Task no longer available"}: {reminder.state === "delivered" ? "Delivered in-app; awaiting acknowledgement" : "Scheduled; delivery not confirmed"}. {reminder.next_attempt_at ? `Next eligible attempt: ${reminder.next_attempt_at}.` : ""}</li>)}</ul>
          {reminders.data.active.length > PREVIEW && <p>{reminders.data.active.length - PREVIEW} more on this page are listed in My reminders.</p>}
        </>,
        link("Open my scoped reminders", { type: "destination", destination: { view: "reminders", scope } }))}
      {frame("Failures",
        !data ? idle : <ul>{FAILURE_KEYS.map(key => <li key={key}><strong>{FAILURE_LABEL[key]}</strong>: {failureText(data.failures[key])}</li>)}</ul>,
        <>{data && <p className="hint">Unconfirmed means the outcome is not known; it is not a failure and not a success. Records and retries are in the Attention inbox.</p>}{link("Open Attention inbox", { type: "view", view: "inbox" })}</>)}
      {frame("Authorized search",
        !canSearch(session) ? <p>Search is not available for this account: it has no household or member record scope.</p> : <form onSubmit={search}>
          <p>Enter keywords to continue in Search records for {taskScopes[scope]}. Nothing is searched from here and no result is shown here.</p>
          <label>Home search keywords<input maxLength={320} value={query} onChange={event => setQuery(event.target.value)} /></label>
          <button disabled={!scopes.length}>Search from Home</button>
        </form>, null, false)}
      {frame("Infrastructure status",
        !hasInfrastructure(session) ? <p>Not available for this account. Infrastructure observations need the technical administrator role; none is requested and no health is inferred.</p>
          : !infra ? idle : infra.state === "unavailable" ? <p>Infrastructure observations unavailable. No system health is inferred.</p> : infra.state === "available" ? <>
            <p>Checked {infra.data.checked_at}. Valid no later than {infra.data.valid_until}.</p>
            <ul>{infra.data.components.map(row => <li key={row.key}><strong>{labels[row.key]}</strong>: {stateLabels[row.state]}</li>)}</ul>
            <p>Configuration is not reachability or integrity. Unknown does not mean healthy; independent alerts and actual host and recovery checks remain required.</p>
          </> : idle,
        hasInfrastructure(session) ? link("Open Operations overview", { type: "view", view: "operations" }) : null, false)}
    </div>
  </section>;
}
