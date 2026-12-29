import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { correctEntry, describeValues, occurrenceLabel, shiftDay } from "./care-api";
import type { Entry, Proposal } from "./care-api";
import { amountText, changedSince, courseText, doseProposal, emptyPlan, instructionText, loadDoses, loadReminders, markReminder, nextText, planForm, savePlan, slotText, toContent, whenText } from "./care-reminders";
import type { Doses, Plan, PlanForm, Reminder, Reminders, Source } from "./care-reminders";

type Shared = { journalId: string; csrf: string; timezone: string; onError: (err: unknown) => void; onReview: (proposal: Proposal) => void; onOpen: (entry: Entry) => void };

/** Medicine and vitamin reminders both parents share, and the plans behind them (spec 140). Butler repeats what a parent
 * entered. It proposes no medicine, amount or interval and never says that a dose may be given. */
export default function CareReminders({ readAt, onChanged, ...shared }: Shared & { readAt: string; onChanged: () => void }) {
  const { journalId, csrf, timezone, onError, onReview, onOpen } = shared;
  const [data, setData] = useState<Reminders | null>(null);
  const [round, setRound] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [showPlans, setShowPlans] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    loadReminders(journalId, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setData(next); }).catch(err => { if (!controller.signal.aborted) onError(err); });
    return () => controller.abort();
  }, [journalId, readAt, round, csrf, onError]);
  // The page is often left open: what is due follows the clock.
  useEffect(() => { const timer = setInterval(() => setRound(n => n + 1), 5 * 60000); return () => clearInterval(timer); }, []);
  const run = useCallback(async (work: () => Promise<"saved" | "changed">, done: string) => {
    setBusy(true); setMessage("");
    try { const result = await work(); setMessage(result === "saved" ? done : "This changed since you opened it. Look at it again; nothing was saved."); setRound(n => n + 1); return result === "saved"; }
    catch (err) { onError(err); return false; } finally { setBusy(false); }
  }, [onError]);
  if (!data) return <section aria-label="Reminders" className="care-reminders"><h3>Reminders</h3><p>Loading…</p></section>;
  const planOf = (id: string) => data.plans.find(p => p.plan_id === id);
  const entry = (id: string) => data.entries.find(e => e.id === id);
  const review = (plan: Plan, slot: Reminder | null) => { onReview(doseProposal(plan, slot, data.now, timezone)); setMessage("Added to “Review before saving”. It is not saved yet."); };
  const line = (r: Reminder) => {
    const plan = planOf(r.plan_id), early = r.day < data.today, label = `${r.name}, ${early ? "yesterday " : ""}${r.slot === "day" ? "any time" : r.slot}`;
    const target = { subject: "plan" as const, subject_id: r.plan_id, day: r.day, slot: r.slot, revision: r.revision };
    return <li key={`${r.plan_id} ${r.day} ${r.slot}`}><strong>{early ? `Yesterday${r.slot === "day" ? "" : ` ${r.slot}`}` : slotText(r.slot)}</strong> {r.name}{amountText(r) && ` · ${amountText(r)}`}{plan && changedSince(plan, r) && <span className="hint"> · the plan has changed since</span>}
      {r.status === "given" && r.entry_ids.map(id => { const e = entry(id); return e && <button key={id} type="button" className="care-entry" onClick={() => onOpen(e)}>Given · {occurrenceLabel(e.occurrence, timezone)} · {e.actor?.display_name ?? "A parent"}</button>; })}
      {r.status === "cleared" && <> · cleared by {r.cleared_by?.display_name ?? "a parent"}, no dose recorded <button type="button" disabled={busy} aria-label={`Show again: ${label}`} onClick={() => void run(() => markReminder(journalId, target, "restored", csrf), "Shown again for both parents.")}>Show again</button></>}
      {r.status === "later" && <span className="hint"> · later today</span>}{r.status === "not_recorded" && <span className="hint"> · not recorded</span>}
      {r.status !== "given" && r.status !== "cleared" && plan && <span className="care-food-actions"><button type="button" disabled={busy} aria-label={`Given: ${label}`} onClick={() => review(plan, r)}>Given</button><button type="button" disabled={busy} aria-label={`Clear: ${label}`} onClick={() => void run(() => markReminder(journalId, target, "cleared", csrf), "Cleared for both parents. No dose was recorded.")}>Clear</button></span>}</li>;
  };
  const answer = (e: Entry, plan: string, slot: string) => void run(async () => { const result = await correctEntry(journalId, e.id, { expected_revision: e.revision, values: { plan, slot } }, csrf); if (result.kind !== "saved") return "changed"; onChanged(); return "saved"; }, "Saved for both parents.");
  const timed = data.plans.filter(p => p.active && (p.course.state === "running") && (p.next || p.content.when === "needed"));
  const quiet = !data.reminders.length && !data.vaccines.length && !data.unclear.length && !timed.length;
  return <section aria-label="Reminders" className="care-reminders"><h3>Reminders</h3>
    {quiet && <p>Nothing to remember today.</p>}
    {data.reminders.length > 0 && <ul>{data.reminders.map(line)}</ul>}
    {data.unclear.map(u => { const e = entry(u.entry_id); return e && <div key={u.entry_id} role="group" aria-label="Which reminder was this dose for?"><p>{describeValues(e.values)} at {occurrenceLabel(e.occurrence, timezone)}, saved by {e.actor?.display_name ?? "a parent"}: which reminder was it for?</p>
      {u.choices.map(c => <button type="button" key={`${c.plan_id} ${c.slot}`} disabled={busy} onClick={() => answer(e, c.plan_id, c.slot)}>{c.name} {c.slot.endsWith("day") ? "of the day" : c.slot.slice(11)}</button>)}
      <button type="button" disabled={busy} onClick={() => answer(e, u.choices[0].plan_id, "extra")}>None, an extra dose</button></div>; })}
    {timed.length > 0 && <ul>{timed.map(p => <li key={p.plan_id}><strong>{p.content.name}</strong>{amountText(p.content) && ` · ${amountText(p.content)}`}{p.next && ` · ${nextText(p.next, p.content.instruction?.min_interval_min ?? 0, timezone, data.today)}`}
      {p.next?.state === "unclear" && p.next.entry_ids.map(id => { const e = entry(id); return e && <button key={id} type="button" onClick={() => onOpen(e)}>Open the entry of {occurrenceLabel(e.occurrence, timezone)}</button>; })}
      {p.content.when === "needed" && <button type="button" disabled={busy} aria-label={`Record a dose: ${p.content.name}`} onClick={() => review(p, null)}>Record a dose</button>}</li>)}</ul>}
    {data.vaccines.length > 0 && <><h4>Vaccines coming up</h4><ul>{data.vaccines.map(v => { const e = entry(v.entry_id), name = String(e?.values.name ?? "Vaccine"); const target = { subject: "vaccine" as const, subject_id: v.entry_id, day: v.day, slot: "day", revision: v.revision };
      return e && <li key={v.entry_id}><button type="button" className="care-entry" onClick={() => onOpen(e)}><strong>{v.day}</strong> {name}{v.day < data.today && " · the date has passed"}</button>
        {v.status === "cleared" ? <> cleared by {v.cleared_by?.display_name ?? "a parent"} <button type="button" disabled={busy} aria-label={`Show again: ${name}`} onClick={() => void run(() => markReminder(journalId, target, "restored", csrf), "Shown again for both parents.")}>Show again</button></> : <button type="button" disabled={busy} aria-label={`Clear: ${name}`} onClick={() => void run(() => markReminder(journalId, target, "cleared", csrf), "Cleared for both parents. The vaccine stays planned.")}>Clear</button>}</li>; })}</ul></>}
    {message && <p role="status">{message}</p>}
    <button type="button" aria-expanded={showPlans} onClick={() => setShowPlans(!showPlans)}>{showPlans ? "Hide medicine plans" : "Medicine plans"}</button>
    {showPlans && <Plans data={data} busy={busy} run={run} {...shared} />}
  </section>;
}

