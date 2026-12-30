import { CareError, clockLabel, parseEntry, shiftDay, zonedInstant } from "./care-api";
import type { Entry, Person, Proposal, Values } from "./care-api";

// Spec 140: medicine plans and the reminders both parents share. Nothing here proposes a medicine, an amount or an
// interval: every number shown was entered by a parent. Pure apart from the requests, so it can be tested without a browser.
export type Source = "prescription" | "leaflet" | "doctor" | "other";
export type Instruction = { source: Source; min_interval_min?: number; max_per_day?: number; weight_kg?: string; text?: string };
export type PlanContent = { kind: "medicine" | "vitamin"; name: string; amount?: string; unit?: string; when: "times" | "daily" | "needed"; times?: string[]; starts_on: string; ends_on?: string; instruction?: Instruction };
export type Course = { state: "ahead" | "running" | "finished" | "stopped"; days_left?: number | null; total?: number; reminders?: string[] };
export type Next = { state: "no_dose" } | { state: "unclear"; entry_ids: string[] } | { state: "waiting" | "over"; at: string; last_at: string; last_name: string };
export type Plan = { plan_id: string; revision: number; active: boolean; content: PlanContent; written_by: Person | null; written_at: string; checked: { by: Person | null; on: string } | null; course: Course; next: Next | null; newer_weight: { weight_g: string; on: string } | null };
export type Product = Pick<PlanContent, "kind" | "name" | "amount" | "unit">;
/** The product and amount are those of the plan when the reminder was due, not of a later change. */
export type Reminder = Product & { plan_id: string; revision: number; day: string; slot: string; status: "given" | "cleared" | "not_recorded" | "due" | "later"; entry_ids: string[]; cleared_by: Person | null };
export type DueVaccine = { entry_id: string; revision: number; day: string; status: "due" | "cleared"; cleared_by: Person | null };
export type Unclear = { entry_id: string; choices: { plan_id: string; name: string; slot: string }[] };
export type Reminders = { today: string; now: string; plans: Plan[]; reminders: Reminder[]; vaccines: DueVaccine[]; unclear: Unclear[]; entries: Entry[] };
export type Doses = { given: Entry[]; cleared: { name: string; day: string; slot: string; by: Person | null }[]; truncated: boolean };

function invalid(): never { throw new Error("Invalid journal response"); }
type Raw = Record<string, unknown>;
const object = (v: unknown): v is Raw => typeof v === "object" && v !== null && !Array.isArray(v);
const uuid = (v: unknown): v is string => typeof v === "string" && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(v);
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const isWhen = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const isSlot = (v: unknown): v is string => typeof v === "string" && /^(day|\d{2}:\d{2})$/.test(v);
const text = (v: unknown, max: number): v is string => typeof v === "string" && v.length > 0 && Array.from(v).length <= max;
const count = (v: unknown): v is number => Number.isSafeInteger(v) && (v as number) >= 1;
const one = <T extends string>(v: unknown, options: readonly T[]): T => options.includes(v as T) ? v as T : invalid();
const list = <T>(v: unknown, max: number, read: (item: Raw) => T): T[] => Array.isArray(v) && v.length <= max ? v.map(item => object(item) ? read(item) : invalid()) : invalid();
const person = (v: unknown): Person | null => v === null ? null : object(v) && uuid(v.id) && text(v.display_name, 128) ? { id: v.id, display_name: v.display_name } : invalid();
const ids = (v: unknown): string[] => Array.isArray(v) && v.length <= 200 && v.every(uuid) ? v as string[] : invalid();

