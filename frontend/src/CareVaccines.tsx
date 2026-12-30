import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { loadVaccines, localTime } from "./care-api";
import type { Entry, Proposal, Vaccines } from "./care-api";
import { emptyVaccine, vaccineProposal } from "./care-vaccines";
import type { VaccineForm } from "./care-vaccines";

/** Vaccines given and planned (spec 138). Planned dates are the ones the parents wrote: Butler proposes none and reminds of none. */
export default function CareVaccines({ journalId, readAt, csrf, timezone, onOpen, onReview, onError }: { journalId: string; readAt: string; csrf: string; timezone: string; onOpen: (entry: Entry) => void; onReview: (proposal: Proposal) => void; onError: (err: unknown) => void }) {
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<Vaccines | null>(null);
  const [form, setForm] = useState<VaccineForm>(emptyVaccine);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    loadVaccines(journalId, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setList(next); }).catch(err => { if (!controller.signal.aborted) { setOpen(false); onError(err); } });
    return () => controller.abort();
  }, [open, journalId, readAt, csrf, onError]);
  const day = (e: Entry) => e.occurrence.on ?? (e.occurrence.at ? `${new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(e.occurrence.at))} ${localTime(e.occurrence.at, timezone)}` : "date not recorded");
  const line = (e: Entry) => <li key={e.id}><button type="button" className="care-entry" onClick={() => onOpen(e)}><strong>{day(e)}</strong> {String(e.values.name ?? "name not recorded")}{e.values.status === "planned" && e.occurrence.on && list && e.occurrence.on < list.today ? " · the date has passed" : ""}
    {(["doctor", "address", "phone", "lot"] as const).filter(f => e.values[f]).map(f => <span key={f} className="hint"> · {f === "lot" ? "lot " : ""}{String(e.values[f])}</span>)}</button></li>;
  const field = (name: "name" | "doctor" | "address" | "phone" | "lot", label: string, required = false) => <label>{label}<input aria-label={label} value={form[name]} required={required} maxLength={name === "doctor" || name === "address" ? 200 : name === "phone" ? 32 : 64} inputMode={name === "phone" ? "tel" : undefined} onChange={e => { setForm({ ...form, [name]: e.target.value }); setSent(false); }} /></label>;
  function add(event: FormEvent) {
    event.preventDefault();
    const proposal = vaccineProposal(form);
    if (!proposal) return;
    onReview(proposal);
    // The doctor stays filled in: several vaccines are often given in one visit.
    setForm({ ...form, name: "", lot: "" }); setSent(true);
  }
  return <section aria-label="Vaccines" className="care-foods"><button type="button" aria-expanded={open} onClick={() => { setList(null); setOpen(!open); }}>{open ? "Hide vaccines" : "Show vaccines"}</button>
    {open && !list && <p>Loading…</p>}
    {open && list && <><h3>Vaccines</h3>
      {list.truncated && <p role="note" className="error">Only the 200 most recent vaccine entries are shown.</p>}
      <h4>Next</h4>{list.planned.length ? <ul>{list.planned.map(line)}</ul> : <p>None written down.</p>}
      <h4>Given</h4>{list.given.length ? <ul>{list.given.map(line)}</ul> : <p>None recorded.</p>}
      <p className="hint">Open a planned vaccine to mark it as given, with its real date.</p>
      <form aria-label="Add a vaccine" onSubmit={add}><h4>Add a vaccine</h4>
        <label>Status<select aria-label="Status" value={form.status} onChange={e => { setForm({ ...form, status: e.target.value as VaccineForm["status"] }); setSent(false); }}><option value="given">Given</option><option value="planned">Planned</option></select></label>
        <label>{form.status === "given" ? "Date given" : "Planned date, if known"}<input aria-label="Vaccine date" type="date" required={form.status === "given"} max={form.status === "given" ? list.today : undefined} value={form.date} onChange={e => { setForm({ ...form, date: e.target.value }); setSent(false); }} /></label>
        {field("name", "Vaccine name", true)}{field("doctor", "Doctor")}{field("address", "Doctor's address")}{field("phone", "Doctor's phone")}{field("lot", "Lot number")}
        <button type="submit">Add to review</button>
        {sent && <p role="status">Added to “Review before saving”. It is not saved yet.</p>}</form></>}
  </section>;
}