function Plans({ data, busy, run, journalId, csrf, timezone, onError, onOpen }: Shared & { data: Reminders; busy: boolean; run: (work: () => Promise<"saved" | "changed">, done: string) => Promise<boolean> }) {
  const [editing, setEditing] = useState<{ plan: Plan | null; id: string } | null>(null);
  const current = data.plans.filter(p => p.active && p.course.state !== "finished"), past = data.plans.filter(p => !current.includes(p));
  const view = (p: Plan) => { const i = p.content.instruction; return <li key={p.plan_id}><strong>{p.content.name}</strong>{amountText(p.content) && ` · ${amountText(p.content)}`} · {whenText(p.content)} · from {p.content.starts_on}{p.content.ends_on && ` to ${p.content.ends_on}`} · {courseText(p.course)}
    {i && <p className="hint">Instruction from the {i.source === "other" ? "parents" : i.source}: {instructionText(i)}. Checked by {p.checked?.by?.display_name ?? "a parent"} on {p.checked?.on}.</p>}
    {p.newer_weight && <p role="note">The journal has a newer weight: {Number(p.newer_weight.weight_g) / 1000} kg on {p.newer_weight.on}. Check whether the instruction still fits.</p>}
    <button type="button" disabled={busy} aria-label={`Change: ${p.content.name}`} onClick={() => setEditing({ plan: p, id: p.plan_id })}>Change</button>
    {p.active ? <button type="button" disabled={busy} aria-label={`Stop: ${p.content.name}`} onClick={() => void run(() => savePlan(journalId, { ...p, active: false }, false, csrf), "Stopped for both parents. Its history stays.")}>Stop</button> : <button type="button" disabled={busy} aria-label={`Start again: ${p.content.name}`} onClick={() => void run(() => savePlan(journalId, { ...p, active: true }, false, csrf), "Started again for both parents.")}>Start again</button>}</li>; };
  return <div className="care-plans"><h4>Medicine plans</h4>
    {current.length ? <ul>{current.map(view)}</ul> : <p>No plan yet.</p>}
    {past.length > 0 && <><h4>Finished or stopped</h4><ul>{past.map(view)}</ul></>}
    {editing ? <PlanEditor key={editing.id} plan={editing.plan} today={data.today} busy={busy} onClose={() => setEditing(null)} onSave={async (content, checked) => { if (await run(() => savePlan(journalId, { plan_id: editing.id, revision: editing.plan?.revision ?? 0, active: true, content }, checked, csrf), "Plan saved for both parents.")) setEditing(null); }} />
      : <button type="button" onClick={() => setEditing({ plan: null, id: crypto.randomUUID() })}>Add a plan</button>}
    <History data={data} journalId={journalId} csrf={csrf} timezone={timezone} onError={onError} onOpen={onOpen} />
  </div>;
}

