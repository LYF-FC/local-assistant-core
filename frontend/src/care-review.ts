import type { Conflict, Entry, EntryType, OccurrenceInput, Proposal, Values } from "./care-api";

// Spec 121: the state of one proposed entry while the parent reviews it. Pure, so it can be tested without a browser.
export type Item = { proposal: Proposal; type: EntryType | null; occurrence: OccurrenceInput; values: Values; candidate: Entry | null; decision: "same" | "different" | null; resolutions: Record<string, "keep_existing" | "use_incoming">; conflicts: Conflict[]; resolved: boolean; whenOpen: boolean; left: boolean; notice: string };

export function toItem(proposal: Proposal): Item {
  return { proposal, type: proposal.type, occurrence: proposal.occurrence, values: { ...proposal.values }, candidate: proposal.possible_duplicate, decision: null, resolutions: {}, conflicts: [], resolved: proposal.status === "clear", whenOpen: proposal.when_question !== null, left: false, notice: "" };
}

/** An item can be saved only when its type is chosen, every question is answered and any duplicate is decided. */
export function ready(item: Item) {
  return !item.left && item.type !== null && item.resolved && !item.whenOpen && (item.candidate === null || (item.decision !== null && item.conflicts.every(c => item.decision !== "same" || item.resolutions[c.field] !== undefined)));
}

/** Choosing a type keeps the time the proposer read; a time that still needs an answer keeps the item not ready (D2). */
export function chooseType(item: Item, option: string): Partial<Item> {
  const type = option as EntryType;
  return { type, values: type === "observation" ? { text: item.proposal.source_text.slice(0, 500) } : {}, resolved: true };
}

/** Answering the time question sets the time and closes the question. */
export function answerWhen(_item: Item, occurrence: OccurrenceInput): Partial<Item> {
  return { occurrence, whenOpen: false, ...forgetDuplicate() };
}

/** A time typed by hand in the date and time fields is also an answer. */
export function editWhen(occurrence: OccurrenceInput): Partial<Item> {
  return { occurrence, whenOpen: false, ...forgetDuplicate() };
}

/** A new time can make the earlier duplicate question no longer apply, so it and every answer to it are dropped. The
 * server checks again on confirm and asks again if an entry is still close by. */
function forgetDuplicate(): Partial<Item> {
  return { candidate: null, decision: null, resolutions: {}, conflicts: [] };
}