function content(v: unknown): PlanContent {
  if (!object(v) || !text(v.name, 64) || !isDay(v.starts_on) || !(v.ends_on === undefined || isDay(v.ends_on)) || !(v.amount === undefined || text(v.amount, 16)) || !(v.unit === undefined || text(v.unit, 32)) || !(v.times === undefined || (Array.isArray(v.times) && v.times.length <= 8 && v.times.every(x => isSlot(x) && x !== "day")))) invalid();
  one(v.kind, ["medicine", "vitamin"]); one(v.when, ["times", "daily", "needed"]);
  if (v.instruction !== undefined) {
    const i = v.instruction;
    if (!object(i) || !(i.min_interval_min === undefined || count(i.min_interval_min)) || !(i.max_per_day === undefined || count(i.max_per_day)) || !(i.weight_kg === undefined || text(i.weight_kg, 16)) || !(i.text === undefined || text(i.text, 200))) invalid();
    one(i.source, ["prescription", "leaflet", "doctor", "other"]);
  }
  return v as PlanContent;
}
function next(v: unknown): Next | null {
  if (v === null) return null;
  if (!object(v)) return invalid();
  if (v.state === "no_dose") return { state: "no_dose" };
  if (v.state === "unclear") return { state: "unclear", entry_ids: ids(v.entry_ids) };
  if (!isWhen(v.at) || !isWhen(v.last_at) || !text(v.last_name, 64)) return invalid();
  return { state: one(v.state, ["waiting", "over"]), at: v.at, last_at: v.last_at, last_name: v.last_name };
}
export function parseReminders(v: unknown, journal: string): Reminders {
  if (!object(v) || v.journal_id !== journal || !isDay(v.today) || !isWhen(v.now) || !Array.isArray(v.entries) || v.entries.length > 1000) return invalid();
  const entries = v.entries.map(parseEntry);
  if (entries.some(e => e.journal_id !== journal)) invalid();
  const known = new Set(entries.map(e => e.id));
  const mentioned = (raw: unknown): string[] => ids(raw).every(i => known.has(i)) ? raw as string[] : invalid();
  return {
    today: v.today, now: v.now, entries,
    plans: list(v.plans, 100, p => {
      const course = p.course, checked = p.checked, weight = p.newer_weight;
      if (!uuid(p.plan_id) || !count(p.revision) || typeof p.active !== "boolean" || !isWhen(p.written_at) || !object(course)) return invalid();
      one(course.state, ["ahead", "running", "finished", "stopped"]);
      if (!(course.days_left === undefined || course.days_left === null || Number.isSafeInteger(course.days_left)) || !(course.reminders === undefined || (Array.isArray(course.reminders) && course.reminders.length <= 6 && course.reminders.every(r => text(r, 16))))) return invalid();
      if (!(checked === null || (object(checked) && isDay(checked.on))) || !(weight === null || (object(weight) && text(weight.weight_g, 16) && isDay(weight.on)))) return invalid();
      const possible = next(p.next);
      if (possible?.state === "unclear") mentioned(possible.entry_ids);
      return { plan_id: p.plan_id, revision: p.revision, active: p.active, content: content(p.content), written_by: person(p.written_by), written_at: p.written_at, checked: checked === null ? null : { by: person((checked as Raw).by), on: (checked as Raw).on as string }, course: course as Course, next: possible, newer_weight: weight as Plan["newer_weight"] };
    }),
    reminders: list(v.reminders, 1600, r => {
      if (!uuid(r.plan_id) || !count(r.revision) || !text(r.name, 64) || !isDay(r.day) || !isSlot(r.slot) || !(r.amount === undefined || text(r.amount, 16)) || !(r.unit === undefined || text(r.unit, 32)) || (r.amount === undefined) !== (r.unit === undefined)) return invalid();
      return { plan_id: r.plan_id, revision: r.revision, kind: one(r.kind, ["medicine", "vitamin"]), name: r.name, ...(r.amount === undefined ? {} : { amount: r.amount as string, unit: r.unit as string }), day: r.day, slot: r.slot, status: one(r.status, ["given", "cleared", "not_recorded", "due", "later"]), entry_ids: mentioned(r.entry_ids), cleared_by: person(r.cleared_by) };
    }),
    vaccines: list(v.vaccines, 200, d => {
      if (!uuid(d.entry_id) || !known.has(d.entry_id) || !count(d.revision) || !isDay(d.day)) return invalid();
      return { entry_id: d.entry_id, revision: d.revision, day: d.day, status: one(d.status, ["due", "cleared"]), cleared_by: person(d.cleared_by) };
    }),
    unclear: list(v.unclear, 200, u => {
      if (!uuid(u.entry_id) || !known.has(u.entry_id)) return invalid();
      const choices = list(u.choices, 200, c => uuid(c.plan_id) && text(c.name, 64) && typeof c.slot === "string" && /^\d{4}-\d{2}-\d{2} (day|\d{2}:\d{2})$/.test(c.slot) ? { plan_id: c.plan_id, name: c.name, slot: c.slot } : invalid());
      return choices.length ? { entry_id: u.entry_id, choices } : invalid();
    }),
  };
}
export function parseDoses(v: unknown, journal: string): Doses {
  if (!object(v) || v.journal_id !== journal || typeof v.truncated !== "boolean" || !Array.isArray(v.given) || v.given.length > 200) return invalid();
  const given = v.given.map(parseEntry);
  if (given.some(e => e.journal_id !== journal || e.type !== "medicine")) invalid();
  return { given, truncated: v.truncated, cleared: list(v.cleared, 200, c => text(c.name, 64) && isDay(c.day) && isSlot(c.slot) ? { name: c.name, day: c.day, slot: c.slot, by: person(c.by) } : invalid()) };
}

