import { afterEach, expect, it, vi } from "vitest";
import { CareError, MAX_NOTE_BYTES, MAX_REQUEST_CHARS, confirmEntries, confirmImport, correctable, correctEntry, decideFood, describeValues, diffValues, draftEntries, editedOccurrence, entryHistory, exportJournal, importMessage, listJournals, loadFoods, loadTimeline, localTime, occurrenceFields, occurrenceLabel, parseEntry, parseFoods, parseImportDone, parseImportPreview, parseProposals, parseTimeline, previewImport, readNote, shiftDay, submissionKey, voidEntry, zonedInstant } from "./care-api";

const J = "11111111-1111-4111-8111-111111111111";
const E = "22222222-2222-4222-8222-222222222222";
const P = "33333333-3333-4333-8333-333333333333";
const NOW = "2026-12-22T15:00:00Z";
const person = { id: P, display_name: "Synthetic parent" };
const entry = { id: E, journal_id: J, type: "feeding", revision: 1, occurrence: { precision: "exact", at: NOW, on: null, source: "entry_time" }, values: { kind: "bottle", amount_ml: "120" }, note: null, entered_at: NOW, updated_at: NOW, actor: person, contributors: [person] };
const timeline = { journal: { id: J, timezone: "Europe/Paris" }, day: "2026-12-22", today: "2026-12-22", now: NOW, entries: [entry], date_only: [], uncertain: [], latest: entry, latest_by_type: { feeding: entry }, truncated: { entries: false, date_only: false, uncertain: false, voided: false } };
const proposal = { ref: "p1", source_text: "milk", type: "feeding", occurrence: { precision: "exact" }, values: {}, note: null, status: "clear", question: null, followups: [{ field: "amount_ml", kind: "number", label: "How many ml? (optional)" }], possible_duplicate: null };
const saved = { replayed: false, receipt: { submission_key: "abcdefgh", confirmed_at: NOW, entry_ids: [E] }, entries: [entry] };
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const signal = () => new AbortController().signal;
afterEach(() => vi.unstubAllGlobals());

