import { expect, it } from "vitest";
import { parseProposals } from "./care-api";
import type { Proposal } from "./care-api";
import { answerWhen, chooseType, editWhen, needsName, ready, toItem } from "./care-review";

const J = "11111111-1111-4111-8111-111111111111";
const AT = "2026-12-21T08:00:00Z";
const typeQuestion = { kind: "choose_type", prompt: "What should this be saved as?", options: ["observation", "medicine", "feeding"] };
const whenQuestion = { kind: "choose_occurrence", prompt: "Not understood: “soir”. When did this happen?", options: [{ label: "Now (entry time)", occurrence: { precision: "exact" } }, { label: "Time unknown", occurrence: { precision: "unknown" } }] };
const base = { ref: "p1", source_text: "synthetic forgotten dose", type: null, values: {}, note: null, status: "needs_decision", followups: [], possible_duplicate: null };
const parse = (change: Record<string, unknown>): Proposal => parseProposals({ journal_id: J, proposals: [{ ...base, ...change }] }, J)[0];

it("keeps a clearly read time when the type is chosen, and is ready at once", () => {
  const item = toItem(parse({ occurrence: { precision: "exact", at: AT }, question: typeQuestion, when_question: null }));
  expect(ready(item)).toBe(false);
  const chosen = { ...item, ...chooseType(item, "feeding") };
  expect(chosen.occurrence).toEqual({ precision: "exact", at: AT });
  expect(chosen.type).toBe("feeding");
  expect(ready(chosen)).toBe(true);
});

it("is not ready after the type is chosen while the time question is unanswered", () => {
  const item = toItem(parse({ occurrence: { precision: "date_only", on: "2026-12-21" }, question: typeQuestion, when_question: whenQuestion }));
  const chosen = { ...item, ...chooseType(item, "observation") };
  expect(chosen.resolved).toBe(true);
  expect(ready(chosen)).toBe(false);
  const answered = { ...chosen, ...answerWhen(chosen, { precision: "unknown" }) };
  expect(answered.occurrence).toEqual({ precision: "unknown" });
  expect(ready(answered)).toBe(true);
});

it("answering the time before the type still waits for the type", () => {
  const item = toItem(parse({ occurrence: { precision: "exact" }, question: typeQuestion, when_question: whenQuestion }));
  const answered = { ...item, ...answerWhen(item, { precision: "exact" }) };
  expect(ready(answered)).toBe(false);
  expect(ready({ ...answered, ...chooseType(answered, "feeding") })).toBe(true);
});

it("treats a time typed by hand as the answer", () => {
  const item = toItem(parse({ occurrence: { precision: "exact" }, question: typeQuestion, when_question: whenQuestion }));
  const chosen = { ...item, ...chooseType(item, "feeding") };
  expect(ready(chosen)).toBe(false);
  const edited = { ...chosen, ...editWhen({ precision: "exact", at: AT }) };
  expect(edited.occurrence).toEqual({ precision: "exact", at: AT });
  expect(ready(edited)).toBe(true);
});

it("a left-out item is never ready, and a clear typed item needs no question", () => {
  const typed = toItem(parse({ type: "diaper", status: "clear", occurrence: { precision: "exact" }, question: null, values: { kind: "wet" } }));
  expect(ready(typed)).toBe(true);
  expect(ready({ ...typed, left: true })).toBe(false);
});

const duplicate = { id: "22222222-2222-4222-8222-222222222222", journal_id: J, revision: 1, type: "diaper", values: { kind: "wet" }, occurrence: { precision: "exact", at: AT, on: null, source: "explicit" }, note: null, entered_at: AT, updated_at: AT, actor: null, contributors: [], voided: false, void_reason: null };

it("moving the date or time drops a duplicate question that no longer applies", () => {
  const item = toItem(parse({ type: "diaper", status: "clear", occurrence: { precision: "exact", at: AT }, question: null, values: { kind: "wet" }, possible_duplicate: duplicate }));
  expect(item.candidate).not.toBeNull();
  expect(ready(item)).toBe(false);
  const decided = { ...item, decision: "same" as const, resolutions: { occurrence: "use_incoming" as const }, conflicts: [{ field: "occurrence" } as never] };
  const moved = { ...decided, ...editWhen({ precision: "exact", at: "2026-12-10T08:15:00Z" }) };
  expect(moved.candidate).toBeNull();
  expect(moved.decision).toBeNull();
  expect(moved.resolutions).toEqual({});
  expect(moved.conflicts).toEqual([]);
  expect(ready(moved)).toBe(true);
  const answered = { ...item, ...answerWhen(item, { precision: "exact", at: "2026-12-10T08:15:00Z" }) };
  expect(answered.candidate).toBeNull();
  expect(ready(answered)).toBe(true);
});

it("accepts a proposal without a time question and rejects a malformed one", () => {
  expect(parse({ occurrence: { precision: "exact" }, question: typeQuestion }).when_question).toBeNull();
  expect(parse({ occurrence: { precision: "exact" }, question: typeQuestion, when_question: whenQuestion }).when_question?.kind).toBe("choose_occurrence");
  expect(() => parse({ occurrence: { precision: "exact" }, question: typeQuestion, when_question: typeQuestion })).toThrow("Invalid journal");
  expect(() => parse({ occurrence: { precision: "exact" }, question: typeQuestion, when_question: { kind: "choose_occurrence", prompt: "x", options: [{ label: "y", occurrence: { precision: "never" } }] } })).toThrow("Invalid journal");
});

it("a medicine waits for its name, or for the parent to say it is saved without one", () => {
  const read = toItem(parse({ type: "medicine", status: "needs_decision", occurrence: { precision: "exact", at: AT }, question: null, values: { kind: "medicine", amount: "5", unit: "ml" } }));
  expect(read.resolved).toBe(true);
  expect(needsName(read)).toBe(true);
  expect(ready(read)).toBe(false);
  expect(ready({ ...read, values: { ...read.values, name: "   " } })).toBe(false);
  expect(ready({ ...read, values: { ...read.values, name: "synthetic syrup" } })).toBe(true);
  expect(ready({ ...read, unnamed: true })).toBe(true);
});

it("a medicine chosen as the type waits for its name too, and changing the type forgets an earlier answer", () => {
  const item = toItem(parse({ occurrence: { precision: "exact", at: AT }, question: typeQuestion, when_question: null }));
  const chosen = { ...item, ...chooseType(item, "medicine") };
  expect(ready(chosen)).toBe(false);
  expect(ready({ ...chosen, unnamed: true })).toBe(true);
  expect(ready({ ...chosen, unnamed: true, ...chooseType(chosen, "medicine") })).toBe(false);
  expect(needsName({ ...chosen, ...chooseType(chosen, "observation") })).toBe(false);
});

it("a medicine read with its name needs nothing more", () => {
  const read = toItem(parse({ type: "medicine", status: "clear", occurrence: { precision: "exact", at: AT }, question: null, values: { kind: "medicine", name: "Doliprane" } }));
  expect(ready(read)).toBe(true);
});