async function send(path: string, body: object, csrf: string, signal?: AbortSignal): Promise<{ status: number; json: unknown }> {
  const response = await fetch(`/api/v1/care${path}`, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
  let json: unknown = null;
  try { json = await response.json(); } catch { json = null; }
  return { status: response.status, json };
}
export async function loadReminders(journal: string, csrf: string, signal?: AbortSignal): Promise<Reminders> {
  const { status, json } = await send("/reminders", { journal_id: journal }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseReminders(json, journal);
}
export async function loadDoses(journal: string, span: { first: string; last: string; plan_id?: string }, csrf: string, signal?: AbortSignal): Promise<Doses> {
  const { status, json } = await send("/doses", { journal_id: journal, ...span }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseDoses(json, journal);
}
/** "changed": the other parent was first, or the page is old. The caller reads the list again and nothing was saved. */
async function change(path: string, body: object, csrf: string): Promise<"saved" | "changed"> {
  const { status, json } = await send(path, body, csrf);
  if (status === 200 || status === 201) return "saved";
  if (status === 409 || status === 404) return "changed";
  throw new CareError(status, json);
}
export const savePlan = (journal: string, plan: { plan_id: string; revision: number; active: boolean; content: PlanContent }, checked: boolean, csrf: string) =>
  change("/plans", { journal_id: journal, plan_id: plan.plan_id, expected_revision: plan.revision, active: plan.active, content: plan.content, instruction_checked: checked }, csrf);
export const markReminder = (journal: string, target: { subject: "plan" | "vaccine"; subject_id: string; day: string; slot: string; revision: number }, action: "cleared" | "restored", csrf: string) =>
  change("/reminders/mark", { journal_id: journal, subject: target.subject, subject_id: target.subject_id, day: target.day, slot: target.slot, action, expected_revision: target.revision }, csrf);

export type PlanForm = { kind: "medicine" | "vitamin"; name: string; amount: string; unit: string; when: PlanContent["when"]; times: string[]; starts_on: string; ends_on: string; source: "" | Source; hours: string; most: string; weight: string; text: string; checked: boolean };
export const emptyPlan = (today: string): PlanForm => ({ kind: "medicine", name: "", amount: "", unit: "", when: "times", times: ["08:00"], starts_on: today, ends_on: "", source: "", hours: "", most: "", weight: "", text: "", checked: false });
export function planForm(c: PlanContent): PlanForm {
  const i = c.instruction;
  return { kind: c.kind, name: c.name, amount: c.amount ?? "", unit: c.unit ?? "", when: c.when, times: c.times ?? ["08:00"], starts_on: c.starts_on, ends_on: c.ends_on ?? "", source: i?.source ?? "", hours: i?.min_interval_min ? String(i.min_interval_min / 60) : "", most: i?.max_per_day ? String(i.max_per_day) : "", weight: i?.weight_kg ?? "", text: i?.text ?? "", checked: false };
}
const decimal = (raw: string) => raw.trim().replace(",", ".");
/** The plan the form describes, or what is still missing. A changed instruction needs the parent's tick. */
export function toContent(form: PlanForm, before?: PlanContent): { content: PlanContent } | { problem: string } {
  const name = form.name.trim(), amount = decimal(form.amount), unit = form.unit.trim();
  if (!name) return { problem: "Write the name." };
  if (!amount !== !unit) return { problem: "An amount needs its unit, and a unit its amount." };
  if (amount && !(Number(amount) > 0)) return { problem: "The amount is a number above zero." };
  const times = [...new Set(form.times.filter(Boolean))].sort();
  if (form.when === "times" && !times.length) return { problem: "Add at least one time." };
  if (!form.starts_on) return { problem: "Choose the first day." };
  if (form.ends_on && form.ends_on < form.starts_on) return { problem: "The last day is before the first." };
  let instruction: Instruction | undefined;
  if (form.source) {
    const hours = Number(decimal(form.hours)), most = Number(form.most);
    if (form.hours.trim() && !(hours >= 0.5 && hours <= 48)) return { problem: "The time between two doses is from half an hour to 48 hours." };
    if (form.most.trim() && !(Number.isInteger(most) && most >= 1 && most <= 24)) return { problem: "The most doses in 24 hours is a number from 1 to 24." };
    if (form.weight.trim() && !(Number(decimal(form.weight)) > 0)) return { problem: "The weight is a number in kg." };
    if (!form.hours.trim() && !form.most.trim() && !form.text.trim()) return { problem: "Write what the instruction says." };
    instruction = { source: form.source, ...(form.hours.trim() ? { min_interval_min: Math.round(hours * 60) } : {}), ...(form.most.trim() ? { max_per_day: most } : {}), ...(form.weight.trim() ? { weight_kg: String(Number(decimal(form.weight))) } : {}), ...(form.text.trim() ? { text: form.text.trim() } : {}) };
    // The server asks the same: a new schedule is no new check, another product, amount or instruction is.
    const same = before !== undefined && before.kind === form.kind && before.name === name && (before.amount ?? "") === (amount ? String(Number(amount)) : "") && (before.unit ?? "") === unit && JSON.stringify(sorted(before.instruction)) === JSON.stringify(sorted(instruction));
    if (!same && !form.checked) return { problem: "Tick that you checked the instruction." };
  }
  return { content: { kind: form.kind, name, ...(amount ? { amount: String(Number(amount)), unit } : {}), when: form.when, ...(form.when === "times" ? { times } : {}), starts_on: form.starts_on, ...(form.ends_on ? { ends_on: form.ends_on } : {}), ...(instruction ? { instruction } : {}) } };
}
const sorted = (o: object | undefined) => o && Object.entries(o).sort(([a], [b]) => a.localeCompare(b));

const units: Record<string, string> = { ml: "ml", mg: "mg", g: "g", drop: "drops", drops: "drops", goutte: "drops", gouttes: "drops", tablet: "tablets", tablets: "tablets", "comprimé": "tablets", "comprimés": "tablets", sachet: "sachets", sachets: "sachets" };
export const amountText = (c: Product) => c.amount ? `${c.amount} ${c.unit}` : "";
/** Whether the plan names another product or amount now than when this reminder was due. */
export const changedSince = (plan: Plan, r: Product) => plan.content.name !== r.name || amountText(plan.content) !== amountText(r);
let added = 0;
/** A planned dose as one item of the usual review. The plan's amount is shown there and can be changed; a unit the journal
 * does not know stays in the note, as written. When the reminder is more than half an hour old, the time is asked. */
export function doseProposal(plan: Plan, slot: Product & { day: string; slot: string } | null, now: string, timezone: string): Proposal {
  const c: Product = slot ?? plan.content, unit = units[(c.unit ?? "").toLowerCase()];
  const values: Values = { kind: c.kind, name: c.name, ...(c.amount && unit ? { amount: Number(c.amount), unit } : {}), plan: plan.plan_id, slot: slot ? `${slot.day} ${slot.slot}` : "extra" };
  const planned = slot && slot.slot !== "day" ? zonedInstant(slot.day, slot.slot, timezone) : null;
  const late = planned !== null && Date.parse(now) - Date.parse(planned) > 30 * 60000;
  added = (added % 9) + 1;
  return {
    ref: `p${20 + added}`, source_text: `Plan: ${c.name}${amountText(c) && `, ${amountText(c)}`}`, type: "medicine", occurrence: { precision: "exact" }, values,
    note: c.amount && !unit ? amountText(c) : null, status: late ? "needs_decision" : "clear",
    question: late ? { kind: "choose_occurrence", prompt: "When was it given? You can also set the time below.", options: [{ label: `At ${slot?.slot}, as planned`, occurrence: { precision: "exact", at: planned } }, { label: "Just now", occurrence: { precision: "exact" } }] } : null,
    when_question: null, followups: [], possible_duplicate: null,
  };
}

const hours = (minutes: number) => `${Math.round(minutes / 6) / 10} h`;
export function instructionText(i: Instruction): string {
  return [i.min_interval_min ? `at least ${hours(i.min_interval_min)} between two doses` : "", i.max_per_day ? `at most ${i.max_per_day} in 24 h` : "", i.weight_kg ? `for ${i.weight_kg} kg` : "", i.text ?? ""].filter(Boolean).join(" · ");
}
export function whenText(c: PlanContent): string {
  return c.when === "times" ? `at ${(c.times ?? []).join(", ")}` : c.when === "daily" ? "once a day, at any time" : "only when needed";
}
export function courseText(course: Course): string {
  if (course.state !== "running") return { ahead: "not started yet", finished: "finished", stopped: "stopped" }[course.state];
  if (typeof course.days_left !== "number") return "no last day";
  return course.days_left === 0 ? "last day" : `${course.days_left} ${course.days_left === 1 ? "day" : "days"} left`;
}
/** Repeats the time a parent entered. It never says that a dose may be given. */
export function nextText(next: Next, interval: number, timezone: string, today: string): string {
  if (next.state === "no_dose") return "No recent dose recorded.";
  if (next.state === "unclear") return "A recent entry has no clear name or time, so no next time is shown. Check it first.";
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(next.at));
  const at = `${clockLabel(next.at, timezone)}${day === today ? "" : day === shiftDay(today, 1) ? " tomorrow" : ` on ${day}`}`;
  const last = `Last dose: ${next.last_name} at ${clockLabel(next.last_at, timezone)}.`;
  return next.state === "waiting" ? `${last} Next possible from ${at}, by the instruction you entered.` : `${last} The ${hours(interval)} you entered ended at ${at}.`;
}
export const slotText = (slot: string) => slot === "day" ? "today, any time" : slot;
