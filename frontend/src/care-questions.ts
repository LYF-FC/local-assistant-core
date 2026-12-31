import { careRequest, CareError, parseEntry, parseReader } from "./care-api";
import type { Entry, Reader } from "./care-api";

// Specs 144 and 149. Butler works out every answer from saved entries; the page only shows it.
export type Answer = { understood: boolean; text: string; used: number; entries: Entry[]; reader: Reader | null };
export type Handover = { since: string; now: string; sections: { title: string; lines: string[] }[]; truncated: boolean };
export type DoctorPart = "symptoms" | "temperatures" | "medicines" | "growth" | "vaccines" | "feeding" | "sleep" | "notes" | "moods";
export type DoctorSection = { part: DoctorPart; title: string; columns: string[]; rows: string[][]; missing: number; days_without: string[] };
export type DoctorPage = { from: string; to: string; timezone: string; sections: DoctorSection[]; truncated: boolean };
export const doctorParts: [DoctorPart, string][] = [["symptoms", "Symptoms"], ["temperatures", "Temperatures"], ["medicines", "Medicines"], ["feeding", "Milk and meals"], ["sleep", "Sleep"], ["growth", "Weight and length"], ["vaccines", "Vaccines"], ["notes", "Notes and milestones"], ["moods", "Moods"]];

type Raw = Record<string, unknown>;
function invalid(): never { throw new Error("Invalid journal response"); }
const object = (v: unknown): v is Raw => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;
const texts = (v: unknown, most: number, max: number): string[] => Array.isArray(v) && v.length <= most && v.every(x => text(x, max)) ? v as string[] : invalid();
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const instant = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));

const STARTS = /^\s*(?:when|what|which|how|did|does|has|have|is|was|were|can|could|should|may|quand|combien|quel(?:le)?s?|est-ce|qu['’]est|que |quoi|comment|a-t-(?:il|elle)|depuis quand|peut-on|puis-je|cu[aá]ndo|cu[aá]nt[oa]s?|qu[eé] |cu[aá]l|c[oó]mo|puedo|ha (?:comido|dormido|tomado|tenido))(?![a-zà-ÿ])/i;
/** Whether the text asks something. The parent can always say that it was an entry after all. */
export const isQuestion = (value: string) => /\?\s*$/.test(value) || value.trimStart().startsWith("¿") || STARTS.test(value);

export function parseAnswer(v: unknown, journal: string): Answer {
  if (!object(v) || v.journal_id !== journal || typeof v.understood !== "boolean" || !text(v.text, 4000) || !Number.isSafeInteger(v.used) || !Array.isArray(v.entries) || v.entries.length > 20) return invalid();
  const entries = v.entries.map(parseEntry);
  if (entries.some(e => e.journal_id !== journal)) return invalid();
  return { understood: v.understood, text: v.text, used: v.used as number, entries, reader: parseReader(v.reader) };
}
export function parseHandover(v: unknown, journal: string): Handover {
  if (!object(v) || v.journal_id !== journal || !instant(v.since) || !instant(v.now) || typeof v.truncated !== "boolean" || !Array.isArray(v.sections) || v.sections.length > 10) return invalid();
  return { since: v.since, now: v.now, truncated: v.truncated, sections: v.sections.map(s => object(s) && text(s.title, 60) ? { title: s.title, lines: texts(s.lines, 4000, 2000) } : invalid()) };
}
export function parseDoctor(v: unknown, journal: string): DoctorPage {
  if (!object(v) || v.journal_id !== journal || !isDay(v.from) || !isDay(v.to) || !text(v.timezone, 64) || typeof v.truncated !== "boolean" || !Array.isArray(v.sections) || v.sections.length > 9) return invalid();
  return { from: v.from, to: v.to, timezone: v.timezone, truncated: v.truncated, sections: v.sections.map(s => {
    if (!object(s) || !doctorParts.some(([p]) => p === s.part) || !text(s.title, 80) || !Array.isArray(s.rows) || s.rows.length > 400 || !Number.isSafeInteger(s.missing) || !Array.isArray(s.days_without) || !s.days_without.every(isDay)) return invalid();
    const columns = texts(s.columns, 6, 40);
    const rows = s.rows.map(r => { const row = texts(r, 6, 2000); return row.length === columns.length ? row : invalid(); });
    return { part: s.part as DoctorPart, title: s.title, columns, rows, missing: s.missing as number, days_without: s.days_without as string[] };
  }) };
}
async function post<T>(path: string, body: object, csrf: string, read: (v: unknown) => T, signal?: AbortSignal): Promise<T> {
  const { status, json } = await careRequest(path, body, csrf, signal);
  if (status !== 200) throw new CareError(status, json);
  return read(json);
}
export const askJournal = (journal: string, question: string, csrf: string, signal?: AbortSignal, reader: "model" | "rules" = "model") => post("/ask", { journal_id: journal, text: question, reader }, csrf, v => parseAnswer(v, journal), signal);
export const loadHandover = (journal: string, since: string, csrf: string, signal?: AbortSignal) => post("/handover", { journal_id: journal, since }, csrf, v => parseHandover(v, journal), signal);
export const loadDoctor = (journal: string, days: number, parts: DoctorPart[], csrf: string, signal?: AbortSignal) => post("/doctor", { journal_id: journal, days, parts }, csrf, v => parseDoctor(v, journal), signal);
/** The same words as on the screen, for a message the parent sends. */
export const handoverText = (h: Handover) => h.sections.map(s => `${s.title}\n${s.lines.map(l => `- ${l}`).join("\n")}`).join("\n\n");
export const hoursAgo = (now: Date, hours: number) => new Date(now.getTime() - hours * 3600_000).toISOString();
