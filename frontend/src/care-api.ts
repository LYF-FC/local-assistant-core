// Spec 121: client for the parent-only childcare journal. Every response is validated before use;
// nothing is kept in browser storage.
export const entryTypes = ["feeding", "diaper", "sleep", "hygiene", "medicine", "observation", "temperature", "symptom", "mood", "growth", "milestone", "vaccine", "appointment"] as const;
export type EntryType = (typeof entryTypes)[number];
export type Language = "en" | "fr" | "es";
export type Person = { id: string; display_name: string };
export type Occurrence = { precision: "exact" | "date_only" | "unknown"; at: string | null; on: string | null; source: "entry_time" | "explicit" | "correction" };
export type OccurrenceInput = { precision: "exact" | "date_only" | "unknown"; at?: string; on?: string };
export type Values = Record<string, string | number | string[]>;
export type Entry = { id: string; journal_id: string; type: EntryType; revision: number; occurrence: Occurrence; values: Values; note: string | null; entered_at: string; updated_at: string; actor: Person | null; contributors: Person[]; voided: boolean; void_reason: string | null };
export type Journal = { id: string; timezone: string };
export type Food = { name: string; first_on: string; last_on: string; times: number; decision: number };
export type AskedFood = Food & { symptom: { entry_id: string; on: string; name: string | null } };
export type DueFood = Food & { due: "next_lunch" | "lunch_after_next" };
export type HeldFood = { name: string; decision: number; since: string };
export type FoodAction = "paused" | "resumed" | "excluded" | "brought_back";
export type Foods = { today: string; total: number; asked: AskedFood[]; due: DueFood[]; paused: HeldFood[]; excluded: HeldFood[]; longest_ago: Food[]; offered_once: Food[]; symptom_noted: Food[]; undated: string[]; truncated: boolean };
export type Vaccines = { today: string; given: Entry[]; planned: Entry[]; truncated: boolean };
export type Truncated = { entries: boolean; date_only: boolean; uncertain: boolean; voided: boolean };
export type DayEmoji = { emoji: string; entry_id: string; revision: number };
export type Timeline = { journal: Journal; day: string; day_emoji: DayEmoji | null; today: string; now: string; entries: Entry[]; date_only: Entry[]; uncertain: Entry[]; voided: Entry[]; latest: Entry | null; latest_by_type: Partial<Record<EntryType, Entry>>; truncated: Truncated };
export type Question =
  | { kind: "choose_type"; prompt: string; options: string[] }
  | { kind: "choose_occurrence"; prompt: string; options: { label: string; occurrence: OccurrenceInput }[] };
export type Followup = { field: string; kind: "number" | "choice" | "text"; label: string; options?: string[] };
export type Proposal = { ref: string; source_text: string; type: EntryType | null; occurrence: OccurrenceInput; values: Values; note: string | null; status: "clear" | "needs_decision"; question: Question | null; when_question: Question | null; followups: Followup[]; possible_duplicate: Entry | null; values_by_type?: Partial<Record<EntryType, Values>>; at_once?: boolean };
/** Who read the text (spec 143). `reason` says why the rules did it when a local model was expected. */
export type Reader = { mode: "model" | "rules"; model: string | null; reason: "off" | "none" | "changed" | "restored" | "busy" | "slow" | "failed" | null; seconds: number | null };
/** The key of a save without a tap (spec 145): the server makes it, and its end is part of it. */
export const onceKey = /^once-\d{10}-[a-f0-9]{32}$/;
/** Spec 146: how an entry would look after a spoken correction. `values` are complete; null means that they stay. */
export type ChangeOption = { entry: Entry; values: Values | null; occurrence: { precision: "exact"; at: string } | null; warning: string | null; again: Entry | null };
export type Change = { action: "correct" | "remove" | "copy"; duplicate: boolean; text: string; understood: boolean; options: ChangeOption[] };
export type Draft = { proposals: Proposal[]; reader: Reader | null; at_once_key: string | null; change: Change | null };
export type Decision = { decision: "same" | "different"; candidate_id: string; candidate_revision: number; resolutions?: Record<string, "keep_existing" | "use_incoming"> };
export type ConfirmItem = { ref?: string; type: EntryType; occurrence: OccurrenceInput; values: Values; note?: string; duplicate_decision?: Decision };
export type Conflict = { field: string; existing: unknown; incoming: unknown };
export type ReviewItem = { index: number; ref: string | null; code: ReviewCode; candidate: Entry | null; conflicts: Conflict[] };
export type ReviewCode = "decision_required" | "stale_decision" | "conflicts_require_review";
export type Saved = { kind: "saved"; replayed: boolean; entries: Entry[]; receipt: { submission_key: string; confirmed_at: string; entry_ids: string[] } };
export type Review = { kind: "review"; code: ReviewCode; items: ReviewItem[] };
export type Revision = { revision: number; source: string; actor: Person | null; revised_at: string; occurrence: Occurrence; values: Values; note: string | null; voided: boolean; void_reason: string | null; imported_paragraph: number | null; saved_at_once: boolean };

