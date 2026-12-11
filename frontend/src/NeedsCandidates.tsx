import { useEffect, useRef, useState } from "react";
import { CalendarError, chooseNeed, type CalendarScope, type NeedAction, type NeedCandidate, type Needs } from "./calendars-api";
import { needText } from "./daily-overview";

type Props = { needs: Needs; scope: CalendarScope; csrf: string; onChanged: () => void; onUnauthorized: () => void };

// A choice is the viewer's own and never changes the underlying record.
export default function NeedsCandidates({ needs, scope, csrf, onChanged, onUnauthorized }: Props) {
  const [until, setUntil] = useState<Record<string, string>>({}), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function choose(row: NeedCandidate, action: NeedAction) {
    const when = action === "snooze" ? new Date(until[row.code] ?? "") : null;
    if (when && !(when.getTime() > Date.now() && when.getTime() <= Date.now() + 90 * 86400000)) {
      setError("Choose a snooze time after now and at most 90 days ahead.");
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      await chooseNeed(row, action, scope, csrf, controller.signal, when?.toISOString());
      if (!controller.signal.aborted) onChanged();
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof CalendarError && failure.status === 401) onUnauthorized();
      setError("The choice was not confirmed as saved. Refresh before trying again.");
      setBusy(false);
    }
  }
  return <section aria-label="Needs candidates">
    <h4>Needs candidates</h4>
    <p>Confirm, dismiss or snooze changes only your own list, never the record itself. A busy-calendar candidate cannot be dismissed.</p>
    {!needs.items.length && <p>No candidate from the records checked. This does not mean nothing is needed.</p>}
    {error && <p role="alert">{error}</p>}
    <ul>{needs.items.map(row => <li key={row.code}>{needText(row)}
      <div className="memory-actions">
        {!row.confirmed && <button disabled={busy} onClick={() => void choose(row, "confirm")}>Confirm</button>}
        {row.rule !== "calendar_overload_day" && <button disabled={busy} onClick={() => void choose(row, "dismiss")}>Dismiss</button>}
        <label>Snooze until (this device's time)<input type="datetime-local" value={until[row.code] ?? ""} onChange={event => setUntil(current => ({ ...current, [row.code]: event.target.value }))} /></label>
        <button disabled={busy || !until[row.code]} onClick={() => void choose(row, "snooze")}>Snooze</button>
      </div>
    </li>)}</ul>
    {needs.truncated && <p>This candidate list is incomplete; more records exist than were examined or shown.</p>}
  </section>;
}
