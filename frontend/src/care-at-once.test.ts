import { expect, it, vi } from "vitest";
import { atOnceOn, forgetOpen, openSave, rememberOpen, setAtOnce, split } from "./care-at-once";
import { parseHistory } from "./care-api";
import type { Proposal } from "./care-api";
import { clearSpoken, fit, onSpoken, readSpoken, spokenText, takeFromAddress } from "./spoken";

const base: Proposal = { ref: "p1", source_text: "synthetic", type: "diaper", occurrence: { precision: "exact" }, values: { kind: "wet" }, note: null, status: "clear", question: null, when_question: null, followups: [], possible_duplicate: null, at_once: true };
it("sends at once only what the server marked and nothing is open for", () => {
  const medicine: Proposal = { ...base, ref: "p2", type: "medicine", at_once: undefined };
  const asked: Proposal = { ...base, ref: "p3", status: "needs_decision", question: { kind: "choose_type", prompt: "?", options: [] } };
  const { attempt, rest } = split([base, medicine, asked]);
  expect(attempt?.items).toEqual([{ ref: "p1", type: "diaper", occurrence: { precision: "exact" }, values: { kind: "wet" } }]);
  expect(rest.map(p => p.ref)).toEqual(["p2", "p3"]);
  expect(split([medicine]).attempt).toBe(null);
});
it("reads what was said from the address once and leaves nothing there", () => {
  expect(readSpoken("#say=biberon%20180%20%C3%A0%209h30")).toBe("biberon 180 à 9h30");
  expect(readSpoken("#say=wet+diaper%0Anap")).toBe("wet diaper\nnap");
  expect(readSpoken("#other")).toBe("");
  expect(readSpoken("#say=%E0%A4%A")).toBe("");
  expect(fit(readSpoken(`#say=${"a".repeat(1000)}`))).toEqual({ text: "a".repeat(1000), cut: false });
  expect(fit(readSpoken(`#say=${"a".repeat(1001)}`))).toEqual({ text: "a".repeat(1000), cut: true });
  expect(fit(`${"a".repeat(999)}😀`).text).toBe("a".repeat(999));
  const calls: unknown[] = [];
  let told = 0;
  const stop = onSpoken(() => { told += 1; });
  takeFromAddress({ hash: "#say=wet%20diaper", pathname: "/", search: "" } as Location, { replaceState: (...x: unknown[]) => { calls.push(x); } } as unknown as History);
  expect(calls).toEqual([[null, "", "/"]]);
  expect(spokenText()).toBe("wet diaper");
  expect(told).toBe(1);
  stop();
  clearSpoken();
  expect(spokenText()).toBe("");
});
it("reads in the history that an entry was saved at once", () => {
  const revision = { revision: 1, source: "typed_confirm", actor: null, revised_at: "2026-12-31T10:00:00Z", occurrence: { precision: "exact", at: "2026-12-31T10:00:00Z", on: null, source: "entry_time" }, values: { kind: "wet" }, note: null, voided: false, void_reason: null, provenance: { kind: "saved_at_once" } };
  expect(parseHistory({ entry_id: "e", revisions: [revision] }, "e")[0].saved_at_once).toBe(true);
  expect(parseHistory({ entry_id: "e", revisions: [{ ...revision, provenance: null }] }, "e")[0].saved_at_once).toBe(false);
  expect(() => parseHistory({ entry_id: "e", revisions: [{ ...revision, provenance: { kind: "other" } }] }, "e")).toThrow("Invalid");
});
it("keeps the switch and an open save for each parent, and never what was written", () => {
  const kept = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, v); }, removeItem: (k: string) => { kept.delete(k); } });
  setAtOnce("one", true);
  expect([atOnceOn("one"), atOnceOn("other")]).toEqual([true, false]);
  const open = { journal: "11111111-1111-4111-8111-111111111111", key: "synthetic-key" };
  rememberOpen("one", { ...open, items: ["bottle"] } as typeof open);
  expect(openSave("one")).toEqual(open);
  expect(openSave("other")).toBe(null);
  expect([...kept.values()].join().includes("bottle")).toBe(false);
  kept.set("butler-care-open-save:one", "{broken");
  expect(openSave("one")).toBe(null);
  forgetOpen("one"); setAtOnce("one", false);
  expect(kept.size).toBe(0);
  vi.unstubAllGlobals();
});
