import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readCertificateStatus, readModelStatus, type CertificateRow, type CertificateStatus, type ModelRow, type ModelStatus } from "./operations-api";

const certificateLabels = { local_https: "Local HTTPS certificate", remote_access: "Remote access certificate" } as const;
const modelLabels = { local_answer_model: "Local answer model", embedding_model: "Embedding model" } as const;
const validityCopy = { valid: "valid", expiring: "expiring within 30 days", expired: "expired" } as const;
function certificateCopy(row: CertificateRow): string {
  if (row.state === "not_observed") return "Not observed. No statement has been recorded.";
  const head = row.state === "observed" ? "Observed" : "Stale";
  const age = row.age_seconds === null ? "recorded ahead of the server clock" : `recorded ${row.age_seconds} seconds before the check`;
  return `${head}. Stated expiry ${row.expires_at} (${row.validity ? validityCopy[row.validity] : "unknown"}), ${age} (${row.recorded_at}).`;
}
function modelCopy(row: ModelRow): string {
  if (row.state === "not_observed") return "Not observed. No statement has been recorded.";
  const head = row.state === "observed" ? "Observed" : "Stale";
  const age = row.age_seconds === null ? "recorded ahead of the server clock" : `recorded ${row.age_seconds} seconds before the check`;
  return `${head}. Stated ${row.availability}, ${age} (${row.recorded_at}).`;
}
const IDLE = "Load certificate and model status to see the latest recorded statements.";
const EXPIRED = "Certificate and model status expired. Load it again explicitly.";
export default function CertificateModelSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [certificates, setCertificates] = useState<CertificateStatus | null>(null), [models, setModels] = useState<ModelStatus | null>(null);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setCertificates(null); setModels(null); setBusy(false); setMessage(note); }
  async function load() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Certificate and model status unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now();
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const [c, m] = await Promise.all([readCertificateStatus(session, controller.signal), readModelStatus(session, controller.signal)]);
      if (controller.signal.aborted || id !== generation.current || document.hidden) return;
      const end = Math.min(started + 60000, Date.parse(c.valid_until), Date.parse(m.valid_until));
      if (Date.now() >= end) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), end - Date.now());
      setCertificates(c); setModels(m); setMessage("Certificate and model status loaded. Recorded statements only; nothing was inspected or started by this request.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof OperationsError ? error.message.replace("Operations observations", "Certificate and model status") : "Certificate and model status is unavailable or invalid. Load it again explicitly; no state is inferred.");
      if (error instanceof OperationsError && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Certificate and model status hidden. Load it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Certificate and model status" className="memory-detail">
    <h3>Certificate and model status (recorded statements)</h3>
    <p>The latest recorded statement per certificate and model. A record is not an inspection of a certificate and does not start or contact any model. Each load makes two reads, and each is recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void load()}>Load certificate and model status</button>
    <p role="status">{message}</p>
    {certificates && models && <>
      <p>Checked {certificates.checked_at}. Valid no later than {certificates.valid_until}.</p>
      <ul aria-label="Certificate statements">{certificates.certificates.map(row => <li key={row.key}><strong>{certificateLabels[row.key]}</strong>: {certificateCopy(row)}</li>)}</ul>
      <ul aria-label="Model statements">{models.models.map(row => <li key={row.key}><strong>{modelLabels[row.key]}</strong>: {modelCopy(row)}</li>)}</ul>
      <p>Observed means a statement at most {certificates.fresh_within_seconds} seconds old, with {certificates.clock_skew_seconds} seconds of clock tolerance. These are fixed engineering bounds, not a renewal or availability policy. This is not alerting and shows no trend.</p>
    </>}
  </section>;
}
