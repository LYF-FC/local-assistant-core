import { clock, daySummary } from "./care-summary";
import type { Timeline } from "./care-api";

const WIDTH = 288, PAD = 6;
const x = (minute: number) => PAD + (minute / 1440) * (WIDTH - 2 * PAD);

/** Spec 135. Position carries the time and the row carries the kind, so no color has to be told apart. Every value is also
 * in words, and the timeline below holds each entry. */
export default function CareDaySummary({ timeline }: { timeline: Timeline }) {
  const rows = daySummary(timeline);
  if (!rows.length) return null;
  const cut = timeline.truncated.entries || timeline.truncated.date_only || timeline.truncated.uncertain;
  return <section aria-label="Day summary" className="care-summary"><h4>At a glance</h4>
    {cut && <p role="note" className="error">Some entries of this day are not counted here.</p>}
    <ul>{rows.map(row => <li key={row.type}>
      <p><strong>{row.type.charAt(0).toUpperCase() + row.type.slice(1)}</strong> {row.count}{row.detail && ` · ${row.detail}`}{row.untimed > 0 && ` · ${row.untimed} without a time`}</p>
      {row.minutes.length > 0 && <svg viewBox={`0 0 ${WIDTH} 14`} role="img" aria-label={`${row.type} at ${row.minutes.map(clock).join(", ")}`}>
        <line x1={PAD} x2={WIDTH - PAD} y1="7" y2="7" />
        {[0, 360, 720, 1080, 1440].map(m => <line key={m} x1={x(m)} x2={x(m)} y1="4" y2="10" />)}
        {row.minutes.map((m, i) => <circle key={`${m}-${i}`} cx={x(m)} cy="7" r="4.5"><title>{clock(m)}</title></circle>)}
      </svg>}
    </li>)}</ul>
    {rows.some(row => row.minutes.length > 0) && <p className="care-hours hint" aria-hidden="true"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></p>}
  </section>;
}
