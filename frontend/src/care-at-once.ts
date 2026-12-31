import { submissionKey } from "./care-api";
import type { ConfirmItem, Entry, Proposal } from "./care-api";

// Spec 145: everyday entries saved without a tap, with Undo. Each parent decides for
// themselves on each phone: on a shared phone the choice of one never counts for the other.
const KEY = (user: string) => `butler-care-at-once:${user}`;
export function atOnceOn(user: string): boolean { try { return localStorage.getItem(KEY(user)) === "yes"; } catch { return false; } }
export function setAtOnce(user: string, on: boolean): void { try { if (on) localStorage.setItem(KEY(user), "yes"); else localStorage.removeItem(KEY(user)); } catch { /* It then lasts as long as this page. */ } }

// A save whose answer has not come yet. Only its key and its journal are kept, never what was written: with them a
// reloaded page can ask whether it was done.
const OPEN = (user: string) => `butler-care-open-save:${user}`;
export type OpenSave = { journal: string; key: string };
export function rememberOpen(user: string, open: OpenSave): void { try { localStorage.setItem(OPEN(user), JSON.stringify({ journal: open.journal, key: open.key })); } catch { /* A reload then cannot tell. */ } }
export function forgetOpen(user: string): void { try { localStorage.removeItem(OPEN(user)); } catch { /* Nothing was kept. */ } }
export function openSave(user: string): OpenSave | null {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(OPEN(user)) ?? "null");
    if (typeof v !== "object" || v === null) return null;
    const { journal, key } = v as Record<string, unknown>;
    return typeof journal === "string" && /^[0-9a-f-]{36}$/i.test(journal) && typeof key === "string" && /^[A-Za-z0-9_-]{8,64}$/.test(key) ? { journal, key } : null;
  } catch { return null; }
}

/** One attempt. It keeps its key, so that trying again after a lost answer can never save twice. */
export type Attempt = { key: string; items: ConfirmItem[]; proposals: Proposal[] };
export type SavedAtOnce = { entries: Entry[]; undone: string[] };

/** What may go at once, and what waits for the parent. The server decides both and checks again. */
export function split(proposals: Proposal[]): { attempt: Attempt | null; rest: Proposal[] } {
  const now = proposals.filter(p => p.at_once && p.type !== null && p.status === "clear" && p.question === null && p.when_question === null && p.possible_duplicate === null);
  if (!now.length) return { attempt: null, rest: proposals };
  return { attempt: { key: submissionKey(), items: now.map(p => ({ ref: p.ref, type: p.type!, occurrence: p.occurrence, values: p.values })), proposals: now }, rest: proposals.filter(p => !now.includes(p)) };
}
