import { localTime } from "./care-api";
import type { Entry, EntryType, Timeline } from "./care-api";

// Spec 135: one day at a glance, from the timeline that is already on the screen. Pure, so it can be tested without a
// browser. It counts and adds what was recorded; it never says whether that is much, little or enough.
export type Row = { type: EntryType; count: number; detail: string; minutes: number[]; untimed: number };

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
function total(entries: Entry[], field: string): { sum: number; missing: number } {
  const found = entries.map(e => Number(e.values[field])).filter(n => Number.isFinite(n) && n > 0);
  return { sum: Math.round(found.reduce((a, b) => a + b, 0) * 100) / 100, missing: entries.length - found.length };
}
const tally = (names: string[]) => [...names.reduce((m, n) => m.set(n, (m.get(n) ?? 0) + 1), new Map<string, number>())].map(([name, n]) => (n > 1 ? `${name} ×${n}` : name)).join(", ");
const hours = (min: number) => (min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`);

function detail(type: EntryType, entries: Entry[]): string {
  if (type === "feeding") {
    const bottles = entries.filter(e => e.values.kind === "bottle" || e.values.amount_ml !== undefined), ml = total(bottles, "amount_ml");
    return [tally(entries.map(e => String(e.values.kind ?? "kind not recorded"))), ml.sum ? `${ml.sum} ml recorded${ml.missing ? `, ${plural(ml.missing, "bottle")} without an amount` : ""}` : ""].filter(Boolean).join(" · ");
  }
  if (type === "sleep") {
    // Time awake is not sleep, and the two ends of a night have no length of their own (spec 141).
    const awake = entries.filter(e => e.values.part === "waking");
    const asleep = entries.filter(e => e.values.part !== "waking" && !(e.values.part === "night" && (e.values.phase === "started" || e.values.phase === "ended")));
    const min = total(asleep, "duration_min"), up = total(awake, "duration_min");
    return [min.sum ? `${hours(min.sum)} recorded${min.missing ? `, ${plural(min.missing, "entry", "entries")} without a length` : ""}` : "", awake.length ? `${plural(awake.length, "waking")}${up.sum ? `, ${hours(up.sum)}` : ""}` : ""].filter(Boolean).join(" · ");
  }
  // Names only. Doses are never added up here: the entries below show each one.
  if (type === "medicine") return tally(entries.map(e => String(e.values.name ?? "name not recorded")));
  if (type === "diaper") return tally(entries.map(e => (e.values.kind === "both" ? "wet and dirty" : String(e.values.kind ?? "kind not recorded"))));
  if (type === "vaccine") return entries.map(e => `${e.values.name ?? "name not recorded"}${e.values.status === "planned" ? " (planned)" : ""}`).join(", ");
  if (type === "hygiene") return tally(entries.map(e => String(e.values.kind ?? "kind not recorded").replace("_", " ")));
  return "";
}

/** Rows in a fixed order, the everyday kinds first; a kind with no entry that day has no row. */
const order: EntryType[] = ["feeding", "diaper", "sleep", "medicine", "temperature", "symptom", "mood", "hygiene", "growth", "milestone", "vaccine", "appointment", "observation"];
export function daySummary(timeline: Timeline): Row[] {
  const timezone = timeline.journal.timezone;
  return order.flatMap(type => {
    const timed = timeline.entries.filter(e => e.type === type && e.occurrence.at !== null);
    const untimed = [...timeline.date_only, ...timeline.uncertain].filter(e => e.type === type && e.values.day_emoji === undefined); // the day's emoji is not a mood (spec 139)
    const all = [...timed, ...untimed];
    if (!all.length) return [];
    const minutes = timed.map(e => { const [h, m] = localTime(e.occurrence.at as string, timezone).split(":").map(Number); return h * 60 + m; }).sort((a, b) => a - b);
    return [{ type, count: all.length, detail: detail(type, all), minutes, untimed: untimed.length }];
  });
}
export const clock = (minute: number) => `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
