import { afterEach, expect, it, vi } from "vitest";
import { CareError } from "./care-api";
import { dayText, lengthText, loadNights, nightText, parseNights, reasonText } from "./care-nights";
import type { Night } from "./care-nights";

const J = "11111111-1111-4111-8111-111111111111", E = "33333333-3333-4333-8333-333333333333", U = "44444444-4444-4444-8444-444444444444";
const person = { id: U, display_name: "Synthetic parent" };
const entry = { id: E, journal_id: J, type: "sleep", revision: 1, occurrence: { precision: "exact", at: "2026-12-21T19:30:00Z", on: null, source: "explicit" }, values: { phase: "slept", part: "night", duration_min: 630 }, note: null, entered_at: "2026-12-22T07:05:00Z", updated_at: "2026-12-22T07:05:00Z", actor: person, contributors: [person], voided: false, void_reason: null };
const night: Night = { wake_date: "2026-12-22", start: "2026-12-21T19:30:00Z", end: "2026-12-22T06:00:00Z", midpoint: "2026-12-22T00:45:00Z", span_min: 630, awake_min: 0, wakings: 0, entry_ids: [E] };
const time = { low: "20:15", middle: "20:30", high: "20:45" };
const typical = { span: { low: 600, middle: 630, high: 640 }, onset: time, wake: time, midpoint: time };
const good = { journal_id: J, today: "2026-12-22", asleep_since: null, nights: [night], to_check: [{ reason: "no_wake", entry_ids: [E] }], trends: { periods: [{ days: 7, nights: 4, needed: 4, typical }, { days: 28, nights: 4, needed: 8, typical: null }], usual_onset: null }, entries: [entry] };
afterEach(() => vi.unstubAllGlobals());

it("reads the nights and refuses another journal, an unknown entry or reason, and impossible lengths", async () => {
  const parsed = parseNights(good, J);
  expect(parsed.nights).toEqual([night]);
  expect(parsed.periods[0].typical).toEqual(typical);
  for (const bad of [{ ...good, journal_id: E }, { ...good, entries: [] }, { ...good, to_check: [{ reason: "bad_sleep", entry_ids: [E] }] }, { ...good, nights: [{ ...night, awake_min: 700 }] }, { ...good, nights: [{ ...night, end: night.start }] }, { ...good, trends: { ...good.trends, usual_onset: { from: "20h", to: "21:00", nights: 14 } } }]) expect(() => parseNights(bad, J)).toThrow("Invalid journal response");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "Access denied" }), { status: 403 })));
  await expect(loadNights(J, "c")).rejects.toBeInstanceOf(CareError);
});
it("calls it a span, and says what is not known", () => {
  expect(nightText(night, "Europe/Paris")).toBe("20:30 to 07:00 · overnight span 10 h 30 · midpoint 01:45 · no waking logged");
  expect(nightText({ ...night, wakings: 1, awake_min: 40 }, "Europe/Paris")).toContain("1 waking logged, 40 min · 9 h 50 outside the logged wakings");
  expect(nightText({ ...night, wakings: 1, awake_min: null }, "Europe/Paris")).toContain("a waking is unclear, so only the span is shown");
  expect(dayText("2026-12-21T23:30:00Z", "Europe/Paris")).toBe("22 Dec");
  expect(lengthText(605)).toBe("10 h 05");
  expect(reasonText("no_wake")).toContain("no “up for the day”");
});
