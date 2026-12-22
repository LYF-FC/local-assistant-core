// Spec 120 (provisional number): the isolated background OCR candidate. It renders nothing unless the server says the
// feature is enabled, so the default and the deployed family stacks show no difference. The synchronous "Run OCR (up to 2
// pages)" button is not part of this panel and is not changed.
import { useCallback, useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import type { Document } from "./documents-api";
import * as api from "./ocr-jobs-api";

const POLL_MS = 3000;
const lost = (e: unknown) => e instanceof api.DocumentError && [401, 403, 404, 410].includes(e.status);

export default function OcrJobsPanel({ document: doc, session, onUnauthorized, onChanged }: { document: Document; session: Session; onUnauthorized: () => void; onChanged: () => void }) {
  const [status, setStatus] = useState<api.OcrStatus | null>(null), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const active = useRef<AbortController | null>(null), epoch = useRef(0);
  const unauthorized = useRef(onUnauthorized), changed = useRef(onChanged);
  unauthorized.current = onUnauthorized; changed.current = onChanged;
  const run = useCallback(async (action: (s: AbortSignal) => Promise<void>) => {
    active.current?.abort();
    const ctl = new AbortController(), generation = ++epoch.current;
    active.current = ctl; setBusy(true); setError("");
    try { await action(ctl.signal); } catch (e) {
      if (ctl.signal.aborted || generation !== epoch.current) return;
      if (lost(e)) { setStatus(null); if ((e as api.DocumentError).status === 401) unauthorized.current(); return; }
      const conflict = e instanceof api.DocumentError && e.status === 409;
      setError(conflict ? "This changed in the meantime or the queue is full. Refresh the status before trying again." : "Background OCR status could not be read. Nothing was changed; refresh the status.");
    } finally { if (!ctl.signal.aborted && generation === epoch.current) setBusy(false); }
  }, []);
  const read = useCallback(async (s: AbortSignal) => { setStatus(await api.status(doc, session.csrfToken, s)); }, [doc, session.csrfToken]);
  useEffect(() => { void run(read); return () => { active.current?.abort(); epoch.current++; }; }, [run, read]);
  const latest = status?.jobs[0];
  const open = latest?.state === "queued" || latest?.state === "running";
  useEffect(() => {
    if (!open) return;
    const t = setInterval(() => { void run(read); }, POLL_MS);
    return () => clearInterval(t);
  }, [open, run, read]);
  // A result saved by the worker is a newer revision of this document: let the parent reload it.
  useEffect(() => {
    if (latest?.state === "succeeded" && latest.result_revision !== null && latest.result_revision > doc.revision) changed.current();
  }, [latest?.id, latest?.state, latest?.result_revision, doc.revision]);

  if (!status?.enabled) return null;
  return <section aria-label="Background OCR" className="memory-detail">
    <h4>Background OCR (candidate, up to {status.limits.pages} pages)</h4>
    <p>Isolated test feature. It runs after you ask, outside this request, and keeps working if the service restarts. Nothing is truncated: a longer document is refused and no text is saved. The result is uncertain OCR saved as a new unreviewed version; the original is never replaced.</p>
    <button disabled={busy || open} onClick={() => { void run(async s => { await api.queue(doc, session.csrfToken, s); await read(s); }); }}>Run OCR in background (up to {status.limits.pages} pages)</button>{" "}
    <button disabled={busy} onClick={() => { void run(read); }}>Refresh status</button>
    {latest && <p role="status" aria-label="Background OCR status">{api.describeJob(latest)}</p>}
    {latest?.can_retry && <button disabled={busy} onClick={() => { void run(async s => { await api.retry(doc, latest, session.csrfToken, s); await read(s); }); }}>Retry background OCR</button>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