function PlanEditor({ plan, today, busy, onSave, onClose }: { plan: Plan | null; today: string; busy: boolean; onSave: (content: Plan["content"], checked: boolean) => Promise<void>; onClose: () => void }) {
  const [form, setForm] = useState<PlanForm>(() => plan ? planForm(plan.content) : emptyPlan(today));
  const [problem, setProblem] = useState("");
  const set = (change: Partial<PlanForm>) => { setForm({ ...form, ...change }); setProblem(""); };
  function submit(event: FormEvent) {
    event.preventDefault();
    const result = toContent(form, plan?.content);
    if ("problem" in result) { setProblem(result.problem); return; }
    void onSave(result.content, form.source !== "" && form.checked);
  }
  const result = toContent({ ...form, checked: true }, plan?.content);
  const days = "content" in result && result.content.ends_on ? Math.round((Date.parse(result.content.ends_on) - Date.parse(result.content.starts_on)) / 86400000) + 1 : 0;
  const slots = form.when === "times" ? [...new Set(form.times.filter(Boolean))].sort() : form.when === "daily" ? ["any time"] : [];
  const field = (name: "name" | "amount" | "unit" | "hours" | "most" | "weight" | "text", label: string, max: number, mode?: "decimal" | "numeric") => <label>{label}<input aria-label={label} value={form[name]} maxLength={max} inputMode={mode} onChange={e => set({ [name]: e.target.value })} /></label>;
  return <form aria-label={plan ? `Change the plan ${plan.content.name}` : "New medicine plan"} onSubmit={submit}><fieldset disabled={busy}>
    <label>Kind<select aria-label="Kind" value={form.kind} onChange={e => set({ kind: e.target.value as PlanForm["kind"] })}><option value="medicine">Medicine</option><option value="vitamin">Vitamin</option></select></label>
    {field("name", "Name of the medicine or vitamin", 64)}{field("amount", "Amount, if you want it shown", 9, "decimal")}{field("unit", "Unit, as written on the box", 32)}
    <label>When<select aria-label="When" value={form.when} onChange={e => set({ when: e.target.value as PlanForm["when"] })}><option value="times">At fixed times</option><option value="daily">Once a day, any time</option><option value="needed">Only when needed</option></select></label>
    {form.when === "times" && <div role="group" aria-label="Times">{form.times.map((time, i) => <label key={i}>Time {i + 1}<input aria-label={`Time ${i + 1}`} type="time" value={time} onChange={e => set({ times: form.times.map((t, k) => k === i ? e.target.value : t) })} />{form.times.length > 1 && <button type="button" aria-label={`Remove time ${i + 1}`} onClick={() => set({ times: form.times.filter((_, k) => k !== i) })}>Remove</button>}</label>)}
      {form.times.length < 8 && <button type="button" onClick={() => set({ times: [...form.times, ""] })}>Add a time</button>}</div>}
    <label>First day<input aria-label="First day" type="date" value={form.starts_on} onChange={e => set({ starts_on: e.target.value })} /></label>
    <label>Last day, if there is one<input aria-label="Last day" type="date" value={form.ends_on} min={form.starts_on} onChange={e => set({ ends_on: e.target.value })} /></label>
    {days > 0 && slots.length > 0 && <p className="hint">{days * slots.length} reminders: first {form.starts_on} {slots[0]}, last {form.ends_on} {slots[slots.length - 1]}.</p>}
    <label>Instruction<select aria-label="Instruction" value={form.source} onChange={e => set({ source: e.target.value as "" | Source })}><option value="">None entered</option><option value="prescription">From the prescription</option><option value="leaflet">From the leaflet</option><option value="doctor">From the doctor</option><option value="other">Other</option></select></label>
    {form.source && <>{field("hours", "Shortest time between two doses, in hours", 5, "decimal")}{field("most", "Most doses in 24 hours", 2, "numeric")}{field("weight", "For which weight, in kg", 6, "decimal")}{field("text", "In words, if you like", 200)}
      <label><input aria-label="I checked this on the prescription, the leaflet or with the doctor" type="checkbox" checked={form.checked} onChange={e => set({ checked: e.target.checked })} />I checked this on the prescription, the leaflet or with the doctor</label>
      <p className="hint">Butler shows a next possible time only from the hours you enter here, counting doses from both parents. It never works out a dose.</p></>}
    {problem && <p role="alert" className="error">{problem}</p>}
    <button type="submit">Save plan</button><button type="button" onClick={onClose}>Close</button></fieldset></form>;
}

