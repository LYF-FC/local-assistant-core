import { submissionKey } from "./care-api";
import type { ConfirmItem, Entry, Proposal } from "./care-api";

// Spec 145: everyday entries saved without a tap, with Undo. The switch is one person's habit, so it stays on this phone.
const KEY = "butler-care-at-once";
export function atOnceOn(): boolean { try { return localStorage.getItem(KEY) === "yes"; } catch { return false; } }
export function setAtOnce(on: boolean): void { try { if (on) localStorage.setItem(KEY, "yes"); else localStorage.removeItem(KEY); } catch { /* It then lasts as long as this page. */ } }

/** One attempt. It keeps its key, so that trying again after a lost answer can never save twice. */
export type Attempt = { key: string; items: ConfirmItem[]; proposals: Proposal[] };
export type SavedAtOnce = { entries: Entry[]; undone: string[] };

/** What may go at once, and what waits for the parent. The server decides both and checks again. */
export function split(proposals: Proposal[]): { attempt: Attempt | null; rest: Proposal[] } {
  const now = proposals.filter(p => p.at_once && p.type !== null && p.status === "clear" && p.question === null && p.when_question === null && p.possible_duplicate === null);
  if (!now.length) return { attempt: null, rest: proposals };
  return { attempt: { key: submissionKey(), items: now.map(p => ({ ref: p.ref, type: p.type!, occurrence: p.occurrence, values: p.values })), proposals: now }, rest: proposals.filter(p => !now.includes(p)) };
}