it("sends same-origin, no-store POST bodies with the CSRF token and never puts content in the URL", async () => {
  const fetch = vi.fn().mockResolvedValue(reply(timeline));
  vi.stubGlobal("fetch", fetch);
  const abort = signal();
  expect(await loadTimeline(J, "2026-12-21", "synthetic-csrf", abort)).toMatchObject({ day: "2026-12-22" });
  expect(fetch).toHaveBeenCalledWith("/api/v1/care/timeline", expect.objectContaining({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal: abort, headers: { "Content-Type": "application/json", "X-CSRF-Token": "synthetic-csrf" } }));
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ journal_id: J, day: "2026-12-21" });
});
it("lists journals and validates them", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ journals: [{ id: J, timezone: "UTC" }] })));
  expect(await listJournals("c")).toEqual([{ id: J, timezone: "UTC" }]);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ journals: [{ id: "x", timezone: "UTC" }] })));
  await expect(listJournals("c")).rejects.toThrow("Invalid journal");
});
const exported = { format: "butler-care-journal-export", version: 1, journal: { id: J, timezone: "UTC" }, entries: [], receipts: [] };
it("downloads the exact bytes of the export with a POST, the CSRF token and a name built from the journal id", async () => {
  const body = JSON.stringify(exported) + "\n";
  const fetch = vi.fn().mockResolvedValue(new Response(body, { status: 200, headers: { "Content-Disposition": 'attachment; filename="../../evil.json"' } }));
  vi.stubGlobal("fetch", fetch);
  const file = await exportJournal(J, "synthetic-csrf");
  expect(fetch).toHaveBeenCalledWith("/api/v1/care/export", expect.objectContaining({ method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", headers: { "Content-Type": "application/json", "X-CSRF-Token": "synthetic-csrf" } }));
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ journal_id: J });
  expect(file.filename).toBe(`butler-care-journal-${J}.json`);
  expect(await file.blob.text()).toBe(body);
});
it("refuses an export that is denied, for another journal or not the expected format", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Access denied" }, 403)));
  const denied = await exportJournal(J, "c").catch(e => e);
  expect(denied).toBeInstanceOf(CareError);
  expect(denied.status).toBe(403);
  expect(denied.message).not.toContain("Access denied");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ ...exported, journal: { id: E, timezone: "UTC" } })));
  await expect(exportJournal(J, "c")).rejects.toThrow("Invalid journal response");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ ...exported, format: "other" })));
  await expect(exportJournal(J, "c")).rejects.toThrow("Invalid journal response");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not json", { status: 200 })));
  await expect(exportJournal(J, "c")).rejects.toThrow("Invalid journal response");
});
it.each([401, 403, 404, 409, 422, 503])("turns a %s into a sanitized CareError", async status => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Synthetic private upstream" }, status)));
  const failure = await loadTimeline(J, null, "c").catch(e => e);
  expect(failure).toBeInstanceOf(CareError);
  expect(failure.message).not.toContain("Synthetic private upstream");
});
it.each([{ type: "nap" }, { revision: 0 }, { journal_id: "x" }, { values: { amount_ml: null } }, { values: { x: { a: 1 } } }, { occurrence: { precision: "exact", at: null, on: null, source: "entry_time" } }, { occurrence: { precision: "date_only", at: NOW, on: "2026-12-22", source: "explicit" } }, { note: "x".repeat(501) }, { contributors: Array(9).fill(person) }])("rejects an invalid entry %j", change => {
  expect(() => parseEntry({ ...entry, ...change })).toThrow("Invalid journal");
});
it("accepts date-only and unknown occurrence without inventing an instant", () => {
  expect(parseEntry({ ...entry, occurrence: { precision: "date_only", at: null, on: "2026-12-22", source: "explicit" } }).occurrence.at).toBeNull();
  expect(parseEntry({ ...entry, occurrence: { precision: "unknown", at: null, on: null, source: "explicit" } }).occurrence.on).toBeNull();
});
it("binds a timeline to the requested journal", () => {
  expect(parseTimeline(timeline, J).entries).toHaveLength(1);
  expect(() => parseTimeline(timeline, E)).toThrow("Invalid journal");
  expect(() => parseTimeline({ ...timeline, entries: [{ ...entry, journal_id: E }] }, J)).toThrow("Invalid journal");
  expect(() => parseTimeline({ ...timeline, entries: [entry, entry] }, J)).toThrow("Invalid journal");
});
it("validates proposals and never accepts a model-written note", async () => {
  expect(parseProposals({ journal_id: J, proposals: [proposal] }, J)[0]).toMatchObject({ type: "feeding", status: "clear" });
  expect(() => parseProposals({ journal_id: J, proposals: [{ ...proposal, note: "invented" }] }, J)).toThrow("Invalid journal");
  expect(() => parseProposals({ journal_id: J, proposals: [{ ...proposal, type: "surgery" }] }, J)).toThrow("Invalid journal");
  expect(() => parseProposals({ journal_id: E, proposals: [proposal] }, J)).toThrow("Invalid journal");
  const asking = { ...proposal, type: null, status: "needs_decision", question: { kind: "choose_type", prompt: "What should this be saved as?", options: ["observation"] } };
  expect(parseProposals({ journal_id: J, proposals: [asking] }, J)[0].question).toMatchObject({ kind: "choose_type" });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ journal_id: J, proposals: [proposal] })));
  expect((await draftEntries(J, "milk", "en", "c")).proposals).toHaveLength(1);
});
it("separates a saved result, a review request and a failure when confirming", async () => {
  const item = { type: "feeding" as const, occurrence: { precision: "exact" as const }, values: {} };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(saved, 201)));
  expect(await confirmEntries(J, "abcdefgh", [item], "c")).toMatchObject({ kind: "saved", replayed: false });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ ...saved, replayed: true }, 200)));
  expect(await confirmEntries(J, "abcdefgh", [item], "c")).toMatchObject({ kind: "saved", replayed: true });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "decision_required", items: [{ index: 0, ref: "p1", code: "decision_required", candidate: entry }] }, 409)));
  const review = await confirmEntries(J, "abcdefgh", [item], "c");
  expect(review).toMatchObject({ kind: "review", code: "decision_required" });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "decision_required", items: [{ index: 3, code: "decision_required", candidate: null }] }, 409)));
  await expect(confirmEntries(J, "abcdefgh", [item], "c")).rejects.toThrow("Invalid journal");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "submission_key_payload_changed" }, 409)));
  await expect(confirmEntries(J, "abcdefgh", [item], "c")).rejects.toBeInstanceOf(CareError);
});
it("returns the current entry on a revision conflict and keeps other errors as errors", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "revision_conflict", current: { ...entry, revision: 2 } }, 409)));
  expect(await correctEntry(J, E, { expected_revision: 1, note: "n" }, "c")).toMatchObject({ kind: "conflict", current: { revision: 2 } });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Nothing changed" }, 422)));
  await expect(correctEntry(J, E, { expected_revision: 1, note: "n" }, "c")).rejects.toBeInstanceOf(CareError);
});
it("requires a gapless history for the requested entry", async () => {
  const revision = { revision: 1, source: "typed_entry", actor: person, revised_at: NOW, occurrence: entry.occurrence, values: entry.values, note: null };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ entry_id: E, revisions: [revision, { ...revision, revision: 2, source: "typed_merge" }] })));
  expect(await entryHistory(J, E, "c")).toHaveLength(2);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ entry_id: E, revisions: [{ ...revision, revision: 2 }] })));
  await expect(entryHistory(J, E, "c")).rejects.toThrow("Invalid journal");
});
it("formats times in the journal's zone and converts wall-clock times back to instants", () => {
  expect(localTime("2026-12-22T13:30:00Z", "Europe/Paris")).toBe("14:30");
  expect(zonedInstant("2026-12-22", "14:30", "Europe/Paris")).toBe("2026-12-22T13:30:00.000Z");
  expect(zonedInstant("2026-07-01", "14:30", "Europe/Paris")).toBe("2026-07-01T12:30:00.000Z");
  expect(zonedInstant("2026-12-22", "09:05", "UTC")).toBe("2026-12-22T09:05:00.000Z");
  expect(shiftDay("2026-12-31", 1)).toBe("2027-01-01");
  expect(shiftDay("2026-03-01", -1)).toBe("2026-02-28");
  expect(occurrenceLabel({ precision: "unknown", at: null, on: null, source: "explicit" }, "UTC")).toBe("Time unknown");
  expect(occurrenceLabel({ precision: "date_only", at: null, on: "2026-12-22", source: "explicit" }, "UTC")).toBe("Date only · 2026-12-22");
  expect(occurrenceLabel({ precision: "exact" }, "UTC")).toBe("now");
  expect(describeValues({ kind: "bottle", amount_ml: "120", foods: ["pear", "oats"] })).toBe("bottle · 120 ml · pear, oats");
});
it("makes unpredictable 32-character submission keys", () => {
  const keys = new Set(Array.from({ length: 20 }, submissionKey));
  expect(keys.size).toBe(20);
  expect([...keys].every(k => /^[a-f0-9]{32}$/.test(k))).toBe(true);
});

