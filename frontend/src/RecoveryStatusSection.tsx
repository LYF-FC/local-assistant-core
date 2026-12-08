import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readRecoveryStatus, recoveryNotObserved, type RecoveryStatus } from "./operations-api";

const backupCopy = { none_observed: "No successful backup has been recorded. This does not show whether a backup exists.", fresh: "A successful backup was recorded within the last 48 hours.", stale: "The newest recorded successful backup is more than 48 hours old." } as const;
const ageCopy = { within_48h: "within the last 48 hours", within_30d: "more than 48 hours and at most 30 days ago", older: "more than 30 days ago" } as const;
const restoreCopy = { succeeded: "A successful restore was recorded", failed: "A failed restore was recorded", quarantined: "A quarantined restore was recorded" } as const;
const unobservedLabels: Record<typeof recoveryNotObserved[number], string> = { worker_heartbeat: "Worker heartbeat", nas_headroom: "NAS headroom", certificate_validity: "Certificate validity", remote_hardware: "Remote hardware", independent_alerting: "Independent alerting" };
const IDLE = "Load recovery observation to see recorded backup age and last restore.";
const EXPIRED = "Recovery observation expired. Load it again explicitly.";
export default function RecoveryStatusSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [status, setStatus] = useState<RecoveryStatus | null>(null), [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setStatus(null); setBusy(false); setMessage(note); }
  async function load() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Recovery observation unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now();
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const value = await readRecoveryStatus(session, controller.signal);
      if (controller.signal.aborted || id !== generation.current || document.hidden) return;
      const end = Math.min(started + 60000, Date.parse(value.valid_until));
      if (Date.now() >= end) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), end - Date.now());
      setStatus(value); setMessage("Recovery observation loaded. Recorded events only; no backup or restore is verified.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof OperationsError ? error.message.replace("Operations observations", "Recovery observation") : "Recovery observation is unavailable or invalid. Load it again explicitly; no state is inferred.");
      if (error instanceof OperationsError && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Recovery observation hidden. Load it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Recovery observation" className="memory-detail">
    <h3>Recovery observation (recorded backup and restore)</h3>
    <p>Categories taken from recorded events only. A record does not prove that a backup exists, is intact or can be restored. Each load is recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void load()}>Load recovery observation</button>
    <p role="status">{message}</p>
    {status && <>
      <p>Checked {status.checked_at}. Valid no later than {status.valid_until}.</p>
      <ul aria-label="Recorded recovery events">
        <li><strong>Backup age</strong>: {backupCopy[status.backup_age]}</li>
        <li><strong>Last restore</strong>: {status.last_restore.state === "recorded" ? `${restoreCopy[status.last_restore.outcome]} ${ageCopy[status.last_restore.age]}. The restore itself is not verified.` : "No restore has been recorded."}</li>
      </ul>
      <ul aria-label="Not observed by recovery observation">{status.not_observed.map(key => <li key={key}><strong>{unobservedLabels[key]}</strong>: Not observed by this view.</li>)}</ul>
      <p>The 48-hour and 30-day bounds are fixed engineering bounds, not a backup or recovery policy.</p>
    </>}
  </section>;
}
