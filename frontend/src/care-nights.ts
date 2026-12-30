import { CareError, clockLabel, parseEntry } from "./care-api";
import type { Entry } from "./care-api";

// Spec 141: nights a parent logged. It states times and lengths; it never says whether they are good, short or late.
export type Night = { wake_date: string; start: string; end: string; midpoint: string; span_min: number; awake_min: number | null; wakings: number; entry_ids: string[] };
export type Reason = "no_wake" | "no_start" | "two_starts" | "two_wakes" | "unusual_length" | "no_length" | "overlap";
export type Range = { low: string; middle: string; high: string };
export type Typical = { span: { low: number; middle: number; high: number }; onset: Range; wake: Range; midpoint: Range };
export type Period = { days: number; nights: number; needed: number; typical: Typical | null };
export type Nights = { today: string; asleep_since: string | null; nights: Night[]; to_check: { reason: Reason; entry_ids: string[] }[]; periods: Period[]; usual_onset: { from: string; to: string; nights: number } | null; entries: Entry[] };

type Raw = Record<string, unknown>;
function invalid(): never { throw new Error("Invalid journal response"); }
const object = (v: unknown): v is Raw => typeof v === "object" && v !== null && !Array.isArray(v);
const instant = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v);
const clock = (v: unknown): v is string => typeof v === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(v);
const whole = (v: unknown): v is number => Number.isSafeInteger(v) && (v as number) >= 0;
const list = <T>(v: unknown, max: number, read: (item: Raw) => T): T[] => Array.isArray(v) && v.length <= max ? v.map(item => object(item) ? read(item) : invalid()) : invalid();
const reasons: Record<Reason, string> = {
  no_wake: "Fell asleep for the night, but no “up for the day”.", no_start: "Up for the day, but no “asleep for the night”.",
  two_starts: "Asleep for the night twice.", two_wakes: "Up for the day twice.", unusual_length: "Shorter than 3 hours or longer than 16.",
  no_length: "A night without its length.", overlap: "Two entries for the same night do not agree.",
};

export function parseNights(v: unknown, journal: string): Nights {
  if (!object(v) || v.journal_id !== journal || !isDay(v.today) || !(v.asleep_since === null || instant(v.asleep_since)) || !Array.isArray(v.entries) || v.entries.length > 1501 || !object(v.trends)) return invalid();
  const entries = v.entries.map(parseEntry), known = new Set(entries.map(e => e.id));
  if (entries.some(e => e.journal_id !== journal || e.type !== "sleep")) invalid();
  const ids = (raw: unknown): string[] => Array.isArray(raw) && raw.length > 0 && raw.every(i => typeof i === "string" && known.has(i)) ? raw as string[] : invalid();
  const times = (r: unknown): Range => object(r) && clock(r.low) && clock(r.middle) && clock(r.high) ? { low: r.low, middle: r.middle, high: r.high } : invalid();
  const usual = v.trends.usual_onset;
  return {
    today: v.today, asleep_since: v.asleep_since, entries,
    nights: list(v.nights, 60, n => {
      if (!isDay(n.wake_date) || !instant(n.start) || !instant(n.end) || !instant(n.midpoint) || Date.parse(n.start) >= Date.parse(n.end) || !whole(n.span_min) || !(n.awake_min === null || (whole(n.awake_min) && n.awake_min <= n.span_min)) || !whole(n.wakings)) return invalid();
      return { wake_date: n.wake_date, start: n.start, end: n.end, midpoint: n.midpoint, span_min: n.span_min, awake_min: n.awake_min, wakings: n.wakings, entry_ids: ids(n.entry_ids) };
    }),
    to_check: list(v.to_check, 1500, p => Object.hasOwn(reasons, String(p.reason)) ? { reason: p.reason as Reason, entry_ids: ids(p.entry_ids) } : invalid()),
    periods: list(v.trends.periods, 2, p => {
      if (!whole(p.days) || !whole(p.nights) || !whole(p.needed)) return invalid();
      if (p.typical === null) return { days: p.days, nights: p.nights, needed: p.needed, typical: null };
      const t = p.typical;
      if (!object(t) || !object(t.span) || !whole(t.span.low) || !whole(t.span.middle) || !whole(t.span.high)) return invalid();
      return { days: p.days, nights: p.nights, needed: p.needed, typical: { span: { low: t.span.low, middle: t.span.middle, high: t.span.high }, onset: times(t.onset), wake: times(t.wake), midpoint: times(t.midpoint) } };
    }),
    usual_onset: usual === null ? null : object(usual) && clock(usual.from) && clock(usual.to) && whole(usual.nights) ? { from: usual.from, to: usual.to, nights: usual.nights } : invalid(),
  };
}
export async function loadNights(journal: string, csrf: string, signal?: AbortSignal): Promise<Nights> {
  const response = await fetch("/api/v1/care/nights", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify({ journal_id: journal }) });
  let json: unknown = null;
  try { json = await response.json(); } catch { json = null; }
  if (response.status !== 200) throw new CareError(response.status, json);
  return parseNights(json, journal);
}

export const lengthText = (min: number) => `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")}`;
/** The day on the journal's own clock: an entry after midnight is not the day before. */
export const dayText = (at: string, timezone: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: timezone }).format(new Date(at));
export const reasonText = (reason: Reason) => reasons[reason];
/** Never calls the whole span "slept": without a logged waking, nobody knows. */
export function nightText(night: Night, timezone: string): string {
  const base = `${clockLabel(night.start, timezone)} to ${clockLabel(night.end, timezone)} · overnight span ${lengthText(night.span_min)} · midpoint ${clockLabel(night.midpoint, timezone)}`;
  if (night.awake_min === null) return `${base} · a waking is unclear, so only the span is shown`;
  if (!night.wakings) return `${base} · no waking logged`;
  return `${base} · ${night.wakings} ${night.wakings === 1 ? "waking" : "wakings"} logged, ${night.awake_min} min · ${lengthText(night.span_min - night.awake_min)} outside the logged wakings`;
}
