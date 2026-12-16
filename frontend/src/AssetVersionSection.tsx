import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readAssetVersionStatus, type AssetRow, type AssetVersionStatus } from "./operations-api";

const labels = { application_backend: "Application backend", application_frontend: "Application frontend", database_engine: "Database engine", local_answer_model: "Local answer model" } as const;
const statusCopy = { reported: "reported", absent: "stated absent", unreadable: "stated unreadable" } as const;
const relationCopy = { matches_target: "matches the approved target", differs_from_target: "differs from the approved target", not_comparable: "not comparable with a target" } as const;
function rowCopy(row: AssetRow): string {
  const target = row.target_version === null ? "No approved target is recorded." : `Approved target ${row.target_version}.`;
  if (row.state === "not_observed") return `Not observed. No statement has been recorded. ${target}`;
  const head = row.state === "observed" ? "Observed" : "Stale";
  const age = row.age_seconds === null ? "recorded ahead of the server clock" : `recorded ${row.age_seconds} seconds before the check`;
  const version = row.observed_version === null ? "" : ` version ${row.observed_version}`;
  return `${head}. Statement ${row.status ? statusCopy[row.status] : "unknown"}${version}, ${age} (${row.recorded_at}). ${target} Information only: ${relationCopy[row.relation]}.`;
}
const IDLE = "Load asset version status to see the latest recorded statements.";
const EXPIRED = "Asset version status expired. Load it again explicitly.";
export default function AssetVersionSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [status, setStatus] = useState<AssetVersionStatus | null>(null);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setStatus(null); setBusy(false); setMessage(note); }
  async function load() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Asset version status unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now();
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const result = await readAssetVersionStatus(session, controller.signal);
      if (controller.signal.aborted || id !== generation.current || document.hidden) return;
      const end = Math.min(started + 60000, Date.parse(result.valid_until));
      if (Date.now() >= end) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), end - Date.now());
      setStatus(result); setMessage("Asset version status loaded. Recorded statements and approved targets only; nothing was inspected, changed or upgraded by this request.");
    } catch (error) {
      if (controller.signal.aborted || id !== generation.current) return;
      clear(error instanceof OperationsError ? error.message.replace("Operations observations", "Asset version status") : "Asset version status is unavailable or invalid. Load it again explicitly; no state is inferred.");
      if (error instanceof OperationsError && error.status === 401) onUnauthorized();
    } finally { if (!controller.signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Asset version status hidden. Load it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Asset version status" className="memory-detail">
    <h3>Asset version status (recorded statements)</h3>
    <p>The latest recorded version statement per asset, beside its approved target. A statement is not an inspection and approves nothing. This view cannot change a target or start an upgrade. Each load makes one read, recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void load()}>Load asset version status</button>
    <p role="status">{message}</p>
    {status && <>
      <p>Checked {status.checked_at}. Valid no later than {status.valid_until}.</p>
      <ul aria-label="Asset version statements">{status.assets.map(row => <li key={row.key}><strong>{labels[row.key]}</strong>: {rowCopy(row)}</li>)}</ul>
      <p>Observed means a statement at most {status.fresh_within_seconds} seconds old, with {status.clock_skew_seconds} seconds of clock tolerance. These are fixed engineering bounds, not an upgrade policy. This is not alerting and shows no trend.</p>
    </>}
  </section>;
}
