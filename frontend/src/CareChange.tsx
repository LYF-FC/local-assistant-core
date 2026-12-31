import { describeValues, occurrenceLabel } from "./care-api";
import type { Change, ChangeOption, Entry } from "./care-api";

const title = (type: string) => type.charAt(0).toUpperCase() + type.slice(1);
const line = (entry: Entry, timezone: string) => [occurrenceLabel(entry.occurrence, timezone), describeValues(entry.values)].filter(Boolean).join(" · ");

/** Spec 146: what a spoken correction would change, before and after. Nothing changes until the parent says so. */
export default function CareChange({ change, timezone, busy, onApply, onOpen, onEntry, onCancel }: { change: Change; timezone: string; busy: boolean; onApply: (option: ChangeOption) => void; onOpen: (entry: Entry) => void; onEntry: () => void; onCancel: () => void }) {
  const remove = change.action === "remove";
  return <section aria-label="Correction" className="care-answer"><h3>{change.text}</h3>
    {change.options.length > 0 && <ul className="memory-list">{change.options.map((o, i) => {
      const after = { ...o.entry, values: o.values ?? o.entry.values, occurrence: o.occurrence ? { ...o.entry.occurrence, precision: "exact" as const, at: o.occurrence.at, on: null } : o.entry.occurrence };
      return <li key={`${o.entry.id}-${i}`}><p><strong>{title(o.entry.type)}</strong>{o.entry.actor && ` · saved by ${o.entry.actor.display_name}`}</p>
        <p>{remove || !change.understood ? "" : "Before: "}{line(o.entry, timezone)}</p>
        {!remove && change.understood && <p role="status"><strong>After: {line(after, timezone)}</strong></p>}
        {o.warning && <p role="alert">{o.warning}</p>}
        {o.again && <p role="alert">Another dose is saved within 4 hours: {line(o.again, timezone)}. Is it the same one?</p>}
        {change.understood && <button type="button" disabled={busy} onClick={() => onApply(o)}>{remove ? "Remove" : "Change"}</button>} <button type="button" disabled={busy} onClick={() => onOpen(o.entry)}>Open</button></li>; })}</ul>}
    <button type="button" onClick={onCancel}>Cancel</button> <button type="button" disabled={busy} onClick={onEntry}>It is a new entry</button>
  </section>;
}