const REF = "a".repeat(64);
const item = { ref: REF, paragraph: 2, text: "08:30 bottle 120 ml", state: "new", review: null, blocked: false, requires: [], type: "feeding", values: { kind: "bottle", amount_ml: "120" }, date: "2026-03-14", readings: null, time: "08:30", possible_duplicate: null };
const preview = { journal_id: J, original_kept: false, counts: { new: 1, already_imported: 2, possible_duplicate: 0, review: 0, not_in_file: 1 }, items: [item] };
it("previews a note with the file as base64 in the body and validates the answer", async () => {
  const fetch = vi.fn().mockResolvedValue(reply(preview));
  vi.stubGlobal("fetch", fetch);
  const result = await previewImport(J, "UEsDBA==", "synthetic-csrf");
  expect(result.counts.already_imported).toBe(2);
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/care/import/preview");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ journal_id: J, content_base64: "UEsDBA==" });
});
it.each([{ original_kept: true }, { journal_id: E }, { counts: { new: -1, already_imported: 0, possible_duplicate: 0, review: 0, not_in_file: 0 } }, { items: [item, item] }, { items: [{ ...item, ref: "short" }] }, { items: [{ ...item, state: "other" }] }, { items: [{ ...item, requires: ["anything"] }] }, { items: [{ ...item, readings: { dmy: "x", mdy: "y" } }] }, { items: [{ ...item, possible_duplicate: { ...entry, journal_id: E } }] }])("rejects an invalid import preview %j", change => {
  expect(() => parseImportPreview({ ...preview, ...change }, J)).toThrow("Invalid journal");
});
it("accepts review items with readings and a duplicate candidate", () => {
  const review = { ...item, state: "review", review: "ambiguous_date", requires: ["reading"], date: null, readings: { dmy: "2026-06-05", mdy: "2026-05-06" } };
  const duplicate = { ...item, ref: "b".repeat(64), state: "possible_duplicate", possible_duplicate: entry };
  const parsed = parseImportPreview({ ...preview, items: [review, duplicate] }, J);
  expect(parsed.items[0].readings).toEqual({ dmy: "2026-06-05", mdy: "2026-05-06" });
  expect(parsed.items[1].possible_duplicate?.id).toBe(E);
});
it("confirms with choices and the same key, and reads saved, nothing-new and review answers", async () => {
  const fetch = vi.fn().mockResolvedValueOnce(reply({ ...saved, imported: 1, already_imported: 2 }, 201)).mockResolvedValueOnce(reply({ imported: 0, already_imported: 3, replayed: false, entries: [] })).mockResolvedValueOnce(reply({ code: "decision_required", items: [{ index: 0, ref: REF.slice(0, 32), code: "decision_required", candidate: entry }] }, 409));
  vi.stubGlobal("fetch", fetch);
  const choices = [{ ref: REF, reading: "dmy" as const }];
  expect(await confirmImport(J, "abcdefgh", "UEsDBA==", choices, "c")).toMatchObject({ kind: "saved", imported: 1, already_imported: 2 });
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ journal_id: J, submission_key: "abcdefgh", content_base64: "UEsDBA==", choices });
  expect(await confirmImport(J, "abcdefgi", "UEsDBA==", choices, "c")).toMatchObject({ kind: "saved", imported: 0, already_imported: 3, entries: [] });
  expect(await confirmImport(J, "abcdefgj", "UEsDBA==", choices, "c")).toMatchObject({ kind: "review", code: "decision_required" });
});
it("treats a replayed confirmation without counts as the entries it lists", () => {
  expect(parseImportDone(saved, J)).toMatchObject({ replayed: false, imported: 1, already_imported: 0 });
  expect(() => parseImportDone({ ...saved, imported: 3 }, J)).toThrow("Invalid journal");
});
it("gives a plain message for a refused file and never echoes server text", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Synthetic private upstream", code: "unsafe_document" }, 422)));
  const failure = await previewImport(J, "UEsDBA==", "c").catch(e => e);
  expect(failure).toBeInstanceOf(CareError);
  expect(importMessage(failure)).toBe("That file was refused for safety.");
  expect(importMessage(failure)).not.toContain("Synthetic private upstream");
  expect(importMessage(new CareError(500))).toBeNull();
});
it("reads a file as base64 and refuses an empty or oversize one before any request", async () => {
  expect(await readNote(new Blob([new Uint8Array([80, 75, 3, 4])]))).toBe("UEsDBA==");
  await expect(readNote(new Blob([]))).rejects.toBeInstanceOf(CareError);
  await expect(readNote({ size: MAX_NOTE_BYTES + 1 } as Blob)).rejects.toBeInstanceOf(CareError);
});
it("accepts a note of an actual size (over 200 KiB) up to the 512 KiB bound, and no further", async () => {
  expect(MAX_NOTE_BYTES).toBe(512 * 1024);
  const encoded = await readNote(new Blob([new Uint8Array(210 * 1024).fill(65)]));
  expect(encoded.length).toBe(Math.ceil((210 * 1024) / 3) * 4);
  expect(encoded.length + 600 * 100).toBeLessThan(MAX_REQUEST_CHARS);
  const biggest = await readNote(new Blob([new Uint8Array(MAX_NOTE_BYTES)]));
  expect(biggest.length).toBe(Math.ceil(MAX_NOTE_BYTES / 3) * 4);
  expect(biggest.length).toBeLessThan(MAX_REQUEST_CHARS);
  await expect(readNote({ size: MAX_NOTE_BYTES + 1 } as Blob)).rejects.toMatchObject({ status: 422, body: { code: "too_large" } });
  expect(MAX_REQUEST_CHARS).toBeLessThan(1024 * 1024);
});
it("shows the plain too-large message for a 413 from the proxy, with or without a body, on preview and confirm", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ status: 413, json: async () => { throw new Error("Request Entity Too Large"); } }));
  const preview413 = await previewImport(J, "UEsDBA==", "c").catch(e => e);
  expect(preview413).toBeInstanceOf(CareError);
  expect(preview413.status).toBe(413);
  expect(importMessage(preview413)).toContain("too large");
  const confirm413 = await confirmImport(J, "abcdefgh", "UEsDBA==", [{ ref: REF }], "c").catch(e => e);
  expect(confirm413).toBeInstanceOf(CareError);
  expect(importMessage(confirm413)).toContain("512 KB");
  expect(importMessage(new CareError(413, { detail: "Synthetic private upstream" }))).not.toContain("Synthetic");
  expect(importMessage(new CareError(500))).toBeNull();
});
it("turns an emptied field into an explicit clear, a filled missing field into a value, and leaves the rest", () => {
  const before = { kind: "bottle", amount_ml: "120" };
  expect(diffValues("feeding", before, { kind: "bottle", amount_ml: "", duration_min: "15" })).toEqual({ values: { duration_min: 15 }, clear: ["amount_ml"] });
  expect(diffValues("feeding", before, { kind: "bottle", amount_ml: "120", duration_min: "" })).toEqual({ values: {}, clear: [] });
  expect(diffValues("feeding", before, { kind: "", amount_ml: "120.5", duration_min: " " })).toEqual({ values: { amount_ml: 120.5 }, clear: ["kind"] });
  // A required value is never cleared by an empty field.
  expect(diffValues("observation", { text: "x" }, { text: "" })).toEqual({ values: {}, clear: [] });
  expect(Object.keys(correctable)).toHaveLength(13);
});
it("voids with a reason, keeps a revision conflict as the current entry and other errors as errors", async () => {
  const fetch = vi.fn().mockResolvedValue(reply({ entry_id: E, voided: true, revision: 2 }));
  vi.stubGlobal("fetch", fetch);
  expect(await voidEntry(J, E, 1, "typed by mistake", "c")).toEqual({ kind: "voided" });
  expect(fetch.mock.calls[0][0]).toBe(`/api/v1/care/entries/${E}/void`);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ journal_id: J, expected_revision: 1, reason: "typed by mistake" });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "revision_conflict", current: { ...entry, revision: 2 } }, 409)));
  expect(await voidEntry(J, E, 1, "r", "c")).toMatchObject({ kind: "conflict", current: { revision: 2 } });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ code: "entry_voided" }, 409)));
  await expect(voidEntry(J, E, 2, "r", "c")).rejects.toBeInstanceOf(CareError);
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ voided: false }, 200)));
  await expect(voidEntry(J, E, 1, "r", "c")).rejects.toBeInstanceOf(CareError);
});
it("reads voided entries on the timeline and the void in the history", async () => {
  const gone = { ...entry, voided: true, void_reason: "typed by mistake", revision: 2 };
  expect(parseTimeline({ ...timeline, entries: [], latest: null, voided: [gone] }, J).voided[0]).toMatchObject({ voided: true, void_reason: "typed by mistake" });
  expect(parseTimeline(timeline, J).voided).toEqual([]);
  expect(parseEntry(entry)).toMatchObject({ voided: false, void_reason: null });
  expect(() => parseEntry({ ...gone, void_reason: "x".repeat(201) })).toThrow("Invalid journal");
  const revision = { revision: 1, source: "typed_entry", actor: person, revised_at: NOW, occurrence: entry.occurrence, values: entry.values, note: null, voided: false, void_reason: null };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ entry_id: E, revisions: [revision, { ...revision, revision: 2, source: "typed_void", voided: true, void_reason: "typed by mistake" }] })));
  expect(await entryHistory(J, E, "c")).toMatchObject([{ voided: false }, { voided: true, void_reason: "typed by mistake" }]);
});

