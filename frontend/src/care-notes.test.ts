import { expect, it, vi } from "vitest";
import { closeNote, loadNotes, makeKey, parseNotes } from "./care-notes";

const J = "11111111-1111-4111-8111-111111111111", E = "22222222-2222-4222-8222-222222222222", KEY = `bcap_${"A".repeat(43)}`;
const parent = { id: E, display_name: "Synthetic" };
const view = { journal_id: J, notes: [{ id: E, text: "wet diaper", said_at: "2026-12-31T10:00:00Z", parent, phone: "Phone" }], removed_unchecked: 0, keys: [{ id: E, label: "Phone", parent, created_at: "2026-12-31T09:00:00Z" }] };
const answer = (status: number, body: unknown, sent: unknown[] = []) => { vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => { sent.push([url, JSON.parse(String(init.body))]); return new Response(JSON.stringify(body), { status }); })); return sent; };

it("shows notes and keys only in the shape the server gives", () => {
  expect(parseNotes(view, J).notes[0].parent).toBe("Synthetic");
  for (const bad of [null, { ...view, journal_id: E }, { ...view, notes: [{ id: E }] }, { ...view, removed_unchecked: "1" }]) expect(() => parseNotes(bad, J)).toThrow("Invalid");
});
it("shows nothing where it is switched off", async () => {
  answer(404, { detail: "Not Found" });
  expect(await loadNotes(J, "c")).toBe(null);
  vi.unstubAllGlobals();
});
it("gets the key once, and tells when no more can be made", async () => {
  const sent = answer(201, { key: KEY, ...view });
  expect((await makeKey(J, "Phone", "c"))?.key).toBe(KEY);
  expect(sent).toEqual([["/api/v1/care/notes/keys", { journal_id: J, label: "Phone" }]]);
  answer(409, { code: "too_many_keys" });
  expect(await makeKey(J, "Phone", "c")).toBe(null);
  answer(201, { key: "something else", ...view });
  await expect(makeKey(J, "Phone", "c")).rejects.toThrow("Invalid");
  const closed = answer(200, { ...view, notes: [] });
  expect((await closeNote(J, E, "saved", "c")).notes.length).toBe(0);
  expect(closed).toEqual([["/api/v1/care/notes/close", { journal_id: J, note_id: E, how: "saved" }]]);
  vi.unstubAllGlobals();
});
