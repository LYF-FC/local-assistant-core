import { expect, it } from "vitest";
import type { Entry, EntryType, Timeline, Values } from "./care-api";
import { clock, daySummary } from "./care-summary";

const J = "11111111-1111-4111-8111-111111111111";
let n = 0;
function entry(type: EntryType, values: Values, at: string | null = "2026-12-22T15:00:00Z", on: string | null = null): Entry {
  n += 1;
  const id = `22222222-2222-4222-8222-${String(n).padStart(12, "0")}`;
  return { id, journal_id: J, type, revision: 1, occurrence: { precision: at ? "exact" : on ? "date_only" : "unknown", at, on, source: "explicit" }, values, note: null, entered_at: "2026-12-22T15:00:00Z", updated_at: "2026-12-22T15:00:00Z", actor: null, contributors: [], voided: false, void_reason: null };
}
function day(change: Partial<Timeline>, timezone = "Europe/Paris"): Timeline {
  return { journal: { id: J, timezone }, day: "2026-12-22", day_emoji: null, today: "2026-12-22", now: "2026-12-22T15:00:00Z", entries: [], date_only: [], uncertain: [], voided: [], latest: null, latest_by_type: {}, truncated: { entries: false, date_only: false, uncertain: false, voided: false }, ...change };
}

it("adds milk and says which bottles had no amount", () => {
  const [row] = daySummary(day({ entries: [entry("feeding", { kind: "bottle", amount_ml: "120" }), entry("feeding", { kind: "bottle", amount_ml: "90.5" }), entry("feeding", { kind: "bottle" }), entry("feeding", { kind: "solid", foods: ["pear"] })] }));
  expect(row.count).toBe(4);
  expect(row.detail).toBe("bottle ×3, solid · 210.5 ml recorded, 1 bottle without an amount");
});
it("never adds time awake to sleep, and does not ask a length of the ends of a night (spec 141)", () => {
  const night = [entry("sleep", { phase: "started", part: "night" }), entry("sleep", { part: "waking", duration_min: 40 }), entry("sleep", { phase: "ended", part: "night" })];
  expect(daySummary(day({ entries: night }))[0].detail).toBe("1 waking, 40 min");
  expect(daySummary(day({ entries: [...night, entry("sleep", { part: "nap", duration_min: 90 })] }))[0].detail).toBe("1 h 30 min recorded · 1 waking, 40 min");
});
it("adds sleep lengths only where they were recorded", () => {
  expect(daySummary(day({ entries: [entry("sleep", { duration_min: 90 }), entry("sleep", { phase: "started" })] }))[0].detail).toBe("1 h 30 min recorded, 1 entry without a length");
  expect(daySummary(day({ entries: [entry("sleep", { phase: "started" })] }))[0].detail).toBe("");
});
it("names medicines and never adds doses", () => {
  const [row] = daySummary(day({ entries: [entry("medicine", { name: "synthetic-syrup", amount: "5", unit: "ml" }), entry("medicine", { name: "synthetic-syrup", amount: "5", unit: "ml" }), entry("medicine", {})] }));
  expect(row.detail).toBe("synthetic-syrup ×2, name not recorded");
  expect(row.detail).not.toMatch(/ml|5|10/);
});
it("places times on the journal's own clock and leaves unknown times off the line", () => {
  const [row] = daySummary(day({ entries: [entry("diaper", { kind: "wet" }, "2026-12-22T15:00:00Z"), entry("diaper", { kind: "both" }, "2026-12-21T23:05:00Z")], date_only: [entry("diaper", { kind: "dry" }, null, "2026-12-22")], uncertain: [entry("diaper", {}, null)] }));
  expect(row.minutes.map(clock)).toEqual(["00:05", "16:00"]);
  expect([row.count, row.untimed]).toEqual([4, 2]);
  expect(row.detail).toBe("wet, wet and dirty, dry, kind not recorded");
});
it("leaves voided entries out and has no row for a kind without entries", () => {
  expect(daySummary(day({ voided: [{ ...entry("feeding", { kind: "bottle", amount_ml: "120" }), voided: true }] }))).toEqual([]);
  expect(daySummary(day({ entries: [entry("mood", { mood: "calm" }), entry("feeding", {})] })).map(r => r.type)).toEqual(["feeding", "mood"]);
});
