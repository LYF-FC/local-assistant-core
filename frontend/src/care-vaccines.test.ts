import { expect, it } from "vitest";
import { describeValues, parseVaccines } from "./care-api";
import { ready, toItem } from "./care-review";
import { emptyVaccine, vaccineProposal } from "./care-vaccines";

const J = "11111111-1111-4111-8111-111111111111";

it("turns the form into one reviewed item, without empty details", () => {
  const proposal = vaccineProposal({ ...emptyVaccine, date: "2026-02-05", name: " A ", doctor: "Dr Synthetic", lot: " " });
  expect(proposal).toMatchObject({ type: "vaccine", occurrence: { precision: "date_only", on: "2026-02-05" }, values: { name: "A", status: "given", doctor: "Dr Synthetic" } });
  expect(proposal && "lot" in proposal.values).toBe(false);
  expect(proposal && ready(toItem(proposal))).toBe(true);
});
it("needs a name, and a date only for a vaccine that was given", () => {
  expect(vaccineProposal({ ...emptyVaccine, name: "A" })).toBeNull();
  expect(vaccineProposal({ ...emptyVaccine, date: "2026-02-05" })).toBeNull();
  expect(vaccineProposal({ ...emptyVaccine, status: "planned", name: "A" })?.occurrence).toEqual({ precision: "unknown" });
});
it("gives refs that the text reader never uses and that do not repeat within a visit", () => {
  const refs = Array.from({ length: 70 }, () => vaccineProposal({ ...emptyVaccine, status: "planned", name: "A" })?.ref ?? "");
  expect(new Set(refs).size).toBe(70);
  expect(refs.every(ref => /^p\d{2}$/.test(ref) && Number(ref.slice(1)) > 20)).toBe(true);
});
it("keeps a doctor's address and phone out of the one-line form", () => {
  const values = { name: "A", status: "given", doctor: "Dr Synthetic", address: "1 Example Street", phone: "0100000000", lot: "SYN-1" };
  expect(describeValues(values)).toBe("A · Dr Synthetic · lot SYN-1");
  expect(describeValues(values, true)).toContain("1 Example Street");
  expect(describeValues({ name: "A", status: "planned" })).toBe("A · planned");
});
it("refuses a list that mixes given and planned", () => {
  const entry = { id: "22222222-2222-4222-8222-222222222222", journal_id: J, type: "vaccine", revision: 1, occurrence: { precision: "date_only", at: null, on: "2027-01-10", source: "explicit" }, values: { name: "A", status: "planned" }, note: null, entered_at: "2026-12-22T15:00:00Z", updated_at: "2026-12-22T15:00:00Z", actor: null, contributors: [] };
  const good = { journal_id: J, today: "2026-12-22", given: [], planned: [entry], truncated: false };
  expect(parseVaccines(good, J).planned).toHaveLength(1);
  expect(() => parseVaccines({ ...good, given: [entry], planned: [] }, J)).toThrow("Invalid journal response");
});