it("reads the last event of each type and a truncation flag per list, and refuses a response without them", () => {
  const read = parseTimeline({ ...timeline, latest_by_type: { feeding: entry }, truncated: { entries: true, date_only: false, uncertain: false, voided: false } }, J);
  expect(Object.keys(read.latest_by_type)).toEqual(["feeding"]);
  expect(read.truncated).toEqual({ entries: true, date_only: false, uncertain: false, voided: false });
  const { truncated, ...without } = timeline;
  expect(truncated.entries).toBe(false);
  expect(() => parseTimeline(without, J)).toThrow("Invalid journal");
  expect(() => parseTimeline({ ...timeline, truncated: { entries: "yes" } }, J)).toThrow("Invalid journal");
  expect(() => parseTimeline({ ...timeline, latest_by_type: { nap: entry } }, J)).toThrow("Invalid journal");
  expect(() => parseTimeline({ ...timeline, latest_by_type: { diaper: entry } }, J)).toThrow("Invalid journal");
});
it("shows an occurrence as a date and a time in the journal's zone", () => {
  expect(occurrenceFields({ precision: "exact", at: "2026-12-21T23:30:00Z", on: null, source: "explicit" }, "Europe/Paris")).toEqual({ date: "2026-12-22", time: "00:30" });
  expect(occurrenceFields({ precision: "date_only", at: null, on: "2026-12-20", source: "explicit" }, "UTC")).toEqual({ date: "2026-12-20", time: "" });
  expect(occurrenceFields({ precision: "unknown", at: null, on: null, source: "explicit" }, "UTC")).toEqual({ date: "", time: "" });
  expect(occurrenceFields({ precision: "exact" }, "UTC")).toEqual({ date: "", time: "" });
});
it("edits a day and a time: a time makes it exact, a day alone makes it date only, nothing means now or unknown", () => {
  const today = "2026-12-22";
  expect(editedOccurrence("exact", "2026-12-21", "21:00", "Europe/Paris", today)).toEqual({ precision: "exact", at: "2026-12-21T20:00:00.000Z" });
  expect(editedOccurrence("exact", "", "09:15", "UTC", today)).toEqual({ precision: "exact", at: "2026-12-22T09:15:00.000Z" });
  expect(editedOccurrence("exact", "2026-12-21", "", "UTC", today)).toEqual({ precision: "date_only", on: "2026-12-21" });
  expect(editedOccurrence("date_only", "2026-12-20", "07:30", "UTC", today)).toEqual({ precision: "exact", at: "2026-12-20T07:30:00.000Z" });
  expect(editedOccurrence("unknown", "2026-12-20", "", "UTC", today)).toEqual({ precision: "date_only", on: "2026-12-20" });
  expect(editedOccurrence("unknown", "", "", "UTC", today)).toEqual({ precision: "unknown" });
  expect(editedOccurrence("exact", "", "", "UTC", today)).toEqual({ precision: "exact" });
});

