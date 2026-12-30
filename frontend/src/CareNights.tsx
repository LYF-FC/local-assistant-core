import { useEffect, useState } from "react";
import { describeValues, occurrenceLabel } from "./care-api";
import type { Entry } from "./care-api";
import { dayText, lengthText, loadNights, nightText, reasonText } from "./care-nights";
import type { Nights, Range } from "./care-nights";

/** Last night, and typical values from the nights the parents logged (spec 141). A night is logged by telling Butler, like
 * everything else. No score, no target, no advice. */
export default function CareNights({ journalId, readAt, csrf, timezone, onOpen, onError }: { journalId: string; readAt: string; csrf: string; timezone: string; onOpen: (entry: Entry) => void; onError: (err: unknown) => void }) {
  const [data, setData] = useState<Nights | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    loadNights(journalId, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setData(next); }).catch(err => { if (!controller.signal.aborted) onError(err); });
    return () => controller.abort();
  }, [journalId, readAt, csrf, onError]);
  if (!data) return null;
  const last = data.nights.find(n => n.wake_date === data.today), earlier = data.nights.filter(n => n !== last);
  const range = (r: Range) => `${r.middle} (half of them ${r.low} to ${r.high})`;
  return <section aria-label="Night sleep" className="care-nights"><h3>Last night</h3>
    {last ? <p>{nightText(last, timezone)}</p> : data.asleep_since ? <p>Asleep since {occurrenceLabel({ precision: "exact", at: data.asleep_since }, timezone)}.</p> : <p>Not logged. You can write “asleep for the night at 20:30” and “up for the day at 7:00”.</p>}
    {data.to_check.length > 0 && <div role="note"><p>These nights are not counted yet:</p><ul>{data.to_check.map(p => <li key={p.entry_ids.join()}>{reasonText(p.reason)} {p.entry_ids.map(id => { const e = data.entries.find(x => x.id === id); return e && <button key={id} type="button" className="care-entry" onClick={() => onOpen(e)}>{e.occurrence.at && dayText(e.occurrence.at, timezone)} {occurrenceLabel(e.occurrence, timezone)} {describeValues(e.values)}</button>; })}</li>)}</ul></div>}
    <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide nights" : "Nights and trends"}</button>
    {open && <>{data.periods.map(p => <div key={p.days}><h4>Last {p.days} days: {p.nights} {p.nights === 1 ? "night" : "nights"}</h4>
        {p.typical ? <ul><li>Asleep at {range(p.typical.onset)}</li><li>Up at {range(p.typical.wake)}</li><li>Overnight span {lengthText(p.typical.span.middle)} (half of them {lengthText(p.typical.span.low)} to {lengthText(p.typical.span.high)})</li><li>Midpoint {range(p.typical.midpoint)}</li></ul> : <p>Typical values appear from {p.needed} complete nights.</p>}</div>)}
      {data.usual_onset && <p>Usually asleep between {data.usual_onset.from} and {data.usual_onset.to}, over {data.usual_onset.nights} nights. This is what was observed, not a recommended bedtime.</p>}
      {earlier.length > 0 && <><h4>Earlier nights</h4><ul>{earlier.map(n => <li key={n.end}><strong>{n.wake_date}</strong> {nightText(n, timezone)}</li>)}</ul></>}</>}
  </section>;
}
