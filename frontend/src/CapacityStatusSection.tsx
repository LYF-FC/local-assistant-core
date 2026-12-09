import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readCapacityStatus, type CapacityRow, type CapacityStatus } from "./operations-api";

const categoryLabels = { database_storage: "Database storage (recorded bytes)", disk_headroom: "Disk headroom (recorded bytes)" } as const;
function stateCopy(row: CapacityRow): string {
  if (row.state === "not_observed") return "Not observed. No sample has been recorded.";
  if (row.age_seconds === null) return `Stale. ${row.value_bytes} bytes, recorded at ${row.recorded_at}, which is ahead of the server clock.`;
  return `${row.state === "observed" ? "Observed" : "Stale"}. ${row.value_bytes} bytes, recorded ${row.age_seconds} seconds before the check (${row.recorded_at}).`;
}
const IDLE = "Load capacity status to see the latest recorded capacity samples.";
const EXPIRED = "Capacity status expired. Load it again explicitly.";
export default function CapacityStatusSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [status, setStatus] = useState<CapacityStatus | null>(null), [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setStatus(null); setBusy(false); setMessage(note); }
  async function load() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Capacity status unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now();
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const value = await readCapacityStatus(session, controller.signal);
      if (controller.signal.aborted || id !== generation.current || document.hidden) return;
      const end = Math.min(started + 60000, Date.parse(value.valid_until));
      if (Date.now() >= end) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), end - Date.now());
      setStatus(value); setMessage("Capacity status loaded. Recorded samples only; nothing was measured by this request.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof OperationsError ? error.message.replace("Operations observations", "Capacity status") : "Capacity status is unavailable or invalid. Load it again explicitly; no state is inferred.");
      if (error instanceof OperationsError && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Capacity status hidden. Load it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Capacity status" className="memory-detail">
    <h3>Capacity status (recorded samples)</h3>
    <p>The latest recorded sample per category. A record is not a verified measurement of any host or disk. Each load is recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void load()}>Load capacity status</button>
    <p role="status">{message}</p>
    {status && <>
      <p>Checked {status.checked_at}. Valid no later than {status.valid_until}.</p>
      <ul aria-label="Capacity samples">{status.categories.map(row => <li key={row.key}><strong>{categoryLabels[row.key]}</strong>: {stateCopy(row)}</li>)}</ul>
      <p>Observed means a sample at most {status.fresh_within_seconds} seconds old, with {status.clock_skew_seconds} seconds of clock tolerance. These are fixed engineering bounds, not a capacity threshold. This is not alerting and shows no trend.</p>
    </>}
  </section>;
}
