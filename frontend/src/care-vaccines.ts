import type { Proposal, Values } from "./care-api";

// Spec 138: the vaccine form becomes one item of the usual review, so nothing is saved unseen and a likely duplicate of the
// other parent's entry is asked about as always. Pure, so it can be tested without a browser.
export type VaccineForm = { status: "given" | "planned"; date: string; name: string; doctor: string; address: string; phone: string; lot: string };
export const emptyVaccine: VaccineForm = { status: "given", date: "", name: "", doctor: "", address: "", phone: "", lot: "" };

let added = 0;
/** The refs start after those of the text reader, which uses p1 to p20. */
export function vaccineProposal(form: VaccineForm): Proposal | null {
  const name = form.name.trim();
  if (!name || (form.status === "given" && !form.date)) return null;
  const values: Values = { name, status: form.status };
  for (const field of ["doctor", "address", "phone", "lot"] as const) if (form[field].trim()) values[field] = form[field].trim();
  added = (added % 70) + 1;
  return { ref: `p${29 + added}`, source_text: `Vaccine form: ${name}`.slice(0, 500), type: "vaccine", occurrence: form.date ? { precision: "date_only", on: form.date } : { precision: "unknown" }, values, note: null, status: "clear", question: null, when_question: null, followups: [], possible_duplicate: null };
}
