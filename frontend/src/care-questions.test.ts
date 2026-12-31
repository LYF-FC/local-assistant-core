import { expect, it } from "vitest";
import { handoverText, isQuestion, parseAnswer, parseDoctor, parseHandover } from "./care-questions";

const J = "11111111-1111-4111-8111-111111111111";
it("tells a question from an entry", () => {
  for (const q of ["When was the last nap", "quand était le dernier biberon", "¿ha comido pera?", "vitamin D today?", "Can I give another Doliprane", "combien de couches"]) expect(isQuestion(q)).toBe(true);
  for (const e of ["bottle 120 ml at 14:30", "wet diaper", "dodo à 13h", "hasn't slept", "whatever he ate", "quelques cuillères de riz", "comió pera"]) expect(isQuestion(e)).toBe(false);
});
it("accepts only the shapes the page can show", () => {
  const answer = { journal_id: J, understood: true, text: "180 ml today.", used: 1, entries: [], reader: null };
  expect(parseAnswer(answer, J).text).toBe("180 ml today.");
  expect(() => parseAnswer({ ...answer, journal_id: "x" }, J)).toThrow("Invalid journal");
  expect(() => parseAnswer({ ...answer, text: 3 }, J)).toThrow("Invalid journal");
  const handover = { journal_id: J, since: "2026-12-31T10:00:00Z", now: "2026-12-31T12:00:00Z", truncated: false, sections: [{ title: "Medicines", lines: ["None recorded since 11:00"] }, { title: "Sleep", lines: ["Nap until 14:20, 1 h 20"] }] };
  expect(handoverText(parseHandover(handover, J))).toBe("Medicines\n- None recorded since 11:00\n\nSleep\n- Nap until 14:20, 1 h 20");
  const section = { part: "sleep", title: "Sleep", columns: ["Date", "Night"], rows: [["2026-12-31", "10 h 20"]], missing: 0, days_without: ["2026-12-30"] };
  const doctor = { journal_id: J, from: "2026-12-30", to: "2026-12-31", timezone: "Europe/Paris", truncated: false, sections: [section] };
  expect(parseDoctor(doctor, J).sections[0].rows[0][1]).toBe("10 h 20");
  for (const bad of [{ ...section, rows: [["only one"]] }, { ...section, part: "money" }, { ...section, days_without: ["soon"] }]) expect(() => parseDoctor({ ...doctor, sections: [bad] }, J)).toThrow("Invalid journal");
});
