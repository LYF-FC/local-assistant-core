// Spec 119: the explicit "File original" action for a copy-restricted (encrypted) PDF. It is separate from invoice
// review: no text is read, no review or plan exists, and the file is copied exactly as uploaded. The panel only asks the
// server; the server, the database seal and the filing worker decide.
import { useCallback, useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import type { Document } from "./documents-api";
import * as api from "./filing-api";
import { folderPath, ORIGINAL_NOT_READ, originalExplanation, originalReceipt, originalRefusal } from "./filing-reasons";

const POLL_MS = 5000, MAX_POLLS = 24, MAX_REQUESTS = 3;
const lostAccess = (e: unknown) => e instanceof api.FilingError && [401, 403, 404, 410].includes(e.status);
const live = (f: api.Filing) => f.state === "pending" || f.state === "unknown" || f.state === "filed";

export default function OriginalFilingPanel({ document: doc, session, onUnauthorized, onWithdrawn }: { document: Document; session: Session; onUnauthorized: () => void; onWithdrawn: (message: string) => void }) {
  const [listing, setListing] = useState<api.Listing | null>(null), [events, setEvents] = useState<Record<string, api.Events>>({});
  const [exact, setExact] = useState(false), [limits, setLimits] = useState(false), [busy, setBusy] = useState(false);
  const [error, setError] = useState(""), [notice, setNotice] = useState(""), [polls, setPolls] = useState(0), [stale, setStale] = useState(false);
  const active = useRef<AbortController | null>(null), epoch = useRef(0), unauthorized = useRef(onUnauthorized), withdrawn = useRef(onWithdrawn);
  unauthorized.current = onUnauthorized; withdrawn.current = onWithdrawn;
  useEffect(() => () => { active.current?.abort(); epoch.current++; }, []);
  const run = useCallback(async (action: (s: AbortSignal) => Promise<void>, describe?: (e: unknown) => string) => {
    active.current?.abort();
    const ctl = new AbortController(), generation = ++epoch.current;
    active.current = ctl; setBusy(true); setError("");
    try { await action(ctl.signal); } catch (e) {
      if (ctl.signal.aborted || generation !== epoch.current) return;
      if (lostAccess(e)) {
        setListing(null); setEvents({}); setExact(false); setLimits(false); setNotice("");
        withdrawn.current("Access to this document is no longer available. It was removed from this view together with its pending filing controls. If Butler was opened again in another tab, this tab's sign-in may be out of date: reload the page.");
        if ((e as api.FilingError).status === 401) unauthorized.current();
        return;
      }
      setError(describe ? describe(e) : e instanceof api.FilingError ? e.message : "Filing data is invalid. Reload the document before repeating a request.");
    } finally { if (!ctl.signal.aborted && generation === epoch.current) setBusy(false); }
  }, []);
  const read = useCallback(async (s: AbortSignal) => {
    try {
      const l = await api.queryFilings(doc, session.csrfToken, s, session.user.id);
      if (!s.aborted) { setListing(l); setStale(false); if (!l.local_folder_alpha) { setExact(false); setLimits(false); } }
    } catch (e) { if (s.aborted) return; if (lostAccess(e)) throw e; setStale(true); }
  }, [doc, session.csrfToken, session.user.id]);
  const refresh = useCallback(() => { void run(s => read(s)); }, [run, read]);
  const refreshRef = useRef(refresh); refreshRef.current = refresh;
  useEffect(() => { refreshRef.current(); }, [doc.id, doc.revision, doc.scope, session.csrfToken, session.user.id]);
  const open = listing?.items.some(i => i.state === "pending" || i.state === "unknown") ?? false;
  useEffect(() => {
    if (!open || busy || polls >= MAX_POLLS) return;
    const t = setTimeout(() => { setPolls(n => n + 1); refresh(); }, POLL_MS);
    return () => clearTimeout(t);
  }, [open, busy, polls, refresh]);

  const isOwner = doc.can_edit && doc.owner_id === session.user.id;
  const rootId = listing?.local_folder_available ? listing.local_folder_alpha?.root_id ?? null : null;
  const here = (listing?.items ?? []).filter(i => i.source_revision === doc.revision).sort((a, b) => (b.plan_revision ?? 0) - (a.plan_revision ?? 0));
  const holding = here.find(live);
  const path = api.originalPath(doc), filename = path.slice(path.lastIndexOf("/") + 1);
  const offered = isOwner && !!listing && !!rootId && !stale && !holding && here.length < MAX_REQUESTS && !!doc.sha256 && typeof doc.byte_size === "number";

  function request() {
    if (!rootId) return;
    void run(async s => {
      let created: api.Created;
      try { created = await api.requestOriginal(doc, rootId, session.csrfToken, s); } catch (e) { if (!s.aborted) { setExact(false); setLimits(false); } throw e; }
      if (s.aborted) return;
      setListing(l => l && { ...l, items: [created.filing, ...l.items.filter(i => i.id !== created.filing.id)] });
      setExact(false); setLimits(false); setPolls(0);
      setNotice(created.replayed ? "This request already existed; nothing new was started." : "Request recorded. A separate worker applies it; this page only shows its status.");
      await read(s);
    }, e => originalRefusal(e instanceof api.FilingError ? e.status : null));
  }
  function inspect(f: api.Filing) { void run(async s => { const h = await api.filingHistory(doc, f, 0, session.csrfToken, s); if (!s.aborted) setEvents(v => ({ ...v, [f.id]: h })); }); }
  function cancel(f: api.Filing) {
    void run(async s => {
      const next = await api.cancelFiling(doc, f, session.csrfToken, s);
      if (s.aborted) return;
      setListing(l => l && { ...l, items: [next, ...l.items.filter(i => i.id !== next.id)] });
      setNotice("Unstarted request cancelled. Nothing was written.");
      await read(s);
    }, e => e instanceof api.FilingError && e.status === 409 ? "The cancellation was refused: the request may already have started. Use Refresh filing status." : "Butler could not confirm the cancellation. Use Refresh filing status before anything else.");
  }

  return <section aria-label="File original" className="filing-execution">
    <h4>File original</h4>
    <p>This PDF cannot be read by Butler because it forbids copying. You can still keep the unchanged original in the marked folder. {ORIGINAL_NOT_READ} It is separate from invoice review and never happens on its own.</p>
    {listing && !rootId && <p>Filing to a marked folder is not set up for this installation, so this view offers no filing.</p>}
    {listing && rootId && !isOwner && <p>Only the document owner can file or cancel; this view shows only your own filings.</p>}
    {offered && <fieldset disabled={busy}>
      <legend>File this exact original</legend>
      <dl>
        <dt>Destination</dt><dd><code className="filing-path">{folderPath({ folder: "invoices/originals", filename })}</code> in the marked folder <code>{rootId}</code></dd>
        <dt>Original</dt><dd>{doc.filename} · source revision {doc.revision} · {doc.byte_size} bytes · SHA-256 <code>{doc.sha256}</code></dd>
      </dl>
      <label className="reminder-toggle"><input type="checkbox" checked={exact} onChange={e => setExact(e.target.checked)} />I authorize writing one unchanged copy of exactly this original to exactly this path in the folder named above.</label>
      <label className="reminder-toggle"><input type="checkbox" checked={limits} onChange={e => setLimits(e.target.checked)} />I understand this consent is used once, writes a real file that forgetting the document cannot recall, and that Butler never deletes or replaces it.</label>
      <button disabled={!exact || !limits} onClick={request}>File original</button>
    </fieldset>}
    {holding && <p>A request for this exact original already exists (state: {holding.state}). It is not offered again.</p>}
    {here.length >= MAX_REQUESTS && !holding && <p>Three requests for this version have ended. Ask the person who runs Butler before trying again.</p>}
    <button disabled={busy} onClick={refresh}>Refresh filing status</button>
    {stale && !busy && <p role="alert">The current filing status could not be read, so anything shown is from the last successful check and no new request is offered. Use Refresh filing status.</p>}
    {busy && <p role="status">Checking filing status…</p>}{error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {listing && <><p>{stale ? "Last successful filing check" : "Filing records checked"} {listing.checked_at}.</p>
      {here.length === 0 && !stale && <p>{isOwner ? "No original has been filed or requested for this version." : "You have no filing of your own for this document."}</p>}
      <ul>{here.map(f => {
        const text = originalReceipt(f, filename), short = f.id.slice(0, 8);
        return <li key={f.id}>
          <div role="status" tabIndex={-1} className="filing-receipt" aria-label={`Original filing receipt ${short}`}><p><strong>{text.headline}</strong></p><p className="filing-path">{text.where}</p><p>{originalExplanation(f)}</p><p>Next: {text.next}</p></div>
          <p className="hint">Filing <code>{f.id}</code> · attempts {f.attempts} · request {f.plan_revision} · source revision {f.source_revision}{f.reason ? ` · reason: ${f.reason.replaceAll("_", " ")}` : ""}</p>
          <button disabled={busy} onClick={() => inspect(f)}>Show filing history {short}</button>
          {isOwner && !stale && f.state === "pending" && f.attempts === 0 && <button disabled={busy} onClick={() => cancel(f)}>Cancel unstarted filing {short}</button>}
          {events[f.id] && <ol aria-label={`Filing history ${short}`}>{events[f.id].items.map(e => <li key={e.revision}>Revision {e.revision}: {e.operation.replaceAll("_", " ")} · {e.recorded_at}{e.snapshot ? ` · ${e.snapshot.state}` : ""}</li>)}</ol>}
        </li>;
      })}</ul></>}
  </section>;
}
