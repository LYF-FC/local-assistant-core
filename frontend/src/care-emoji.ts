import { confirmEntries, correctEntry, submissionKey } from "./care-api";
import type { ConfirmItem, Timeline } from "./care-api";

// Spec 139: one emoji per day, kept as one dated entry that is corrected when the choice changes.
export const dayEmojis: [string, string][] = [["🙂", "good day"], ["🥳", "celebration"], ["❤️", "love"], ["👏", "milestone"], ["😴", "sleepy"], ["😢", "sad"], ["😭", "crying"], ["😡", "angry"], ["🤒", "fever"], ["🤧", "cold"], ["🤮", "vomiting"], ["🦷", "teething"], ["🚫💩", "no poo"]];

/** Save the day's emoji. The other parent may have chosen one since this screen was read: their entry is then corrected,
 * so the day keeps one emoji. Another dated mood is a different entry and stays as it is. */
export async function saveDayEmoji(timeline: Timeline, emoji: string, csrf: string): Promise<void> {
  const journal = timeline.journal.id;
  const correct = async (entry: string, revision: number) => {
    const first = await correctEntry(journal, entry, { expected_revision: revision, values: { day_emoji: emoji } }, csrf);
    if (first.kind === "saved" || first.current.values.day_emoji === emoji) return;
    const second = await correctEntry(journal, entry, { expected_revision: first.current.revision, values: { day_emoji: emoji } }, csrf);
    if (second.kind !== "saved") throw new Error("The day changed again");
  };
  if (timeline.day_emoji) {
    if (timeline.day_emoji.emoji !== emoji) await correct(timeline.day_emoji.entry_id, timeline.day_emoji.revision);
    return;
  }
  const item: ConfirmItem = { type: "mood", occurrence: { precision: "date_only", on: timeline.day }, values: { day_emoji: emoji } };
  const result = await confirmEntries(journal, submissionKey(), [item], csrf);
  if (result.kind === "saved") return;
  const found = result.items[0]?.candidate;
  if (!found) throw new Error("Unexpected answer");
  if (found.values.day_emoji !== undefined) { if (found.values.day_emoji !== emoji) await correct(found.id, found.revision); return; }
  const again = await confirmEntries(journal, submissionKey(), [{ ...item, duplicate_decision: { decision: "different", candidate_id: found.id, candidate_revision: found.revision } }], csrf);
  if (again.kind !== "saved") throw new Error("The day changed again");
}