const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const uuid = (v: unknown): v is string => typeof v === "string" && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(v);
const when = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const day = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const text = (v: unknown, max: number): v is string => typeof v === "string" && Array.from(v).length <= max;
function invalid(): never { throw new Error("Invalid journal response"); }

export class CareError extends Error {
  constructor(public status: number, public body: unknown = null) {
    super(status === 403 || status === 401 ? "The journal is not available to this account. Reload your session." : status === 404 ? "That entry is no longer available." : status === 409 ? "The journal changed. Review the current version." : status === 422 ? "Check the entries and times." : "The journal is unavailable. Try again; check the timeline before repeating a save.");
  }
}

function person(v: unknown): Person {
  if (!object(v) || !uuid(v.id) || !text(v.display_name, 128)) invalid();
  return { id: v.id, display_name: v.display_name };
}
function occurrence(v: unknown): Occurrence {
  if (!object(v) || !["exact", "date_only", "unknown"].includes(v.precision as string) || !["entry_time", "explicit", "correction"].includes(v.source as string)) invalid();
  const at = v.at === null ? null : when(v.at) ? v.at : invalid();
  const on = v.on === null ? null : day(v.on) ? v.on : invalid();
  if ((v.precision === "exact") !== (at !== null) || (v.precision === "date_only") !== (on !== null) || (at !== null && on !== null)) invalid();
  return { precision: v.precision as Occurrence["precision"], at, on, source: v.source as Occurrence["source"] };
}
function values(v: unknown): Values {
  if (!object(v)) invalid();
  for (const item of Object.values(v)) {
    if (!(typeof item === "string" && Array.from(item).length <= 500) && !(typeof item === "number" && Number.isFinite(item)) && !(Array.isArray(item) && item.length <= 12 && item.every(x => text(x, 64)))) invalid();
  }
  return v as Values;
}
export function parseEntry(v: unknown): Entry {
  if (!object(v) || !uuid(v.id) || !uuid(v.journal_id) || !entryTypes.includes(v.type as EntryType) || !Number.isSafeInteger(v.revision) || (v.revision as number) < 1 || !when(v.entered_at) || !when(v.updated_at) || !(v.note === null || text(v.note, 500)) || !Array.isArray(v.contributors) || v.contributors.length > 8 || !(v.void_reason === undefined || v.void_reason === null || text(v.void_reason, 200))) invalid();
  return { id: v.id, journal_id: v.journal_id, type: v.type as EntryType, revision: v.revision as number, occurrence: occurrence(v.occurrence), values: values(v.values), note: v.note as string | null, entered_at: v.entered_at, updated_at: v.updated_at, actor: v.actor === null ? null : person(v.actor), contributors: v.contributors.map(person), voided: v.voided === true, void_reason: typeof v.void_reason === "string" ? v.void_reason : null };
}
function entries(v: unknown, journal: string): Entry[] {
  if (!Array.isArray(v) || v.length > 200) invalid();
  const result = v.map(parseEntry);
  if (result.some(e => e.journal_id !== journal) || new Set(result.map(e => e.id)).size !== result.length) invalid();
  return result;
}
export function parseTimeline(v: unknown, journal: string): Timeline {
  if (!object(v) || !object(v.journal) || v.journal.id !== journal || !text(v.journal.timezone, 64) || !day(v.day) || !day(v.today) || !when(v.now)) invalid();
  const latest = v.latest === null ? null : parseEntry(v.latest);
  if (latest && latest.journal_id !== journal) invalid();
  if (!object(v.latest_by_type) || !object(v.truncated) || !["entries", "date_only", "uncertain", "voided"].every(k => typeof (v.truncated as Record<string, unknown>)[k] === "boolean")) invalid();
  const latestByType: Partial<Record<EntryType, Entry>> = {};
  for (const [kind, raw] of Object.entries(v.latest_by_type)) {
    const last = parseEntry(raw);
    if (!entryTypes.includes(kind as EntryType) || last.type !== kind || last.journal_id !== journal) invalid();
    latestByType[kind as EntryType] = last;
  }
  const cut = v.truncated as Truncated;
  const mark = v.day_emoji === undefined || v.day_emoji === null ? null : v.day_emoji;
  if (mark !== null && (!object(mark) || !text(mark.emoji, 16) || !uuid(mark.entry_id) || !Number.isSafeInteger(mark.revision))) invalid();
  return { journal: { id: journal, timezone: v.journal.timezone }, day: v.day, day_emoji: mark as DayEmoji | null, today: v.today, now: v.now, entries: entries(v.entries, journal), date_only: entries(v.date_only, journal), uncertain: entries(v.uncertain, journal), voided: v.voided === undefined ? [] : entries(v.voided, journal), latest, latest_by_type: latestByType, truncated: { entries: cut.entries, date_only: cut.date_only, uncertain: cut.uncertain, voided: cut.voided } };
}
export function parseVaccines(v: unknown, journal: string): Vaccines {
  if (!object(v) || v.journal_id !== journal || !day(v.today) || typeof v.truncated !== "boolean") invalid();
  const given = entries(v.given, journal), planned = entries(v.planned, journal);
  if (given.some(e => e.type !== "vaccine" || e.values.status === "planned") || planned.some(e => e.type !== "vaccine" || e.values.status !== "planned")) invalid();
  return { today: v.today, given, planned, truncated: v.truncated };
}
export function parseFoods(v: unknown, journal: string): Foods {
  if (!object(v) || v.journal_id !== journal || !day(v.today) || !Number.isSafeInteger(v.total) || (v.total as number) < 0 || typeof v.truncated !== "boolean" || !Array.isArray(v.undated) || v.undated.length > 100 || !v.undated.every(n => text(n, 64))) invalid();
  const count = (n: unknown): n is number => Number.isSafeInteger(n) && (n as number) >= 0;
  const each = <T>(raw: unknown, max: number, read: (f: Record<string, unknown>) => T): T[] => {
    if (!Array.isArray(raw) || raw.length > max) invalid();
    return raw.map(f => object(f) ? read(f) : invalid());
  };
  const eaten = (f: Record<string, unknown>): Food => {
    if (!text(f.name, 64) || !day(f.first_on) || !day(f.last_on) || f.first_on > f.last_on || !count(f.times) || f.times < 1 || !count(f.decision)) invalid();
    return { name: f.name, first_on: f.first_on, last_on: f.last_on, times: f.times, decision: f.decision };
  };
  const held = (f: Record<string, unknown>): HeldFood => {
    if (!text(f.name, 64) || !day(f.since) || !count(f.decision) || f.decision < 1) invalid();
    return { name: f.name, decision: f.decision, since: f.since };
  };
  return {
    today: v.today, total: v.total as number, undated: v.undated as string[], truncated: v.truncated,
    asked: each(v.asked, 100, f => { const s = f.symptom; if (!object(s) || !uuid(s.entry_id) || !day(s.on) || !(s.name === null || text(s.name, 64))) return invalid(); return { ...eaten(f), symptom: { entry_id: s.entry_id, on: s.on, name: s.name } }; }),
    due: each(v.due, 100, f => ({ ...eaten(f), due: f.due === "next_lunch" || f.due === "lunch_after_next" ? f.due : invalid() })),
    paused: each(v.paused, 100, held), excluded: each(v.excluded, 100, held),
    longest_ago: each(v.longest_ago, 5, eaten), offered_once: each(v.offered_once, 100, eaten), symptom_noted: each(v.symptom_noted, 100, eaten),
  };
}
function occurrenceInput(v: unknown): OccurrenceInput {
  if (!object(v) || !["exact", "date_only", "unknown"].includes(v.precision as string) || !(v.at === undefined || when(v.at)) || !(v.on === undefined || day(v.on))) invalid();
  return { precision: v.precision as OccurrenceInput["precision"], ...(v.at !== undefined ? { at: v.at as string } : {}), ...(v.on !== undefined ? { on: v.on as string } : {}) };
}
function question(v: unknown): Question | null {
  if (v === null) return null;
  if (!object(v) || !text(v.prompt, 200) || !Array.isArray(v.options) || v.options.length > 14) invalid();
  if (v.kind === "choose_type") {
    if (!v.options.every(o => typeof o === "string" && (o === "observation" || entryTypes.includes(o as EntryType)))) invalid();
    return { kind: "choose_type", prompt: v.prompt, options: v.options as string[] };
  }
  if (v.kind === "choose_occurrence") {
    return { kind: "choose_occurrence", prompt: v.prompt, options: v.options.map(o => { if (!object(o) || !text(o.label, 80)) invalid(); return { label: o.label, occurrence: occurrenceInput(o.occurrence) }; }) };
  }
  return invalid();
}
// The time question asked beside a type question (D2). It is always a choose_occurrence question or absent.
function whenQuestion(v: unknown): Question | null {
  if (v === undefined || v === null) return null;
  const asked = question(v);
  return asked !== null && asked.kind === "choose_occurrence" ? asked : invalid();
}
function followup(v: unknown): Followup {
  if (!object(v) || !/^[a-z_]{1,24}$/.test(String(v.field)) || !["number", "choice", "text"].includes(v.kind as string) || !text(v.label, 80) || !(v.options === undefined || (Array.isArray(v.options) && v.options.every(o => text(o, 32))))) invalid();
  return { field: v.field as string, kind: v.kind as Followup["kind"], label: v.label, ...(v.options ? { options: v.options as string[] } : {}) };
}
export function parseProposals(v: unknown, journal: string): Proposal[] {
  if (!object(v) || v.journal_id !== journal || !Array.isArray(v.proposals) || v.proposals.length > 20) invalid();
  return v.proposals.map(p => {
    if (!object(p) || !/^p\d{1,2}$/.test(String(p.ref)) || !text(p.source_text, 500) || !(p.type === null || entryTypes.includes(p.type as EntryType)) || !["clear", "needs_decision"].includes(p.status as string) || !Array.isArray(p.followups) || p.followups.length > 4) invalid();
    const note = p.note === null ? null : invalid();
    return { ref: p.ref as string, source_text: p.source_text, type: p.type as EntryType | null, occurrence: occurrenceInput(p.occurrence), values: values(p.values), note, status: p.status as Proposal["status"], question: question(p.question), when_question: whenQuestion(p.when_question), followups: p.followups.map(followup), possible_duplicate: p.possible_duplicate === null || p.possible_duplicate === undefined ? null : parseEntry(p.possible_duplicate), ...(p.values_by_type === undefined ? {} : { values_by_type: valuesByType(p.values_by_type) }), ...(p.at_once === true ? { at_once: true } : {}) };
  });
}
function valuesByType(v: unknown): Partial<Record<EntryType, Values>> {
  if (!object(v) || !Object.keys(v).every(k => entryTypes.includes(k as EntryType))) invalid();
  return Object.fromEntries(Object.entries(v).map(([k, found]) => [k, values(found)]));
}
export function parseReader(v: unknown): Reader | null {
  if (v === undefined || v === null) return null;
  if (!object(v) || !["model", "rules"].includes(v.mode as string) || !(v.model === null || text(v.model, 200)) || !(v.reason === null || ["off", "none", "changed", "restored", "busy", "slow", "failed"].includes(v.reason as string)) || !(v.seconds === null || (typeof v.seconds === "number" && v.seconds >= 0))) invalid();
  return { mode: v.mode as Reader["mode"], model: v.model, reason: v.reason as Reader["reason"], seconds: v.seconds };
}
/** One line under the review: what read the text, or why the simple rules did. */
export function readerNote(reader: Reader | null): string {
  if (reader === null) return "";
  if (reader.mode === "model") return `Read by ${reader.model}${reader.seconds === null ? "" : ` in ${reader.seconds} s`}. Check it before saving.`;
  const why = { off: "The AI model is switched off", none: "No AI model is chosen in the settings", changed: "The chosen AI model was updated or removed: choose it again in the settings", restored: "The database was restored: choose the AI model again in the settings", busy: "The AI model was busy", slow: "The AI model took too long", failed: "The AI model could not read this" };
  return `${reader.reason ? why[reader.reason] : "The AI model was not used"}. Butler's simple rules read it instead.`;
}
const reviewCodes: ReviewCode[] = ["decision_required", "stale_decision", "conflicts_require_review"];
function parseReview(v: unknown, journal: string, count: number): Review {
  if (!object(v) || !reviewCodes.includes(v.code as ReviewCode) || !Array.isArray(v.items) || v.items.length < 1 || v.items.length > count) invalid();
  return {
    kind: "review", code: v.code as ReviewCode,
    items: v.items.map(item => {
      if (!object(item) || !Number.isSafeInteger(item.index) || (item.index as number) < 0 || (item.index as number) >= count || !reviewCodes.includes(item.code as ReviewCode)) invalid();
      const candidate = item.candidate === null || item.candidate === undefined ? null : parseEntry(item.candidate);
      if (candidate && candidate.journal_id !== journal) invalid();
      const conflicts = item.conflicts === undefined ? [] : Array.isArray(item.conflicts) && item.conflicts.length <= 24 && item.conflicts.every(c => object(c) && /^[a-z_]{1,24}$/.test(String(c.field))) ? (item.conflicts as Conflict[]) : invalid();
      return { index: item.index as number, ref: typeof item.ref === "string" ? item.ref : null, code: item.code as ReviewCode, candidate, conflicts };
    }),
  };
}
export function parseSaved(v: unknown, journal: string): Saved {
  if (!object(v) || typeof v.replayed !== "boolean" || !object(v.receipt) || typeof v.receipt.submission_key !== "string" || !when(v.receipt.confirmed_at) || !Array.isArray(v.receipt.entry_ids) || !v.receipt.entry_ids.every(uuid)) invalid();
  const list = entries(v.entries, journal);
  return { kind: "saved", replayed: v.replayed, entries: list, receipt: { submission_key: v.receipt.submission_key, confirmed_at: v.receipt.confirmed_at, entry_ids: v.receipt.entry_ids as string[] } };
}
export function parseHistory(v: unknown, entry: string): Revision[] {
  if (!object(v) || v.entry_id !== entry || !Array.isArray(v.revisions) || v.revisions.length < 1 || v.revisions.length > 200) invalid();
  return v.revisions.map((r, i) => {
    if (!object(r) || r.revision !== i + 1 || !text(r.source, 24) || !when(r.revised_at) || !(r.note === null || text(r.note, 500))) invalid();
    const proof = r.provenance === null || r.provenance === undefined ? null : r.provenance;
    if (proof !== null && (!object(proof) || !(proof.kind === "saved_at_once" || (proof.kind === "note_import" && (proof.paragraph === null || Number.isSafeInteger(proof.paragraph)))))) invalid();
    return { revision: r.revision as number, source: r.source, actor: r.actor === null ? null : person(r.actor), revised_at: r.revised_at, occurrence: occurrence(r.occurrence), values: values(r.values), note: r.note as string | null, voided: r.voided === true, void_reason: typeof r.void_reason === "string" ? r.void_reason : null, imported_paragraph: proof === null ? null : ((proof as { paragraph?: number | null }).paragraph ?? null), saved_at_once: object(proof) && proof.kind === "saved_at_once" };
  });
}

