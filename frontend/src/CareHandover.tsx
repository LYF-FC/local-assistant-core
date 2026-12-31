import { useState } from "react";
import { clockLabel } from "./care-api";
import { doctorParts, handoverText, hoursAgo, loadDoctor, loadHandover } from "./care-questions";
import type { DoctorPage, DoctorPart, Handover } from "./care-questions";

/** Spec 149: one screen for the parent who takes over, and a page to print for the doctor. Facts only, as recorded. */
export default function CareHandover({ journalId, csrf, timezone, onError }: { journalId: string; csrf: string; timezone: string; onError: (err: unknown) => void }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Handover | null>(null);
  const [page, setPage] = useState<DoctorPage | null>(null);
  const [days, setDays] = useState(14);
  const [parts, setParts] = useState<DoctorPart[]>(doctorParts.map(([p]) => p).filter(p => p !== "notes" && p !== "moods"));
  const [questions, setQuestions] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState("");
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setCopied("");
    try { await action(); } catch (err) { onError(err); } finally { setBusy(false); }
  }
  const since = (hours: number) => run(async () => setData(await loadHandover(journalId, hoursAgo(new Date(), hours), csrf)));
  const copy = () => run(async () => {
    if (!data) return;
    try { await navigator.clipboard.writeText(`Since ${clockLabel(data.since, timezone)}\n\n${handoverText(data)}`); setCopied("Copied. A copy you send cannot be taken back."); }
    catch { setCopied("The phone did not allow copying. Select the text instead."); }
  });
  const asked = questions.split("\n").map(q => q.trim()).filter(Boolean).slice(0, 5);
  return <section aria-label="Handover" className="care-handover"><h3>Since you left</h3>
    <div className="care-days">{[2, 4, 8, 12, 24].map(h => <button key={h} type="button" disabled={busy} onClick={() => void since(h)}>Last {h} h</button>)}</div>
    {data && <div role="group" aria-label="What happened"><p>Since {clockLabel(data.since, timezone)}:</p>{data.sections.map(s => <div key={s.title}><h4>{s.title}</h4><ul>{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul></div>)}
      {data.truncated && <p role="note">There are more entries than Butler could read here.</p>}
      <button type="button" disabled={busy} onClick={() => void copy()}>Copy as text</button> <button type="button" onClick={() => setData(null)}>Close</button>{copied && <p role="status">{copied}</p>}</div>}
    <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide the doctor's page" : "Page for the doctor"}</button>
    {open && <div role="group" aria-label="Page for the doctor">
      <label>Days to include<select aria-label="Days to include" value={days} onChange={e => { setDays(Number(e.target.value)); setPage(null); }}>{[7, 14, 28, 60, 90].map(d => <option key={d} value={d}>{d}</option>)}</select></label>
      <fieldset><legend>Include</legend>{doctorParts.map(([p, name]) => <label key={p}><input type="checkbox" checked={parts.includes(p)} onChange={e => { setParts(e.target.checked ? [...parts, p] : parts.filter(x => x !== p)); setPage(null); }} />{name}</label>)}</fieldset>
      <label>Questions to ask, one per line. They are printed and not saved.<textarea aria-label="Questions to ask" rows={3} maxLength={600} value={questions} onChange={e => setQuestions(e.target.value)} /></label>
      <button type="button" disabled={busy || parts.length === 0} onClick={() => void run(async () => setPage(await loadDoctor(journalId, days, parts, csrf)))}>Prepare the page</button>
      {page && <><button type="button" onClick={() => window.print()}>Print or save as PDF</button>
        <article className="care-print" aria-label="Printed page"><h2>Childcare record, {page.from} to {page.to}</h2><p>As recorded by the parents. Times are {page.timezone}. A day without an entry does not mean that nothing happened.</p>
          {asked.length > 0 && <><h3>Our questions</h3><ol>{asked.map((q, i) => <li key={i}>{q}</li>)}</ol></>}
          {page.truncated && <p>Not every entry of this period could be read. Choose fewer days.</p>}
          {page.sections.map(s => <section key={s.part}><h3>{s.title}</h3>{s.rows.length ? <table><thead><tr>{s.columns.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead><tbody>{s.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table> : <p>Nothing recorded.</p>}
            {s.missing > 0 && <p>{s.missing} more are not shown.</p>}{s.days_without.length > 0 && <p>No entry on {s.days_without.length} of these days: {s.days_without.map(d => d.slice(5)).join(", ")}.</p>}</section>)}</article></>}
    </div>}
  </section>;
}
