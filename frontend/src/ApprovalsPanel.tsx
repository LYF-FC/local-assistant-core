import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { available, decide, DENIED_TEXT, exactlyDisplayable, isDenial, listApprovals, pastExpiry, readApproval, statusOf, UNCONFIRMED_TEXT, UNREADABLE_TEXT, type ApprovalItem, type ApprovalRecord, type Operation } from "./approvals-api";
import { taskScopes, type TaskScope } from "./tasks-api";

export type ApprovalTarget = { scope: TaskScope; id: string };
const IDLE = "Choose a scope, then load pending approvals.";
const LABEL: Record<Operation, string> = { approve: "Approve", reject: "Reject", cancel: "Cancel request" };
const CONFIRM: Record<Operation, string> = { approve: "Confirm approval", reject: "Confirm rejection", cancel: "Confirm cancellation" };
type Listing = { items: ApprovalItem[]; cursor: string | null; checkedAt: string };

export default function ApprovalsPanel({ session, onUnauthorized, target }: { session: Session; onUnauthorized: () => void; target?: ApprovalTarget }) {
  const scopes = session.user.scopes.filter((value): value is TaskScope => Object.hasOwn(taskScopes, value));
  const [scope, setScope] = useState<TaskScope>(target && scopes.includes(target.scope) ? target.scope : scopes[0] ?? "household_shared");
  const [listing, setListing] = useState<Listing | null>(null), [selected, setSelected] = useState<ApprovalRecord | null>(null);
  const [confirming, setConfirming] = useState<Operation | null>(null), [locked, setLocked] = useState(false);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE), [, setTick] = useState(0);
  const pending = useRef<AbortController | null>(null), generation = useRef(0), acting = useRef(false);

  function stop() { ++generation.current; pending.current?.abort(); setBusy(false); }
  function closeDetail() { setSelected(null); setConfirming(null); setLocked(false); }
  function clear(note: string) { stop(); setListing(null); closeDetail(); setMessage(note); }
  function start() {
    stop();
    const controller = new AbortController(), id = generation.current;
    pending.current = controller;
    setBusy(true);
    return { signal: controller.signal, current: () => !controller.signal.aborted && id === generation.current };
  }
  function denied(status: number) { clear(DENIED_TEXT); if (status === 401) onUnauthorized(); }

  // Returns false only when the listing could not be read.
  async function readList(read: ReturnType<typeof start>, held: Listing | null): Promise<boolean> {
    try {
      const page = await listApprovals(scope, session, read.signal, held?.cursor ?? null);
      if (read.current()) setListing({ items: [...(held?.items ?? []), ...page.items], cursor: page.next_cursor, checkedAt: page.checked_at });
      return true;
    } catch (error) {
      if (!read.current()) return true;
      if (isDenial(statusOf(error))) { denied(statusOf(error)!); return true; }
      return false;
    }
  }
  async function load(more = false) {
    const read = start();
    if (!more) { setListing(null); closeDetail(); }
    setMessage("Reading pending approvals…");
    const ok = await readList(read, more ? listing : null);
    if (!read.current()) return;
    setBusy(false);
    setMessage(ok ? "Pending approvals read." : more ? "Could not read more approvals. Those already shown are unchanged." : "Pending approvals are unavailable. This is not an empty result.");
  }
  async function open(id: string) {
    const read = start();
    closeDetail(); setMessage("Reading the request…");
    try {
      const record = await readApproval(scope, id, read.signal);
      if (!read.current()) return;
      setSelected(record); setMessage(record.status === "expired" ? "This request has expired." : "Request read.");
    } catch (error) {
      if (!read.current()) return;
      if (isDenial(statusOf(error))) { denied(statusOf(error)!); return; }
      setMessage(UNREADABLE_TEXT);
    }
    setBusy(false);
  }
  async function confirm() {
    if (!selected || !confirming || document.hidden) return;
    const row = selected, operation = confirming;
    if (!available(row, session.user.id).includes(operation)) { setConfirming(null); setMessage("This action is no longer offered; the request may have expired. Open it again."); return; }
    const read = start();
    acting.current = true; setConfirming(null); setLocked(true); setMessage("Sending your decision…");
    try {
      const outcome = await decide(row, operation, session, read.signal);
      if (!read.current()) return;
      if (outcome.kind === "denied") { denied(outcome.status); return; }
      if (outcome.kind === "unconfirmed") { clear(outcome.message); return; }
      // The outcome is known from here on; hiding during the list reread must not call it unknown.
      acting.current = false;
      if (outcome.record) setSelected(outcome.record); else closeDetail();
      // After a refusal the controls stay locked until the request is explicitly opened again.
      setLocked(outcome.kind === "refused");
      const note = outcome.kind === "applied" ? `Server confirmed status: ${outcome.record.status}.` : outcome.message;
      setMessage(note);
      setListing(null);
      const ok = await readList(read, null);
      if (!read.current()) return;
      if (!ok) setMessage(`${note} The pending list could not be re-read.`);
      setBusy(false);
    } catch {
      if (read.current()) clear(UNCONFIRMED_TEXT);
    } finally { acting.current = false; }
  }

  useEffect(() => {
    if (target && target.scope === scope && scopes.includes(target.scope)) void open(target.id);
    const hidden = () => { if (document.hidden) clear(acting.current ? UNCONFIRMED_TEXT : "Approvals hidden. Load again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { ++generation.current; pending.current?.abort(); document.removeEventListener("visibilitychange", hidden); };
  }, []);
  // Re-render at the selected request's expiry so its controls are withdrawn.
  useEffect(() => {
    if (!selected?.expires_at || pastExpiry(selected)) return;
    const timer = setTimeout(() => { setConfirming(null); setTick(value => value + 1); }, Date.parse(selected.expires_at) - Date.now());
    return () => clearTimeout(timer);
  }, [selected]);

  const offered = selected && !locked ? available(selected, session.user.id) : [];
  const lapsed = selected !== null && (selected.status === "pending" || selected.status === "approved") && pastExpiry(selected);
  return <section className="memory-panel approvals-panel" aria-label="Approvals">
    <h2>Approvals</h2>
    <p>Review and decide synthetic <code>validation.noop</code> requests for one granted scope. A decision records state only; no action is executed. This screen cannot consume an approval: only its requester can, outside this screen.</p>
    {!scopes.length ? <p>No supported record scope is currently granted.</p> : <>
      <div className="overview-selection"><label>Approval scope<select aria-label="Approval scope" value={scope} disabled={busy} onChange={event => { clear("Scope changed. Load to read current requests."); setScope(event.target.value as TaskScope); }}>{scopes.map(value => <option key={value} value={value}>{taskScopes[value]}</option>)}</select></label></div>
      <div className="memory-actions"><button disabled={busy} onClick={() => void load()}>Load pending approvals</button></div>
    </>}
    <p role="status">{message}</p>
    {listing && <section className="memory-detail" aria-label="Pending requests">
      <h3>Pending requests</h3>
      <p className="hint">Read {listing.checkedAt}. Only pending, unexpired requests are listed; this is not a complete count.</p>
      {!listing.items.length && <p>No pending requests in this page.</p>}
      <ul>{listing.items.map(item => <li key={item.id}>{item.action_type} · {item.status} · expires {item.expires_at} · {item.requested_by_you ? "requested by you" : "requested by another member"} <button disabled={busy} onClick={() => void open(item.id)}>Open request {item.id}</button></li>)}</ul>
      {listing.cursor && <button disabled={busy} onClick={() => void load(true)}>Load more approvals</button>}
    </section>}
    {selected && <article className="memory-detail" aria-label="Selected approval">
      <h3>Request {selected.id}</h3>
      <dl>
        <dt>Status</dt><dd>{lapsed ? `expiry time passed (last read: ${selected.status})` : selected.status}</dd>
        <dt>Action</dt><dd>{selected.action_type}</dd>
        <dt>Expires</dt><dd>{selected.expires_at ?? "unknown"}</dd>
        <dt>Payload hash</dt><dd><code>{selected.payload_hash ?? "unbound"}</code></dd>
        <dt>Policy version</dt><dd><code>{selected.policy_version ?? "unbound"}</code></dd>
        <dt>Payload</dt><dd><pre className="document-text">{JSON.stringify(selected.payload, null, 2)}</pre></dd>
      </dl>
      {!exactlyDisplayable(selected.payload) && <p>This payload contains a number the browser cannot show exactly, so it cannot be approved here.</p>}
      {selected.status === "pending" && selected.requested_by !== session.user.id && <p className="hint">Only the requester can cancel this request.</p>}
      <div className="memory-actions"><button disabled={busy} onClick={() => void open(selected.id)}>Read request again</button>
        {offered.map(operation => <button key={operation} disabled={busy} onClick={() => setConfirming(operation)}>{LABEL[operation]}</button>)}</div>
      {confirming && offered.includes(confirming) && <fieldset><legend>{CONFIRM[confirming]}</legend>
        <p>This applies to the request, payload hash and policy version shown above.{confirming === "approve" ? " Only the requester can cancel it afterwards." : " It cannot be undone."}</p>
        <button disabled={busy} onClick={() => void confirm()}>{CONFIRM[confirming]}</button><button onClick={() => setConfirming(null)}>Go back</button>
      </fieldset>}
    </article>}
  </section>;
}
