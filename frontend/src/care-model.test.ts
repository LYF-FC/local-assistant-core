import { afterEach, expect, it, vi } from "vitest";
import { chooseModel, gigabytes, parseSettings, parseTrial, readModels, stateText, trialText, tryModel } from "./care-model-api";
import { draftEntries, parseProposals, parseReader, readerNote } from "./care-api";
import { chooseType, ready, toItem } from "./care-review";
import type { Session } from "./api";

const A = "a".repeat(64), J = "11111111-1111-4111-8111-111111111111";
const session = { csrfToken: "c" } as Session;
const model = { name: "qwen4:synthetic", digest: A, size: 22_400_000_000, parameters: "35B", quantization: "Q4_K_M", loaded: true, always_thinks: false };
const settings = { state: "ready", models: [model], selected: { name: model.name, digest: A } };
const reply = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
afterEach(() => vi.unstubAllGlobals());

it("shows any model the computer has, by the name Ollama gives it", () => {
  const added = { ...model, name: "someone/brand-new:12b", digest: "b".repeat(64) };
  expect(parseSettings({ ...settings, models: [added, model] }).models.map(m => m.name)).toEqual(["someone/brand-new:12b", "qwen4:synthetic"]);
  expect(gigabytes(model.size)).toBe("22.4 GB");
  expect(parseSettings({ state: "off", models: [], selected: null }).state).toBe("off");
  expect(stateText.changed).toContain("Choose a model again");
  expect(parseSettings({ ...settings, state: "restored" }).state).toBe("restored");
  expect(stateText.restored).toContain("Choose a model again");
});
it("refuses a response in another shape", () => {
  for (const bad of [null, { ...settings, state: "fine" }, { ...settings, models: [{ ...model, digest: "x" }] }, { ...settings, models: [{ ...model, name: "../x" }] }, { ...settings, models: [{ ...model, size: "1" }] }, { ...settings, selected: { name: model.name } }]) expect(() => parseSettings(bad)).toThrow("Invalid model");
  expect(() => parseTrial({ name: "other:1b", digest: A, of: 3, results: [] }, { name: model.name, digest: A })).toThrow("Invalid model");
});
it("chooses, goes back to the rules and explains a refusal", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => { sent.push([url, JSON.parse(String(init.body))]); return reply(200, settings); }));
  await readModels(session);
  await chooseModel(session, { name: model.name, digest: A });
  await chooseModel(session, null);
  expect(sent).toEqual([["/api/v1/childcare-model/read", { scope: "technical_admin" }], ["/api/v1/childcare-model/select", { scope: "technical_admin", name: model.name, digest: A }], ["/api/v1/childcare-model/select", { scope: "technical_admin", name: null, digest: null }]]);
  vi.stubGlobal("fetch", vi.fn(async () => reply(409, { code: "changed" })));
  await expect(chooseModel(session, { name: model.name, digest: A })).rejects.toThrow("updated or removed");
  vi.stubGlobal("fetch", vi.fn(async () => reply(409, { code: "unknown" })));
  await expect(chooseModel(session, null)).rejects.toThrow("could not check");
  vi.stubGlobal("fetch", vi.fn(async () => reply(403, {})));
  await expect(readModels(session)).rejects.toThrow("administrator");
});
it("says how a test went", async () => {
  const result = { name: model.name, digest: A, of: 3, results: [{ text: "one", right: true, seconds: 2, reason: null }, { text: "two", right: false, seconds: 3, reason: null }, { text: "three", right: false, seconds: null, reason: "slow" }] };
  vi.stubGlobal("fetch", vi.fn(async () => reply(200, result)));
  expect(trialText(await tryModel(session, { name: model.name, digest: A }))).toBe("1 of 3 test sentences right, about 2.5 s each. It took too long and was stopped.");
});
it("tells the parent what read the text", async () => {
  const reader = { mode: "model", model: model.name, reason: null, seconds: 2.4 };
  expect(readerNote(parseReader(reader))).toBe("Read by qwen4:synthetic in 2.4 s. Check it before saving.");
  expect(readerNote(parseReader({ mode: "rules", model: null, reason: "slow", seconds: null }))).toContain("took too long");
  expect(readerNote(parseReader({ mode: "rules", model: null, reason: "restored", seconds: null }))).toContain("restored");
  expect(readerNote(parseReader(null))).toBe("");
  expect(() => parseReader({ ...reader, mode: "cloud" })).toThrow("Invalid journal");
  let body: unknown;
  vi.stubGlobal("fetch", vi.fn(async (_: string, init: RequestInit) => { body = JSON.parse(String(init.body)); return reply(200, { journal_id: J, proposals: [], reader }); }));
  expect((await draftEntries(J, "milk", "en", "c", undefined, "rules")).reader?.model).toBe(model.name);
  expect(body).toMatchObject({ reader: "rules" });
});
it("keeps what was read when the parent settles the type", () => {
  const raw = { ref: "p1", source_text: "synthetic", type: null, occurrence: { precision: "exact" }, values: {}, note: null, status: "needs_decision", question: { kind: "choose_type", prompt: "?", options: ["medicine", "feeding", "observation"] }, when_question: null, followups: [], possible_duplicate: null, values_by_type: { feeding: { kind: "bottle", amount_ml: "120" } } };
  const item = toItem(parseProposals({ journal_id: J, proposals: [raw] }, J)[0]);
  expect(ready(item)).toBe(false);
  const chosen = { ...item, ...chooseType(item, "feeding") };
  expect(chosen.values).toEqual({ kind: "bottle", amount_ml: "120" });
  expect(ready(chosen)).toBe(true);
  expect(chooseType(item, "sleep").values).toEqual({});
  expect(chooseType(item, "observation").values).toEqual({ text: "synthetic" });
  expect(() => parseProposals({ journal_id: J, proposals: [{ ...raw, values_by_type: { surgery: {} } }] }, J)).toThrow("Invalid journal");
});
