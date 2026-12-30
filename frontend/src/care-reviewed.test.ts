import { afterEach, expect, it, vi } from "vitest";
import { CareError } from "./care-api";
import { BATCH, FORMAT, batches, checkReviewed, isReviewedFile, kinds, parseChecked, parseReviewed, readReviewed, saveReviewed } from "./care-reviewed";

const J = "11111111-1111-4111-8111-111111111111", E = "33333333-3333-4333-8333-333333333333", U = "44444444-4444-4444-8444-444444444444";
const TZ = "Europe/Paris";
const one = (id: string, extra: object = {}) => ({ id, status: "clear", review_reasons: [], flags: [], source: { line: 7, day: "2026-03-01", text: "synthetic original line" }, item: { type: "feeding", occurrence: { precision: "exact", at: "2026-03-01T07:00:00Z" }, values: { kind: "bottle", amount_ml: 120 } }, ...extra });
const file = (extra: object = {}) => JSON.stringify({ format: FORMAT, version: 2, timezone: TZ, source: { sha256: "a".repeat(64) }, first_day: "2026-03-01", last_day: "2026-03-02", entries: [one("L1-1"), one("L1-2", { item: { type: "sleep", occurrence: { precision: "date_only", on: "2026-03-02" }, values: {}, note: "long nap" } })], day_emoji: { "2026-03-01": "😊" }, ...extra });
const person = { id: U, display_name: "Synthetic parent" };
const candidate = { id: E, journal_id: J, type: "feeding", revision: 1, occurrence: { precision: "exact", at: "2026-03-01T07:05:00Z", on: null, source: "explicit" }, values: { kind: "bottle" }, note: null, entered_at: "2026-03-01T07:05:00Z", updated_at: "2026-03-01T07:05:00Z", actor: person, contributors: [person], voided: false, void_reason: null };
const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const counts = { new: 0, already_imported: 0, changed: 0, possible_duplicate: 0, future: 0 };
afterEach(() => vi.unstubAllGlobals());

it("reads entries and day emojis, and never carries the original line", () => {
  const read = parseReviewed(file(), TZ);
  expect(read.items.map(i => i.ref)).toEqual(["L1-1", "L1-2", "D2026-03-01"]);
  expect(read.items[1].note).toBe("long nap");
  expect(read.items[2]).toEqual({ ref: "D2026-03-01", line: null, type: "mood", occurrence: { precision: "date_only", on: "2026-03-01" }, values: { day_emoji: "😊" } });
  expect(JSON.stringify(read).includes("synthetic original line")).toBe(false);
  expect(kinds(read.items)).toEqual([["day emoji", 1], ["feeding", 1], ["sleep", 1]]);
  // A parent can add an entry the note never had: it has no line.
  expect(parseReviewed(file({ entries: [one("P1", { source: { line: null, day: "2026-03-01", text: "" } })] }), TZ).items[0].line).toBe(null);
  expect(isReviewedFile({ name: "Note.JSON" })).toBe(true);
  expect(isReviewedFile({ name: "note.docx" })).toBe(false);
});
it("refuses another format or time zone, an unfinished review, and entries without a time or with a shared reference", async () => {
  const bad: [string, string][] = [["{", "not a readable"], [file({ format: "x" }), "Butler knows"], [file({ version: 1 }), "Butler knows"], [file({ timezone: "UTC" }), "uses UTC time"], [file({ entries: [] }), "incomplete"], [file({ entries: [one("L1-1", { status: "review", review_reasons: ["time"] })] }), "1 entry in that note still needs your review"], [file({ entries: [one("L1-1"), one("L1-1")] }), "same reference"], [file({ entries: [one("L1-1", { item: { type: "feeding", occurrence: { precision: "unknown" }, values: {} } })] }), "Entry 1 of the file is incomplete"]];
  for (const [text, why] of bad) expect(() => parseReviewed(text, TZ)).toThrow(why);
  await expect(readReviewed({ size: 9 * 1024 * 1024 } as Blob, TZ)).rejects.toThrow("too large");
});
it("checks in batches and adds the answers up", async () => {
  const many = parseReviewed(file({ entries: Array.from({ length: 450 }, (_, i) => one(`L${i}`)), day_emoji: {} }), TZ);
  expect(batches(many.items).map(b => b.length)).toEqual([BATCH, BATCH, 50]);
  const fetch = vi.fn().mockImplementation(async (_: string, init: { body: string }) => { const sent = JSON.parse(init.body).items; return reply(200, { journal_id: J, counts: { ...counts, new: sent.length - 1, possible_duplicate: 1 }, questions: [{ ref: sent[0].ref, reason: "possible_duplicate", candidate }] }); });
  vi.stubGlobal("fetch", fetch);
  const seen: number[] = [];
  const result = await checkReviewed(J, many, "c", n => seen.push(n));
  expect(seen).toEqual([200, 400, 450]);
  expect(result.counts.new).toBe(447);
  expect(result.questions.map(q => q.ref)).toEqual(["L0", "L200", "L400"]);
  expect(() => parseChecked({ journal_id: J, counts, questions: [] }, J, many.items.slice(0, 1))).toThrow("Invalid journal response");
});
it("saves the rest of a batch when a similar entry appeared meanwhile, and stops between batches", async () => {
  const read = parseReviewed(file(), TZ), bodies: { submission_key: string; items: { ref: string }[] }[] = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_: string, init: { body: string }) => {
    bodies.push(JSON.parse(init.body));
    return bodies.length === 1 ? reply(409, { code: "decision_required", items: [{ index: 0, ref: "L1-1", code: "decision_required" }] }) : reply(201, { replayed: false, imported: 1, already_imported: 1, entries: [candidate], receipt: {} });
  }));
  const done = await saveReviewed(J, read, read.items, "c", () => undefined, () => false);
  expect([done.imported, done.already, done.done]).toEqual([1, 1, 3]);
  expect([...done.asked]).toEqual(["L1-1"]);
  expect(bodies[1].items.map(i => i.ref)).toEqual(["L1-2", "D2026-03-01"]);
  expect(bodies[0].submission_key === bodies[1].submission_key).toBe(false);
  expect((await saveReviewed(J, read, read.items, "c", () => undefined, () => true)).done).toBe(0);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(403, { detail: "Access denied" })));
  await expect(saveReviewed(J, read, read.items, "c", () => undefined, () => false)).rejects.toBeInstanceOf(CareError);
});
