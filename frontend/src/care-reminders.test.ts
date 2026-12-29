import { afterEach, expect, it, vi } from "vitest";
import { CareError, describeValues } from "./care-api";
import { changedSince, courseText, doseProposal, emptyPlan, instructionText, loadReminders, markReminder, nextText, parseReminders, planForm, savePlan, toContent, whenText } from "./care-reminders";
import type { Plan, PlanForm } from "./care-reminders";

const J = "11111111-1111-4111-8111-111111111111", P = "22222222-2222-4222-8222-222222222222", E = "33333333-3333-4333-8333-333333333333", U = "44444444-4444-4444-8444-444444444444";
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const person = { id: U, display_name: "Synthetic parent" };
const plan: Plan = { plan_id: P, revision: 2, active: true, content: { kind: "medicine", name: "synthetic-syrup", amount: "2.5", unit: "mL", when: "times", times: ["08:00", "20:00"], starts_on: "2026-12-01" }, written_by: person, written_at: "2026-12-01T08:00:00Z", checked: null, course: { state: "running" }, next: null, newer_weight: null };
const entry = { id: E, journal_id: J, type: "medicine", revision: 1, occurrence: { precision: "exact", at: "2026-12-22T07:05:00Z", on: null, source: "explicit" }, values: { kind: "medicine", name: "synthetic-syrup", plan: P, slot: "2026-12-22 08:00" }, note: null, entered_at: "2026-12-22T07:05:00Z", updated_at: "2026-12-22T07:05:00Z", actor: person, contributors: [person], voided: false, void_reason: null };
const good = { journal_id: J, today: "2026-12-22", now: "2026-12-22T15:00:00Z", plans: [plan], reminders: [{ plan_id: P, revision: 2, kind: "medicine", name: "synthetic-syrup", amount: "2.5", unit: "mL", day: "2026-12-22", slot: "08:00", status: "given", entry_ids: [E], cleared_by: null }], vaccines: [], unclear: [], entries: [entry] };
const form = (change: Partial<PlanForm> = {}): PlanForm => ({ ...emptyPlan("2026-12-22"), name: "synthetic-syrup", ...change });
afterEach(() => vi.unstubAllGlobals());

