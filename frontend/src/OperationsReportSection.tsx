import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { OperationsError, readAuditSummary, readCapacityStatus, readWorkStatus, type CapacityRow, type WorkState } from "./operations-api";
import { composeReport, type AuditWindowPart, type Coverage, type Counts, type Read, type Report } from "./operations-report";

const IDLE = "Generate the report to compose the audit, overdue work and capacity observations. Nothing is read until you ask.";
const EXPIRED = "Operations report expired. Generate it again explicitly.";
const UNAVAILABLE = "Operations report unavailable. Generate it again explicitly; nothing is inferred.";
const coverageCopy: Record<Coverage, string> = { complete: "Complete for what this read covers", partial: "Partial", unavailable: "Unavailable" };
const queueLabels = { approved_jobs: "Approved jobs", reminders: "Reminders", notifications: "Notifications", filing: "Filing" } as const;
const unobservedLabels = { calendar_sync: "Calendar sync", routines: "Routines", work: "Work" } as const;
const workCopy: Record<WorkState, string> = { none_observed: "none observed", overdue: "overdue", stalled: "stalled" };
const capacityLabels = { database_storage: "Database storage", disk_headroom: "Disk headroom" } as const;
const windowLabels = { "24h": "Last 24 hours", "7d": "Last 7 days" } as const;
function capacityCopy(row: CapacityRow): string {
  if (row.state === "not_observed") return "not observed; no sample recorded";
  return `${row.state === "observed" ? "latest sample observed" : "latest sample stale"}, ${row.value_bytes} recorded bytes, recorded ${row.recorded_at}`;
}
const counts = (c: Counts) => `${c.success} succeeded, ${c.denied} denied, ${c.other} other outcome`;
function AuditWindowItem({ part }: { part: AuditWindowPart }) {
  if (part.state === "unavailable") return <li><strong>{windowLabels[part.window]}</strong>: unavailable. No count is inferred.</li>;
  return <li><strong>{windowLabels[part.window]}</strong> (observed {part.checked_at}, window {part.window_start} to {part.window_end}): all counted events {counts(part.totals)}; access changes {counts(part.access_change)}; denied or rate-limited access {counts(part.denied_access)}.</li>;
}
function read<T>(s: PromiseSettledResult<T>): Read<T> { return s.status === "fulfilled" ? { ok: true, value: s.value } : { ok: false }; }
export default function OperationsReportSection({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [report, setReport] = useState<Report | null>(null), [busy, setBusy] = useState(false), [message, setMessage] = useState(IDLE);
  const generation = useRef(0), pending = useRef<AbortController | null>(null), timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  function cancel() { ++generation.current; pending.current?.abort(); clearTimeout(timer.current); }
  function clear(note: string) { cancel(); setReport(null); setBusy(false); setMessage(note); }
  async function generate() {
    clear("");
    if (document.hidden || !session.user.scopes.includes("technical_admin")) { clear("Operations report unavailable while hidden or ungranted."); return; }
    const controller = new AbortController(), id = ++generation.current, started = Date.now(), signal = controller.signal;
    pending.current = controller; setBusy(true);
    timer.current = setTimeout(() => clear(EXPIRED), 60000);
    try {
      const settled = await Promise.allSettled([readAuditSummary(session, "24h", signal), readAuditSummary(session, "7d", signal), readWorkStatus(session, signal), readCapacityStatus(session, signal)]);
      // A response that arrives after scope loss, sign-out, hiding or a newer request is discarded unread.
      if (signal.aborted || id !== generation.current || document.hidden) return;
      if (settled.some(s => s.status === "rejected" && s.reason instanceof OperationsError && s.reason.status === 401)) { clear("Operations access is no longer available. Refresh your session."); onUnauthorized(); return; }
      if (settled.every(s => s.status === "rejected")) { clear(UNAVAILABLE); return; }
      const value = composeReport({ audit24h: read(settled[0]), audit7d: read(settled[1]), work: read(settled[2]), capacity: read(settled[3]) }, started);
      if (Date.now() >= value.expires_at) { clear(EXPIRED); return; }
      clearTimeout(timer.current);
      timer.current = setTimeout(() => clear(EXPIRED), value.expires_at - Date.now());
      setReport(value); setMessage("Operations report generated. Each stream shows its own coverage; partial or unavailable is not healthy.");
    } catch {
      if (signal.aborted || id !== generation.current) return;
      clear(UNAVAILABLE);
    } finally { if (!signal.aborted && id === generation.current) setBusy(false); }
  }
  const membership = session.user.scopes.join("\0");
  useEffect(() => {
    clear(IDLE);
    const hidden = () => { if (document.hidden) clear("Operations report hidden. Generate it again when you return."); };
    document.addEventListener("visibilitychange", hidden);
    return () => { cancel(); document.removeEventListener("visibilitychange", hidden); };
  }, [session.user.id, session.csrfToken, membership]);
  if (!session.user.scopes.includes("technical_admin")) return null;
  return <section aria-label="Operations audit report" className="memory-detail">
    <h3>Operations audit report (on demand)</h3>
    <p>Composes the existing audit summary (24 hours and 7 days), overdue and stalled queue states and the latest capacity samples into one view. It is generated only when you ask, kept only on this screen, and cleared within 60 seconds, on a hidden tab, sign-out or loss of access. It is not a scheduled or periodic report and is not sent anywhere. Each generate makes four reads, and each read is recorded in the audit log.</p>
    <button disabled={busy} onClick={() => void generate()}>{report ? "Refresh operations audit report" : "Generate operations audit report"}</button>
    <p role="status">{message}</p>
    {report && <>
      <section aria-label="Report audit stream"><h4>Audit events (counts only)</h4>
        <p>Coverage: <strong>{coverageCopy[report.audit.coverage]}</strong>.</p>
        <ul aria-label="Report audit windows">{report.audit.windows.map(part => <AuditWindowItem key={part.window} part={part} />)}</ul>
        <p>Limits: access changes are one combined category (accounts, passwords and grants are not separated). Outcomes are only succeeded, denied or other, so particular errors are not distinguished. The two windows overlap and are not added or compared. A window older than retained history looks like a quiet one. Raw events, people, event times and records are never shown.</p>
      </section>
      <section aria-label="Report work stream"><h4>Overdue and stalled work (queue states)</h4>
        <p>Coverage: <strong>{coverageCopy[report.work.coverage]}</strong>.{report.work.checked_at && <> Observed {report.work.checked_at}.</>}</p>
        {report.work.checked_at === null ? <p>Unavailable. No queue state is inferred.</p> : <>
          <ul aria-label="Report queue states">{report.work.queues.map(q => <li key={q.key}><strong>{queueLabels[q.key]}</strong>: {workCopy[q.state]}</li>)}</ul>
          <ul aria-label="Report queues not observed">{report.work.not_observed.map(k => <li key={k}><strong>{unobservedLabels[k]}</strong>: not observed by this read</li>)}</ul></>}
        <p>Limits: one state per queue, no counts or ages. This is not a worker-health check.</p>
      </section>
      <section aria-label="Report capacity stream"><h4>Capacity (latest recorded samples)</h4>
        <p>Coverage: <strong>{coverageCopy[report.capacity.coverage]}</strong>.{report.capacity.checked_at && <> Observed {report.capacity.checked_at}.</>}</p>
        {report.capacity.checked_at === null ? <p>Unavailable. No capacity is inferred.</p> :
          <ul aria-label="Report capacity samples">{report.capacity.categories.map(row => <li key={row.key}><strong>{capacityLabels[row.key]}</strong>: {capacityCopy(row)}</li>)}</ul>}
        <p>Limits: the latest sample per category is not a trend. No history is kept, so no change over time is shown, and a record is not a verified measurement.</p>
      </section>
    </>}
  </section>;
}
