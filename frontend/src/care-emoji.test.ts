import { afterEach, expect, it, vi } from "vitest";
import type { Timeline } from "./care-api";
import { dayEmojis, saveDayEmoji } from "./care-emoji";
import { daySummary } from "./care-summary";

const J = "11111111-1111-4111-8111-111111111111", E = "22222222-2222-4222-8222-222222222222", NOW = "2026-12-22T15:00:00Z";
const entry = (values: object, revision = 1) => ({ id: E, journal_id: J, type: "mood", revision, occurrence: { precision: "date_only", at: null, on: "2026-12-22", source: "explicit" }, values, note: null, entered_at: NOW, updated_at: NOW, actor: null, contributors: [] });
const day = (mark: Timeline["day_emoji"]): Timeline => ({ journal: { id: J, timezone: "Europe/Paris" }, day: "2026-12-22", day_emoji: mark, today: "2026-12-22", now: NOW, entries: [], date_only: [], uncertain: [], voided: [], latest: null, latest_by_type: {}, truncated: { entries: false, date_only: false, uncertain: false, voided: false } });
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const saved = () => reply({ replayed: false, receipt: { submission_key: "abcdefgh", confirmed_at: NOW, entry_ids: [E] }, entries: [entry({ day_emoji: "🥳" })] }, 201);
const asked = (values: object) => reply({ code: "decision_required", items: [{ index: 0, ref: null, code: "decision_required", candidate: entry(values, 3) }] }, 409);
const calls = (fetch: ReturnType<typeof vi.fn>) => fetch.mock.calls.map(([path, init]) => [String(path).replace("/api/v1/care", ""), JSON.parse((init as { body: string }).body)] as const);
afterEach(() => vi.unstubAllGlobals());

it("saves the first emoji of a day as one dated entry", async () => {
  const fetch = vi.fn().mockResolvedValue(saved()); vi.stubGlobal("fetch", fetch);
  await saveDayEmoji(day(null), "🥳", "c");
  expect(calls(fetch)[0][1].items).toEqual([{ type: "mood", occurrence: { precision: "date_only", on: "2026-12-22" }, values: { day_emoji: "🥳" } }]);
});
it("corrects the day's entry when the choice changes, and does nothing when it does not", async () => {
  const fetch = vi.fn().mockResolvedValue(reply(entry({ day_emoji: "😭" }, 2))); vi.stubGlobal("fetch", fetch);
  const chosen = day({ emoji: "🥳", entry_id: E, revision: 1 });
  await saveDayEmoji(chosen, "🥳", "c");
  expect(fetch).not.toHaveBeenCalled();
  await saveDayEmoji(chosen, "😭", "c");
  expect(calls(fetch)).toEqual([[`/entries/${E}/correct`, { journal_id: J, expected_revision: 1, values: { day_emoji: "😭" } }]]);
});
it("corrects the other parent's emoji instead of adding a second one", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(asked({ day_emoji: "🥳" })).mockResolvedValueOnce(reply(entry({ day_emoji: "😭" }, 4))); vi.stubGlobal("fetch", fetch);
  await saveDayEmoji(day(null), "😭", "c");
  expect(calls(fetch)[1]).toEqual([`/entries/${E}/correct`, { journal_id: J, expected_revision: 3, values: { day_emoji: "😭" } }]);
});
it("keeps a real mood of that day beside the emoji", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(asked({ mood: "crying" })).mockResolvedValueOnce(saved()); vi.stubGlobal("fetch", fetch);
  await saveDayEmoji(day(null), "🥳", "c");
  expect(calls(fetch)[1][1].items[0].duplicate_decision).toEqual({ decision: "different", candidate_id: E, candidate_revision: 3 });
});
it("names every choice for a screen reader and is not counted as a mood", () => {
  expect(new Set(dayEmojis.map(([, name]) => name)).size).toBe(dayEmojis.length);
  expect(dayEmojis.every(([, name]) => /^[a-z ]+$/.test(name))).toBe(true);
  expect(daySummary({ ...day(null), date_only: [{ ...entry({ day_emoji: "🥳" }), voided: false, void_reason: null } as Timeline["date_only"][number]] })).toEqual([]);
});