function History({ data, journalId, csrf, timezone, onError, onOpen }: { data: Reminders } & Pick<Shared, "journalId" | "csrf" | "timezone" | "onError" | "onOpen">) {
  const [open, setOpen] = useState(false);
  const [span, setSpan] = useState({ first: shiftDay(data.today, -30), last: data.today });
  const [planId, setPlanId] = useState("");
  const [status, setStatus] = useState<"all" | "given" | "cleared">("all");
  const [doses, setDoses] = useState<Doses | null>(null);
  const valid = span.first !== "" && span.last !== "" && span.first <= span.last && shiftDay(span.first, 366) >= span.last;
  useEffect(() => {
    if (!open || !valid) return;
    const controller = new AbortController();
    loadDoses(journalId, { ...span, ...(planId ? { plan_id: planId } : {}) }, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setDoses(next); }).catch(err => { if (!controller.signal.aborted) { setOpen(false); onError(err); } });
    return () => controller.abort();
  }, [open, valid, journalId, span, planId, data.now, csrf, onError]);
  const day = (e: Entry) => e.occurrence.on ?? (e.occurrence.at ? new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(e.occurrence.at)) : "");
  return <section aria-label="Dose history"><button type="button" aria-expanded={open} onClick={() => { setDoses(null); setOpen(!open); }}>{open ? "Hide dose history" : "Dose history"}</button>
    {open && <><label>Medicine<select aria-label="Medicine" value={planId} onChange={e => setPlanId(e.target.value)}><option value="">All</option>{data.plans.map(p => <option key={p.plan_id} value={p.plan_id}>{p.content.name} from {p.content.starts_on}</option>)}</select></label>
      <label>Show<select aria-label="Show" value={status} onChange={e => setStatus(e.target.value as typeof status)}><option value="all">Doses and cleared reminders</option><option value="given">Doses</option><option value="cleared">Cleared reminders</option></select></label>
      <label>From<input aria-label="From" type="date" value={span.first} onChange={e => setSpan({ ...span, first: e.target.value })} /></label><label>To<input aria-label="To" type="date" value={span.last} onChange={e => setSpan({ ...span, last: e.target.value })} /></label>
      {!valid && <p className="hint">Choose two days, at most one year apart.</p>}
      {valid && !doses && <p>Loading…</p>}
      {valid && doses && <>{doses.truncated && <p role="note" className="error">Only the 200 most recent are shown. Choose fewer days.</p>}
        {status !== "cleared" && (doses.given.length ? <ul>{doses.given.map(e => <li key={e.id}><button type="button" className="care-entry" onClick={() => onOpen(e)}><strong>{day(e)}</strong> {e.occurrence.precision === "exact" && occurrenceLabel(e.occurrence, timezone)} {describeValues(e.values)}{e.note && ` · ${e.note}`} · {e.actor?.display_name ?? "A parent"}</button></li>)}</ul> : <p>No dose recorded in these days.</p>)}
        {status !== "given" && doses.cleared.length > 0 && <><h4>Cleared, no dose recorded</h4><ul>{doses.cleared.map(c => <li key={`${c.name} ${c.day} ${c.slot}`}><strong>{c.day}</strong> {c.name} {c.slot === "day" ? "" : c.slot} · {c.by?.display_name ?? "a parent"}</li>)}</ul></>}</>}</>}
  </section>;
}
