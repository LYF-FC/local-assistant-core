import type { NextActionList } from "./calendars-api";
import { nextActionText } from "./daily-overview";

// Read-only: fixed rules suggest, nothing here acts.
export default function NextActions({ actions }: { actions: NextActionList }) {
  return <section aria-label="Suggested next actions">
    <h4>Suggested next actions</h4>
    {!actions.items.length && <p>No suggestion from the records checked. This does not mean nothing is needed.</p>}
    <ul>{actions.items.map(row => <li key={`${row.action}:${row.source.id}`}>{nextActionText(row)}</li>)}</ul>
    {actions.truncated && <p>This list is incomplete; more records exist than are shown.</p>}
  </section>;
}
