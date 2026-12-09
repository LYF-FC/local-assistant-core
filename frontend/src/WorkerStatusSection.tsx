import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readWorkerStatus, unobservedWorkers, type WorkerRow, type WorkerStatus } from "./operations-api";

const workerLabels = { routine_worker: "Routine worker", reminder_worker: "Reminder worker", notification_worker: "Notification worker", filing_worker: "Filing worker", calendar_worker: "Calendar worker" } as const;
const unobservedLabels: Record<typeof unobservedWorkers[number], string> = { worker: "Approved job runner", work_capture_worker: "Work capture worker", work_confirmation_worker: "Work confirmation worker", work_notes_worker: "Work notes worker" };
function stateCopy(row: WorkerRow): string {
  if (row.state === "never_observed") return "No heartbeat has been recorded. This does not show whether the worker is deployed or running.";
  if (row.age_seconds === null) return `Stale. Last heartbeat (${row.last_heartbeat_at}) is ahead of the server clock, so it is not counted as alive.`;
  return `${row.state === "alive" ? "Alive" : "Stale"}. Last heartbeat ${row.age_seconds} seconds before the check (${row.last_heartbeat_at}).`;
}
const IDLE = "Load worker status to see when each resident worker last recorded a heartbeat.";
const EXPIRED = "Worker status expired. Load it again explicitly.";
export default function WorkerStatusSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [status, setStatus] = useState<WorkerStatus | null>(null), [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setStatus(null); setBusy(false); setMessage(note); }
  async function load() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Worker status unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now();
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const value = await readWorkerStatus(session, controller.signal);
      if (controller.signal.aborted || id !== generation.current || document.hidden) return;
      const end = Math.min(started + 60000, Date.parse(value.valid_until));
      if (Date.now() >= end) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), end - Date.now());
      setStatus(value); setMessage("Worker status loaded. Recorded heartbeats only; not proof that work succeeds.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof OperationsError ? error.message.replace("Operations observations", "Worker status") : "Worker status is unavailable or invalid. Load it again explicitly; no state is inferred.");
      if (error instanceof OperationsError && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Worker status hidden. Load it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Worker status" className="memory-detail">
    <h3>Worker status (recorded heartbeats)</h3>
    <p>Each resident worker records a heartbeat when its loop starts a pass. A heartbeat does not show that the pass succeeded or that the worker is healthy. Each load is recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void load()}>Load worker status</button>
    <p role="status">{message}</p>
    {status && <>
      <p>Checked {status.checked_at}. Valid no later than {status.valid_until}.</p>
      <ul aria-label="Worker heartbeats">{status.workers.map(row => <li key={row.key}><strong>{workerLabels[row.key]}</strong>: {stateCopy(row)}</li>)}</ul>
      <ul aria-label="Not observed workers">{status.not_observed.map(key => <li key={key}><strong>{unobservedLabels[key]}</strong>: Not observed by this view.</li>)}</ul>
      <p>Alive means a heartbeat at most {status.alive_within_seconds} seconds old, with {status.clock_skew_seconds} seconds of clock tolerance. These are fixed engineering bounds, not a service level. This is not alerting: nothing watches these states or notifies anyone.</p>
    </>}
  </section>;
}