it("reads the reminders and refuses another journal, an unknown state and an entry that is not in the answer", async () => {
  expect(parseReminders(good, J).reminders[0].entry_ids).toEqual([E]);
  const [reminder] = good.reminders;
  for (const bad of [{ ...good, journal_id: E }, { ...good, reminders: [{ ...reminder, status: "missed" }] }, { ...good, entries: [] }, { ...good, reminders: [{ ...reminder, slot: "8h" }] }, { ...good, reminders: [{ ...reminder, unit: undefined }] }, { ...good, plans: [{ ...plan, next: { state: "waiting" } }] }, { ...good, unclear: [{ entry_id: E, choices: [] }] }]) expect(() => parseReminders(bad, J)).toThrow("Invalid journal response");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ detail: "Access denied" }, 403)));
  await expect(loadReminders(J, "c")).rejects.toBeInstanceOf(CareError);
});
it("sends what the parent saw, and says when something changed instead of saving over it", async () => {
  const fetchMock = vi.fn().mockResolvedValueOnce(reply({}, 201)).mockResolvedValueOnce(reply({ code: "plan_changed" }, 409)).mockResolvedValueOnce(reply({}, 422));
  vi.stubGlobal("fetch", fetchMock);
  expect(await markReminder(J, { subject: "plan", subject_id: P, day: "2026-12-22", slot: "08:00", revision: 2 }, "cleared", "c")).toBe("saved");
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ journal_id: J, subject: "plan", subject_id: P, day: "2026-12-22", slot: "08:00", action: "cleared", expected_revision: 2 });
  expect(await savePlan(J, plan, false, "c")).toBe("changed");
  await expect(savePlan(J, plan, false, "c")).rejects.toBeInstanceOf(CareError);
});
it("turns the form into a plan with nothing the parent did not enter", () => {
  expect(toContent(form({ times: ["20:00", "", "08:00", "08:00"] }))).toEqual({ content: { kind: "medicine", name: "synthetic-syrup", when: "times", times: ["08:00", "20:00"], starts_on: "2026-12-22" } });
  expect(toContent(form({ amount: "2,50", unit: " dose-poids ", when: "needed" }))).toEqual({ content: { kind: "medicine", name: "synthetic-syrup", amount: "2.5", unit: "dose-poids", when: "needed", starts_on: "2026-12-22" } });
  for (const bad of [{ name: " " }, { amount: "5" }, { unit: "ml" }, { amount: "0", unit: "ml" }, { times: [""] }, { ends_on: "2026-12-21" }, { source: "leaflet" as const }, { source: "leaflet" as const, hours: "0", checked: true }, { source: "leaflet" as const, most: "2.5", checked: true }]) expect(toContent(form(bad))).toHaveProperty("problem");
});
it("asks the parent to check a new or changed instruction, and not an unchanged one", () => {
  const entered = { source: "leaflet" as const, hours: "6", most: "4", weight: "8,0" };
  expect(toContent(form(entered))).toEqual({ problem: "Tick that you checked the instruction." });
  const saved = toContent(form({ ...entered, checked: true }));
  if (!("content" in saved)) throw new Error("not saved");
  expect(saved.content.instruction).toEqual({ source: "leaflet", min_interval_min: 360, max_per_day: 4, weight_kg: "8" });
  const again = planForm(saved.content);
  expect(toContent({ ...again, times: ["09:00"] }, saved.content)).toHaveProperty("content");
  expect(toContent({ ...again, hours: "4" }, saved.content)).toHaveProperty("problem");
  expect(toContent({ ...again, name: "synthetic-other" }, saved.content)).toHaveProperty("problem");
  expect(toContent({ ...again, amount: "5", unit: "ml" }, saved.content)).toHaveProperty("problem");
  expect(toContent({ ...again, kind: "vitamin" }, saved.content)).toHaveProperty("problem");
});
it("puts a planned dose in the usual review, linked to its reminder, and asks the time when the reminder is old", () => {
  const slot = { day: "2026-12-22", slot: "08:00", kind: "medicine" as const, name: "synthetic-syrup", amount: "2.5", unit: "mL" };
  const now = doseProposal(plan, slot, "2026-12-22T07:10:00Z", "Europe/Paris");
  expect(now).toMatchObject({ type: "medicine", status: "clear", question: null, note: null, occurrence: { precision: "exact" }, values: { kind: "medicine", name: "synthetic-syrup", amount: 2.5, unit: "ml", plan: P, slot: "2026-12-22 08:00" } });
  expect(now.ref).toMatch(/^p2[1-9]$/);
  const late = doseProposal(plan, slot, "2026-12-22T09:00:00Z", "Europe/Paris");
  expect(late.question).toMatchObject({ kind: "choose_occurrence", options: [{ occurrence: { at: "2026-12-22T07:00:00.000Z" } }, { label: "Just now" }] });
  const own = doseProposal({ ...plan, content: { ...plan.content, unit: "dose-poids 8 kg" } }, null, "2026-12-22T09:00:00Z", "Europe/Paris");
  expect(own.values).toEqual({ kind: "medicine", name: "synthetic-syrup", plan: P, slot: "extra" });
  expect(own.note).toBe("2.5 dose-poids 8 kg");
  // The plan changed after the reminder was due: the review starts from what it said then.
  const newer = { ...plan, content: { ...plan.content, name: "synthetic-drops", amount: "4", unit: "drops" } };
  expect(doseProposal(newer, slot, "2026-12-22T07:10:00Z", "Europe/Paris").values).toMatchObject({ name: "synthetic-syrup", amount: 2.5, unit: "ml" });
  expect(changedSince(newer, slot)).toBe(true);
  expect(changedSince(plan, slot)).toBe(false);
});
it("words what was entered and never says that a dose may be given", () => {
  const waiting = { state: "waiting" as const, at: "2026-12-22T17:30:00Z", last_at: "2026-12-22T11:30:00Z", last_name: "Doliprane" };
  expect(nextText(waiting, 360, "Europe/Paris", "2026-12-22")).toBe("Last dose: Doliprane at 12:30. Next possible from 18:30, by the instruction you entered.");
  expect(nextText({ ...waiting, at: "2026-12-22T23:30:00Z" }, 360, "Europe/Paris", "2026-12-22")).toContain("from 00:30 tomorrow");
  expect(nextText({ ...waiting, state: "over" }, 360, "Europe/Paris", "2026-12-22")).toContain("The 6 h you entered ended at 18:30.");
  expect(nextText({ state: "unclear", entry_ids: [E] }, 360, "Europe/Paris", "2026-12-22")).toContain("Check it first");
  expect([courseText({ state: "running", days_left: 0 }), courseText({ state: "running", days_left: 1 }), courseText({ state: "running" }), courseText({ state: "finished", days_left: null })]).toEqual(["last day", "1 day left", "no last day", "finished"]);
  expect(instructionText({ source: "leaflet", min_interval_min: 270, max_per_day: 4 })).toBe("at least 4.5 h between two doses · at most 4 in 24 h");
  expect(whenText(plan.content)).toBe("at 08:00, 20:00");
  expect(describeValues(entry.values)).toBe("medicine · synthetic-syrup");
});