it("sets, keeps and clears a list typed with commas, and never drops one it did not touch (spec 134)", () => {
  const before = { kind: "solid", foods: ["pear", "oats"] };
  expect(diffValues("feeding", before, { kind: "solid", foods: "pear, oats" })).toEqual({ values: {}, clear: [] });
  expect(diffValues("feeding", before, { kind: "solid", foods: " pear ,, rice," })).toEqual({ values: { foods: ["pear", "rice"] }, clear: [] });
  expect(diffValues("feeding", before, { kind: "solid", foods: " , " })).toEqual({ values: {}, clear: ["foods"] });
  expect(diffValues("feeding", { kind: "solid" }, { kind: "solid", foods: "" })).toEqual({ values: {}, clear: [] });
});
const emptyFoods = { journal_id: J, today: "2026-12-22", total: 0, asked: [], due: [], paused: [], excluded: [], longest_ago: [], offered_once: [], symptom_noted: [], undated: [], truncated: false };
it("reads the food history and refuses another journal, impossible dates and unbounded lists", async () => {
  const food = { name: "pear", first_on: "2026-12-01", last_on: "2026-12-20", times: 3, decision: 0 };
  const good = { ...emptyFoods, total: 1, longest_ago: [food] };
  const shown: Partial<typeof good> = { ...good };
  delete shown.journal_id;
  expect(parseFoods(good, J)).toEqual(shown);
  for (const bad of [{ ...good, journal_id: E }, { ...good, longest_ago: Array(6).fill(food) }, { ...good, longest_ago: [{ ...food, first_on: "2026-12-21" }] }, { ...good, longest_ago: [{ ...food, times: 0 }] }, { ...good, longest_ago: [{ ...food, decision: undefined }] }, { ...good, undated: [1] }, { ...good, truncated: undefined }, { ...good, asked: undefined }]) expect(() => parseFoods(bad, J)).toThrow("Invalid journal response");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Access denied" }, 403)));
  await expect(loadFoods(J, "c")).rejects.toBeInstanceOf(CareError);
});
it("reads the food follow-ups and refuses an unknown due time, a question without its symptom and a held food without a decision", () => {
  const food = { name: "egg", first_on: "2026-12-18", last_on: "2026-12-18", times: 1, decision: 0 };
  const symptom = { entry_id: E, on: "2026-12-19", name: null };
  const held = { name: "kiwi", decision: 4, since: "2026-12-20" };
  const good = { ...emptyFoods, total: 3, asked: [{ ...food, symptom }], due: [{ ...food, due: "next_lunch" }], paused: [held], excluded: [held] };
  const shown: Partial<typeof good> = { ...good };
  delete shown.journal_id;
  expect(parseFoods(good, J)).toEqual(shown);
  for (const bad of [{ ...good, asked: [food] }, { ...good, asked: [{ ...food, symptom: { ...symptom, entry_id: "x" } }] }, { ...good, due: [{ ...food, due: "today" }] }, { ...good, paused: [{ ...held, decision: 0 }] }, { ...good, excluded: [{ ...held, since: "soon" }] }]) expect(() => parseFoods(bad, J)).toThrow("Invalid journal response");
});
it("sends a food decision with what the parent saw, and says when the food changed", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce(reply({ decision: 1, action: "paused", replayed: false }, 201)).mockResolvedValueOnce(reply({ detail: "", code: "food_changed" }, 409)).mockResolvedValueOnce(reply({ detail: "Access denied" }, 403));
  vi.stubGlobal("fetch", fetchMock);
  expect(await decideFood(J, { name: "egg", decision: 0, symptom: { entry_id: E } }, "paused", "c")).toBe("saved");
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ journal_id: J, food: "egg", action: "paused", expected_decision: 0, symptom_id: E });
  expect(await decideFood(J, { name: "egg", decision: 1 }, "resumed", "c")).toBe("changed");
  expect(JSON.parse(fetchMock.mock.calls[1][1].body).symptom_id).toBeNull();
  await expect(decideFood(J, { name: "egg", decision: 1 }, "resumed", "c")).rejects.toBeInstanceOf(CareError);
});
