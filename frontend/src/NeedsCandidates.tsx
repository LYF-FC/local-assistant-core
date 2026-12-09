import type { Needs } from "./calendars-api";
import { needText } from "./daily-overview";

// Read-only by design: nothing on a candidate confirms, creates or changes anything.
export default function NeedsCandidates({ needs }: { needs: Needs }) {
  return <section aria-label="Needs candidates">
    <h4>Needs candidates (unconfirmed)</h4>
    {!needs.items.length && <p>No candidate from the records checked. This does not mean nothing is needed.</p>}
    <ul>{needs.items.map(row => <li key={row.code}>{needText(row)}</li>)}</ul>
    {needs.truncated && <p>This candidate list is incomplete; more records exist than were examined or shown.</p>}
  </section>;
}
