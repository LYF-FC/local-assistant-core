import { CareError, parseEntry, parseImportDone, submissionKey } from "./care-api";
import type { Entry, EntryType, Values } from "./care-api";

// Spec 136, slice B: a note a parent already reviewed, as a JSON file of typed entries. The phone reads the file and
// sends it in batches; the server checks every entry again. The original lines in the file are never sent.
export const FORMAT = "butler-childcare-import";
export const BATCH = 200;
export const MAX_REVIEWED_BYTES = 8 * 1024 * 1024;
const MAX_ENTRIES = 20_000;
export type When = { precision: "exact"; at: string } | { precision: "date_only"; on: string };
export type Different = { decision: "different"; candidate_id: string; candidate_revision: number };
export type ReviewedItem = { ref: string; line: number | null; type: EntryType; occurrence: When; values: Values; note?: string; duplicate_decision?: Different };
export type ReviewedFile = { source: string; first: string; last: string; items: ReviewedItem[] };
export type Question = { ref: string; reason: "possible_duplicate" | "future"; candidate: Entry | null };
export type Counts = { new: number; already_imported: number; changed: number; possible_duplicate: number; future: number };
export type Checked = { counts: Counts; questions: Question[] };
export type Progress = { imported: number; already: number; done: number; asked: Set<string> };

type Raw = Record<string, unknown>;
const object = (v: unknown): v is Raw => typeof v === "object" && v !== null && !Array.isArray(v);
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const isRef = (v: unknown): v is string => typeof v === "string" && /^[A-Za-z0-9-]{1,32}$/.test(v);
const countNames: (keyof Counts)[] = ["new", "already_imported", "changed", "possible_duplicate", "future"];

export const isReviewedFile = (file: { name: string }) => file.name.toLowerCase().endsWith(".json");
/** Why a file is refused, in words for a parent. */
export class ReviewedFileError extends Error {}
const refuse = (why: string): never => { throw new ReviewedFileError(why); };

