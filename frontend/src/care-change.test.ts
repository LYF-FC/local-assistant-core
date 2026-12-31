import { expect, it, vi } from "vitest";
import { draftEntries, parseChange } from "./care-api";

const J = "11111111-1111-4111-8111-111111111111", E = "22222222-2222-4222-8222-222222222222";
const entry = { id: E, journal_id: J, type: "feeding", revision: 1, occurrence: { precision: "exact", at: "2026-12-31T10:00:00Z", on: null, source: "explicit" }, values: { kind: "bottle", amount_ml: "180" }, note: null, entered_at: "2026-12-31T10:00:00Z", updated_at: "2026-12-31T10:00:00Z", actor: { id: E, display_name: "Synthetic" }, contributors: [] };
const option = { entry, values: { kind: "bottle", amount_ml: "150" }, occurrence: null, warning: null, again: null };
const change = { action: "correct", duplicate: false, understood: true, text: "Change this entry?", options: [option] };

it("shows a correction only in the shape the server gives", () => {
  expect(parseChange(undefined, J)).toBe(null);
  const found = parseChange(change, J)!;
  expect(found.options[0].entry.values.amount_ml).toBe("180");
  expect(found.options[0].values?.amount_ml).toBe("150");
  for (const bad of [{ ...change, action: "delete" }, { ...change, options: [{ ...option, occurrence: { precision: "exact" } }] }, { ...change, options: Array(6).fill(option) }, { ...change, options: [{ ...option, entry: { ...entry, journal_id: E } }] }]) expect(() => parseChange(bad, J)).toThrow("Invalid");
});
it("tells the server when the parent says that it is an entry", async () => {
  const sent: Record<string, unknown>[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_: string, init: RequestInit) => { sent.push(JSON.parse(String(init.body))); return new Response(JSON.stringify({ journal_id: J, proposals: [], reader: null, at_once_key: null, change }), { status: 200 }); }));
  expect((await draftEntries(J, "no, it was 150", "en", "c")).change?.action).toBe("correct");
  await draftEntries(J, "no, it was 150", "en", "c", undefined, "model", true);
  expect(sent.map(s => s.as_entry ?? null)).toEqual([null, true]);
  vi.unstubAllGlobals();
});