export async function careRequest(path: string, body: object, csrf: string, signal?: AbortSignal): Promise<{ status: number; json: unknown }> {
  const response = await fetch(`/api/v1/care${path}`, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
  let json: unknown = null;
  try { json = await response.json(); } catch { json = null; }
  return { status: response.status, json };
}
/** One parent-only download of the whole journal. The file is kept as the exact bytes the server sent; only its
 * format and journal are checked, and the name is built here from the validated journal id. */
export async function exportJournal(journal: string, csrf: string, signal?: AbortSignal): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch("/api/v1/care/export", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify({ journal_id: journal }) });
  if (response.status !== 200) throw new CareError(response.status);
  const bytes = await response.arrayBuffer();
  let parsed: unknown = null;
  try { parsed = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)); } catch { invalid(); }
  if (!object(parsed) || parsed.format !== "butler-care-journal-export" || parsed.version !== 1 || !object(parsed.journal) || parsed.journal.id !== journal || !Array.isArray(parsed.entries) || !Array.isArray(parsed.receipts)) invalid();
  return { blob: new Blob([bytes], { type: "application/json" }), filename: `butler-care-journal-${journal}.json` };
}
export async function listJournals(csrf: string, signal?: AbortSignal): Promise<Journal[]> {
  const { status, json } = await careRequest("/journals", {}, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  if (!object(json) || !Array.isArray(json.journals) || json.journals.length > 8) invalid();
  return json.journals.map(j => { if (!object(j) || !uuid(j.id) || !text(j.timezone, 64)) invalid(); return { id: j.id, timezone: j.timezone }; });
}
export async function loadTimeline(journal: string, dayValue: string | null, csrf: string, signal?: AbortSignal): Promise<Timeline> {
  const { status, json } = await careRequest("/timeline", { journal_id: journal, ...(dayValue ? { day: dayValue } : {}) }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseTimeline(json, journal);
}
export async function loadFoods(journal: string, csrf: string, signal?: AbortSignal): Promise<Foods> {
  const { status, json } = await careRequest("/foods", { journal_id: journal }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseFoods(json, journal);
}
/** One parent's decision about a food. "changed" means the food or its symptom moved on since it was shown. */
export async function decideFood(journal: string, food: { name: string; decision: number; symptom?: { entry_id: string } }, action: FoodAction, csrf: string, signal?: AbortSignal): Promise<"saved" | "changed"> {
  const { status, json } = await careRequest("/foods/decide", { journal_id: journal, food: food.name, action, expected_decision: food.decision, symptom_id: food.symptom?.entry_id ?? null }, csrf, signal);
  if (status === 200 || status === 201) return "saved";
  if (status === 404 || (status === 409 && object(json) && json.code === "food_changed")) return "changed";
  throw new CareError(status, json);
}
export async function loadVaccines(journal: string, csrf: string, signal?: AbortSignal): Promise<Vaccines> {
  const { status, json } = await careRequest("/vaccines", { journal_id: journal }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseVaccines(json, journal);
}
export function parseChange(v: unknown, journal: string): Change | null {
  if (v === null || v === undefined) return null;
  if (!object(v) || !["correct", "remove", "copy"].includes(v.action as string) || typeof v.duplicate !== "boolean" || typeof v.understood !== "boolean" || !text(v.text, 300) || !Array.isArray(v.options) || v.options.length > 5) invalid();
  return { action: v.action as Change["action"], duplicate: v.duplicate, understood: v.understood, text: v.text, options: v.options.map((o): ChangeOption => {
    if (!object(o) || !(o.warning === null || text(o.warning, 300)) || !(o.occurrence === null || (object(o.occurrence) && o.occurrence.precision === "exact" && when(o.occurrence.at)))) invalid();
    const entry = parseEntry(o.entry);
    if (entry.journal_id !== journal) invalid();
    return { entry, values: o.values === null ? null : values(o.values), occurrence: o.occurrence === null ? null : { precision: "exact", at: (o.occurrence as { at: string }).at }, warning: o.warning, again: o.again === null ? null : parseEntry(o.again) };
  }) };
}
export async function draftEntries(journal: string, textValue: string, language: Language, csrf: string, signal?: AbortSignal, reader: "model" | "rules" = "model", asEntry = false, note: string | null = null): Promise<Draft> {
  const { status, json } = await careRequest("/draft", { journal_id: journal, text: textValue, language, reader, ...(asEntry ? { as_entry: true } : {}), ...(note ? { note_id: note } : {}) }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return { proposals: parseProposals(json, journal), reader: object(json) ? parseReader(json.reader) : null, at_once_key: object(json) && typeof json.at_once_key === "string" && onceKey.test(json.at_once_key) ? json.at_once_key : null, change: object(json) ? parseChange(json.change, journal) : null };
}
/** Whether a save with this key was done, after its answer was lost. A number: not yet, ask again after so many seconds; 0: it was not saved, and no longer can be. */
export async function findSaved(journal: string, key: string, csrf: string, signal?: AbortSignal): Promise<Saved | number> {
  const { status, json } = await careRequest("/receipt", { journal_id: journal, submission_key: key }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  if (object(json) && json.saved === false) return Number.isSafeInteger(json.wait_seconds) && (json.wait_seconds as number) >= 0 ? json.wait_seconds as number : invalid();
  return parseSaved(json, journal);
}
export async function confirmEntries(journal: string, key: string, items: ConfirmItem[], csrf: string, signal?: AbortSignal): Promise<Saved | Review> {
  const { status, json } = await careRequest("/confirm", { journal_id: journal, submission_key: key, items, ...(onceKey.test(key) ? { at_once: true } : {}) }, csrf, signal);
  if (status === 201 || status === 200) return parseSaved(json, journal);
  if (status === 409 && object(json) && reviewCodes.includes(json.code as ReviewCode)) return parseReview(json, journal, items.length);
  throw new CareError(status, json);
}
export async function correctEntry(journal: string, entry: string, body: { expected_revision: number; occurrence?: OccurrenceInput; values?: Values; note?: string; clear_values?: string[]; clear_note?: true }, csrf: string, signal?: AbortSignal): Promise<{ kind: "saved"; entry: Entry } | { kind: "conflict"; current: Entry }> {
  const { status, json } = await careRequest(`/entries/${entry}/correct`, { journal_id: journal, ...body }, csrf, signal);
  if (status === 200) return { kind: "saved", entry: parseEntry(json) };
  if (status === 409 && object(json) && json.code === "revision_conflict") return { kind: "conflict", current: parseEntry(json.current) };
  throw new CareError(status, json);
}
export async function voidEntry(journal: string, entry: string, expectedRevision: number, reason: string, csrf: string, signal?: AbortSignal): Promise<{ kind: "voided" } | { kind: "conflict"; current: Entry }> {
  const { status, json } = await careRequest(`/entries/${entry}/void`, { journal_id: journal, expected_revision: expectedRevision, reason }, csrf, signal);
  if (status === 200 && object(json) && json.voided === true) return { kind: "voided" };
  if (status === 409 && object(json) && json.code === "revision_conflict") return { kind: "conflict", current: parseEntry(json.current) };
  throw new CareError(status, json);
}
export async function entryHistory(journal: string, entry: string, csrf: string, signal?: AbortSignal): Promise<Revision[]> {
  const { status, json } = await careRequest(`/entries/${entry}/history`, { journal_id: journal }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseHistory(json, entry);
}

/** The values a parent may set, change or clear on each type. A list is typed with commas (spec 134). */
export type Field = { name: string; label: string; kind: "number" | "choice" | "text" | "list"; options?: string[]; required?: boolean };
const kinds = (options: string[]): Field => ({ name: "kind", label: "kind", kind: "choice", options });
export const correctable: Record<EntryType, Field[]> = {
  feeding: [kinds(["breast", "bottle", "solid", "other"]), { name: "amount_ml", label: "amount ml", kind: "number" }, { name: "duration_min", label: "duration min", kind: "number" }, { name: "foods", label: "foods, separated by commas", kind: "list" }, { name: "meal", label: "meal", kind: "choice", options: ["breakfast", "lunch", "snack", "dinner"] }],
  diaper: [kinds(["wet", "dirty", "both", "dry"])],
  sleep: [{ name: "phase", label: "phase", kind: "choice", options: ["started", "ended", "slept"] }, { name: "duration_min", label: "duration min", kind: "number" }, { name: "part", label: "night, nap or waking", kind: "choice", options: ["night", "nap", "waking"] }],
  hygiene: [kinds(["bath", "nails", "skin_care", "teeth", "hair", "other"]), { name: "product", label: "product", kind: "text" }],
  medicine: [kinds(["vitamin", "medicine"]), { name: "name", label: "name", kind: "text" }, { name: "amount", label: "amount", kind: "number" }, { name: "unit", label: "unit", kind: "choice", options: ["ml", "mg", "g", "drops", "tablets", "sachets"] }],
  observation: [{ name: "text", label: "text", kind: "text", required: true }],
  temperature: [{ name: "value", label: "value", kind: "number" }, { name: "unit", label: "unit", kind: "choice", options: ["C", "F"] }],
  symptom: [{ name: "name", label: "name", kind: "text" }, { name: "details", label: "details", kind: "text" }],
  mood: [{ name: "mood", label: "mood", kind: "choice", options: ["calm", "happy", "fussy", "crying", "tired", "other"] }],
  growth: [{ name: "weight_g", label: "weight g", kind: "number" }, { name: "length_cm", label: "length cm", kind: "number" }, { name: "head_cm", label: "head cm", kind: "number" }],
  milestone: [{ name: "text", label: "text", kind: "text", required: true }],
  vaccine: [{ name: "name", label: "name", kind: "text" }, { name: "status", label: "status", kind: "choice", options: ["given", "planned"] }, { name: "doctor", label: "doctor", kind: "text" }, { name: "address", label: "address", kind: "text" }, { name: "phone", label: "phone", kind: "text" }, { name: "lot", label: "lot number", kind: "text" }],
  appointment: [{ name: "title", label: "title", kind: "text" }, { name: "details", label: "details", kind: "text" }],
};
/** Turn the form's raw text per field into the correction request fields: what to set and what to clear. */
export function diffValues(type: EntryType, before: Values, form: Record<string, string>): { values: Values; clear: string[] } {
  const values: Values = {};
  const clear: string[] = [];
  for (const field of correctable[type]) {
    if (field.kind === "list") {
      const items = (form[field.name] ?? "").split(",").map(item => item.trim()).filter(Boolean);
      const was = before[field.name];
      if (Array.isArray(was) ? items.join("\n") === was.join("\n") : !items.length) continue;
      if (items.length) values[field.name] = items; else clear.push(field.name);
      continue;
    }
    const raw = (form[field.name] ?? "").trim();
    const was = field.name in before ? String(before[field.name]) : "";
    if (raw === was) continue;
    if (!raw) { if (!field.required) clear.push(field.name); continue; }
    values[field.name] = field.kind === "number" ? Number(raw) : raw;
  }
  return { values, clear };
}

const labels: Record<string, string> = { amount_ml: "ml", duration_min: "min", weight_g: "g", length_cm: "cm", head_cm: "cm head" };
/** A doctor's address and phone stay out of the one-line form; the vaccine list and an entry's history show them. */
export function describeValues(entryValues: Values, full = false): string {
  return Object.entries(entryValues).filter(([key, value]) => key !== "plan" && key !== "slot" && (full || !(key === "address" || key === "phone" || (key === "status" && value === "given")))).map(([key, value]) => (Array.isArray(value) ? value.join(", ") : labels[key] ? `${value} ${labels[key]}` : key === "lot" ? `lot ${value}` : String(value))).join(" · ");
}
export function clockLabel(instant: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: timezone }).format(new Date(instant));
}
export function occurrenceLabel(o: Occurrence | OccurrenceInput, timezone: string): string {
  if (o.precision === "date_only") return `Date only · ${o.on}`;
  if (o.precision === "unknown") return "Time unknown";
  return "at" in o && o.at ? clockLabel(o.at, timezone) : "now";
}
/** The UTC instant of a wall-clock time on a date in an IANA zone (daylight-saving gaps are not handled). */
export function zonedInstant(dayValue: string, hhmm: string, timezone: string): string {
  const [y, m, d] = dayValue.split("-").map(Number);
  const [h, mi] = hhmm.split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, h, mi);
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: timezone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(guess));
  const get = (type: string) => Number(parts.find(p => p.type === type)?.value);
  const shown = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"));
  return new Date(guess - (shown - guess)).toISOString();
}
/** The date and time boxes of an occurrence, in the journal's zone. "Now" and unknown show both empty. */
export function occurrenceFields(o: Occurrence | OccurrenceInput, timezone: string): { date: string; time: string } {
  if (o.precision === "date_only") return { date: o.on ?? "", time: "" };
  if (o.precision === "exact" && o.at) return { date: new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(o.at)), time: localTime(o.at, timezone) };
  return { date: "", time: "" };
}
/** What the date and time boxes mean: a time is exact (on today when no date is given), a date alone is date only, nothing is now (or unknown, if it was). */
export function editedOccurrence(was: OccurrenceInput["precision"], date: string, time: string, timezone: string, today: string): OccurrenceInput {
  if (time) return { precision: "exact", at: zonedInstant(date || today, time, timezone) };
  if (date) return { precision: "date_only", on: date };
  return was === "unknown" ? { precision: "unknown" } : { precision: "exact" };
}
export function shiftDay(dayValue: string, delta: number): string {
  const [y, m, d] = dayValue.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + delta)).toISOString().slice(0, 10);
}
export function localTime(instant: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: timezone }).format(new Date(instant));
}
/** A retry of the same request reuses its key; any change gets a new one. */
export function submissionKey(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

// --- note import (Spec 121): a synthetic .docx chosen by the parent, previewed, then confirmed ----------------
// One bound, three places: the server reads at most 512 KiB (care_docx.MAX_FILE_BYTES), the reverse proxy gives
// only the two import routes a 1 MiB request body (infra/core/Caddyfile; every other route keeps 64 KB), and the
// file travels as base64 (about 683 KiB) in the preview and again, with the choices, in the confirmation.
export const MAX_NOTE_BYTES = 512 * 1024;
export const MAX_REQUEST_CHARS = 1_000_000;
export type ImportState = "new" | "already_imported" | "possible_duplicate" | "review";
export type ImportRequirement = "reading" | "as_observation" | "allow_repeat";
export type ImportItem = { ref: string; paragraph: number; text: string; state: ImportState; review: string | null; blocked: boolean; requires: ImportRequirement[]; type: EntryType | null; values: Values; date: string | null; readings: { dmy: string; mdy: string } | null; time: string | null; possible_duplicate: Entry | null };
export type ImportCounts = { new: number; already_imported: number; possible_duplicate: number; review: number; not_in_file: number };
export type ImportPreview = { counts: ImportCounts; items: ImportItem[] };
export type ImportChoice = { ref: string; reading?: "dmy" | "mdy"; as_observation?: boolean; allow_repeat?: boolean; duplicate_decision?: Decision };
export type ImportDone = { kind: "saved"; replayed: boolean; imported: number; already_imported: number; entries: Entry[] };
const importStates: ImportState[] = ["new", "already_imported", "possible_duplicate", "review"];
const requirements: ImportRequirement[] = ["reading", "as_observation", "allow_repeat"];
const importMessages: Record<string, string> = { not_docx: "That is not a readable Word (.docx) file.", too_large: "That file is too large for this installation (512 KB at most). Remove images or split the note.", unsafe_document: "That file was refused for safety.", no_text: "That file has no lines to import.", too_many_lines: "That note has too many lines for one import.", invalid_choice: "A chosen line cannot be imported as requested. Preview the file again." };

export async function readNote(file: Blob): Promise<string> {
  if (file.size < 1 || file.size > MAX_NOTE_BYTES) throw new CareError(422, { code: file.size < 1 ? "no_text" : "too_large" });
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}
export function importMessage(error: unknown): string | null {
  if (error instanceof CareError && error.status === 413) return importMessages.too_large;
  if (error instanceof CareError && error.status === 422 && object(error.body) && typeof error.body.code === "string") return importMessages[error.body.code] ?? null;
  return null;
}
function importItem(v: unknown, journal: string): ImportItem {
  if (!object(v) || !/^[0-9a-f]{64}$/.test(String(v.ref)) || !Number.isSafeInteger(v.paragraph) || !text(v.text, 500) || !importStates.includes(v.state as ImportState) || typeof v.blocked !== "boolean" || !Array.isArray(v.requires) || !v.requires.every(r => requirements.includes(r as ImportRequirement)) || !(v.review === null || text(v.review, 32)) || !(v.type === null || entryTypes.includes(v.type as EntryType)) || !(v.date === null || day(v.date)) || !(v.time === null || /^\d{2}:\d{2}$/.test(String(v.time)))) invalid();
  const readings = v.readings === null ? null : object(v.readings) && day(v.readings.dmy) && day(v.readings.mdy) ? { dmy: v.readings.dmy as string, mdy: v.readings.mdy as string } : invalid();
  const duplicate = v.possible_duplicate === null || v.possible_duplicate === undefined ? null : parseEntry(v.possible_duplicate);
  if (duplicate && duplicate.journal_id !== journal) invalid();
  return { ref: v.ref as string, paragraph: v.paragraph as number, text: v.text, state: v.state as ImportState, review: v.review as string | null, blocked: v.blocked, requires: v.requires as ImportRequirement[], type: v.type as EntryType | null, values: values(v.values), date: v.date as string | null, readings, time: v.time as string | null, possible_duplicate: duplicate };
}
export function parseImportPreview(v: unknown, journal: string): ImportPreview {
  if (!object(v) || v.journal_id !== journal || v.original_kept !== false || !object(v.counts) || !Array.isArray(v.items) || v.items.length > 600) invalid();
  const counts = v.counts;
  for (const key of ["new", "already_imported", "possible_duplicate", "review", "not_in_file"]) if (!Number.isSafeInteger(counts[key]) || (counts[key] as number) < 0) invalid();
  const items = v.items.map(i => importItem(i, journal));
  if (new Set(items.map(i => i.ref)).size !== items.length) invalid();
  return { counts: counts as unknown as ImportCounts, items };
}
export function parseImportDone(v: unknown, journal: string): ImportDone {
  if (!object(v) || typeof v.replayed !== "boolean" || !Array.isArray(v.entries)) invalid();
  const list = entries(v.entries, journal);
  const imported = v.imported === undefined ? list.length : v.imported;
  const skipped = v.already_imported === undefined ? 0 : v.already_imported;
  if (!Number.isSafeInteger(imported) || (imported as number) < 0 || !Number.isSafeInteger(skipped) || (skipped as number) < 0 || ((imported as number) > 0 && (imported as number) !== list.length && !v.replayed)) invalid();
  return { kind: "saved", replayed: v.replayed, imported: imported as number, already_imported: skipped as number, entries: list };
}
export async function previewImport(journal: string, content: string, csrf: string, signal?: AbortSignal): Promise<ImportPreview> {
  const { status, json } = await careRequest("/import/preview", { journal_id: journal, content_base64: content }, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return parseImportPreview(json, journal);
}
export async function confirmImport(journal: string, key: string, content: string, choices: ImportChoice[], csrf: string, signal?: AbortSignal): Promise<ImportDone | Review> {
  const { status, json } = await careRequest("/import/confirm", { journal_id: journal, submission_key: key, content_base64: content, choices }, csrf, signal);
  if (status === 201 || status === 200) return parseImportDone(json, journal);
  if (status === 409 && object(json) && reviewCodes.includes(json.code as ReviewCode)) return parseReview(json, journal, choices.length);
  throw new CareError(status, json);
}