function occurrence(v: unknown): When | null {
  if (!object(v)) return null;
  if (v.precision === "exact" && typeof v.at === "string" && Number.isFinite(Date.parse(v.at)) && Object.keys(v).length === 2) return { precision: "exact", at: v.at };
  if (v.precision === "date_only" && isDay(v.on) && Object.keys(v).length === 2) return { precision: "date_only", on: v.on };
  return null;
}
export function parseReviewed(text: string, timezone: string): ReviewedFile {
  let v: unknown = null;
  try { v = JSON.parse(text); } catch { refuse("That file is not a readable reviewed note."); }
  if (!object(v) || v.format !== FORMAT || v.version !== 2) return refuse("That file is not a reviewed childcare note Butler knows.");
  if (v.timezone !== timezone) refuse(`That note uses ${String(v.timezone).slice(0, 40)} time and this journal uses ${timezone}. Nothing was read.`);
  const source = object(v.source) ? v.source.sha256 : null;
  if (typeof source !== "string" || !/^[0-9a-f]{64}$/.test(source) || !isDay(v.first_day) || !isDay(v.last_day) || !Array.isArray(v.entries) || !v.entries.length || v.entries.length > MAX_ENTRIES || !(v.day_emoji === undefined || object(v.day_emoji))) return refuse("That reviewed note is incomplete.");
  let open = 0;
  const items = v.entries.map((e, i): ReviewedItem => {
    if (!object(e) || !isRef(e.id) || !object(e.item) || !object(e.source) || !Array.isArray(e.review_reasons)) return refuse(`Entry ${i + 1} of the file is incomplete.`);
    if (e.status !== "clear" || e.review_reasons.length) open++;
    const at = occurrence(e.item.occurrence), line = e.source.line, note = e.item.note;
    if (!at || typeof e.item.type !== "string" || !object(e.item.values) || !(line === null || Number.isSafeInteger(line)) || !(note === undefined || typeof note === "string")) return refuse(`Entry ${i + 1} of the file is incomplete.`);
    return { ref: e.id, line: line as number | null, type: e.item.type as EntryType, occurrence: at, values: e.item.values as Values, ...(note === undefined ? {} : { note }) };
  });
  if (open) refuse(`${open} ${open === 1 ? "entry" : "entries"} in that note still ${open === 1 ? "needs" : "need"} your review. Nothing was read.`);
  // The one emoji beside a date is an entry of its own (spec 139).
  for (const [date, emoji] of Object.entries(v.day_emoji ?? {})) {
    if (!isDay(date) || typeof emoji !== "string") refuse("That reviewed note is incomplete.");
    items.push({ ref: `D${date}`, line: null, type: "mood", occurrence: { precision: "date_only", on: date }, values: { day_emoji: emoji } as Values });
  }
  if (new Set(items.map(i => i.ref)).size !== items.length) refuse("Two entries of that note have the same reference.");
  return { source, first: v.first_day, last: v.last_day, items };
}
export async function readReviewed(file: Blob, timezone: string): Promise<ReviewedFile> {
  if (file.size > MAX_REVIEWED_BYTES) refuse("That file is too large (8 MB at most).");
  return parseReviewed(await file.text(), timezone);
}
export function kinds(items: ReviewedItem[]): [string, number][] {
  const totals = new Map<string, number>();
  for (const i of items) { const name = i.values.day_emoji ? "day emoji" : i.type; totals.set(name, (totals.get(name) ?? 0) + 1); }
  return [...totals].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
export function batches<T>(items: T[]): T[][] {
  const result: T[][] = [];
  for (let i = 0; i < items.length; i += BATCH) result.push(items.slice(i, i + BATCH));
  return result;
}

async function send(step: "preview" | "confirm", body: object, csrf: string, signal?: AbortSignal) {
  const response = await fetch(`/api/v1/care/import/reviewed/${step}`, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
  let json: unknown = null;
  try { json = await response.json(); } catch { json = null; }
  return { status: response.status, json };
}
export function parseChecked(v: unknown, journal: string, sent: ReviewedItem[]): Checked {
  const wrong = (): never => { throw new Error("Invalid journal response"); };
  if (!object(v) || v.journal_id !== journal || !object(v.counts) || !Array.isArray(v.questions)) return wrong();
  const counts = {} as Counts, refs = new Set(sent.map(i => i.ref));
  for (const name of countNames) { const n = v.counts[name]; if (!Number.isSafeInteger(n) || (n as number) < 0) wrong(); counts[name] = n as number; }
  if (countNames.reduce((sum, name) => sum + counts[name], 0) !== sent.length) wrong();
  const questions = v.questions.map((q): Question => {
    if (!object(q) || typeof q.ref !== "string" || !refs.has(q.ref) || !(q.reason === "future" ? q.candidate === null : q.reason === "possible_duplicate")) return wrong();
    const candidate = q.candidate === null ? null : parseEntry(q.candidate);
    if (candidate && candidate.journal_id !== journal) wrong();
    return { ref: q.ref, reason: q.reason as Question["reason"], candidate };
  });
  return { counts, questions };
}
export async function checkReviewed(journal: string, file: ReviewedFile, csrf: string, onProgress: (checked: number) => void, signal?: AbortSignal): Promise<Checked> {
  const total: Checked = { counts: { new: 0, already_imported: 0, changed: 0, possible_duplicate: 0, future: 0 }, questions: [] };
  let checked = 0;
  for (const items of batches(file.items)) {
    const { status, json } = await send("preview", { journal_id: journal, source_sha256: file.source, items }, csrf, signal);
    if (status !== 200) throw new CareError(status, json);
    const part = parseChecked(json, journal, items);
    for (const name of countNames) total.counts[name] += part.counts[name];
    total.questions.push(...part.questions);
    onProgress(checked += items.length);
  }
  return total;
}
/** Saves batch by batch. Every saved batch stays saved, so after a stop or a lost connection the same file carries on. */
export async function saveReviewed(journal: string, file: ReviewedFile, items: ReviewedItem[], csrf: string, onProgress: (p: Progress) => void, stopped: () => boolean): Promise<Progress> {
  const progress: Progress = { imported: 0, already: 0, done: 0, asked: new Set() };
  for (const batch of batches(items)) {
    if (stopped()) break;
    // An entry typed in Butler since the check is a new question. It is left out and the rest of the batch is saved.
    let rest = batch;
    while (rest.length) {
      const body = { journal_id: journal, source_sha256: file.source, submission_key: submissionKey(), items: rest };
      const { status, json } = await send("confirm", body, csrf);
      if (status === 200 || status === 201) {
        const saved = parseImportDone(json, journal);
        progress.imported += saved.imported; progress.already += saved.already_imported;
        break;
      }
      const asked = status === 409 && object(json) && Array.isArray(json.items) ? json.items.map(i => object(i) ? i.ref : null).filter(r => typeof r === "string" && rest.some(i => i.ref === r)) as string[] : [];
      if (!asked.length) throw new CareError(status, json);
      asked.forEach(r => progress.asked.add(r));
      rest = rest.filter(i => !asked.includes(i.ref));
    }
    progress.done += batch.length;
    onProgress({ ...progress });
  }
  return progress;
}
