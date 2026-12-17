import { useEffect, useRef, useState } from "react";
import { CalendarError, chooseNeed, listNeedChoices, undoNeed, type CalendarScope, type NeedAction, type NeedCandidate, type NeedChoice, type NeedChoices, type Needs } from "./calendars-api";
import { choiceText, needText } from "./daily-overview";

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
  const [hidden, setHidden] = useState<NeedChoices | null>(null), [hiddenError, setHiddenError] = useState(false);
  // The list is the viewer's own and is read again whenever the briefing was read again.
  const unauthorized = useRef(onUnauthorized);
  unauthorized.current = onUnauthorized;
  useEffect(() => {
    const controller = new AbortController();
    setHiddenError(false);
    listNeedChoices(scope, csrf, controller.signal).then(
      value => { if (!controller.signal.aborted) setHidden(value); },
      failure => {
        if (controller.signal.aborted) return;
        if (failure instanceof CalendarError && failure.status === 401) unauthorized.current();
        setHidden(null);
        setHiddenError(true);
      });
    return () => controller.abort();
  }, [needs, scope, csrf]);
  async function undo(row: NeedChoice) {
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      await undoNeed(row, scope, csrf, controller.signal);
      if (!controller.signal.aborted) { setBusy(false); onChanged(); }
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof CalendarError && failure.status === 401) onUnauthorized();
      setError("The undo was not confirmed as saved. Refresh before trying again.");
      setBusy(false);
    }
  }
  return <><section aria-label="Needs candidates">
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
  </section>
  <section aria-label="Hidden by you">
    <h4>Hidden by you</h4>
    <p>Undo returns a snoozed or dismissed candidate to your list, unconfirmed. It changes only your own list.</p>
    {hiddenError && <p role="alert">Your hidden choices could not be loaded.</p>}
    {hidden && !hidden.items.length && <p>You have no active snooze or dismissal.</p>}
    {hidden && <ul>{hidden.items.map(row => <li key={row.code}>{choiceText(row)}
      <div className="memory-actions"><button disabled={busy} onClick={() => void undo(row)}>Undo</button></div>
    </li>)}</ul>}
    {hidden?.truncated && <p>Only the {hidden.items.length} most recent choices are shown.</p>}
  </section></>;
}
