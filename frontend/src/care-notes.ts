import { CareError, careRequest } from "./care-api";

// Spec 148 step B: texts said to a phone that wait to be checked, and the key of each phone.
export type Note = { id: string; text: string; said_at: string; parent: string; phone: string };
export type PhoneKey = { id: string; label: string; parent: string; created_at: string };
export type Notes = { notes: Note[]; removed_unchecked: number; keys: PhoneKey[] };

const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;
const when = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const who = (v: unknown): string => object(v) && text(v.display_name, 128) ? v.display_name : "A parent";
function invalid(): never { throw new Error("Invalid journal response"); }

export function parseNotes(v: unknown, journal: string): Notes {
  if (!object(v) || v.journal_id !== journal || !Array.isArray(v.notes) || v.notes.length > 200 || !Array.isArray(v.keys) || v.keys.length > 20 || !Number.isSafeInteger(v.removed_unchecked)) invalid();
  return {
    notes: v.notes.map((n): Note => object(n) && text(n.id, 36) && text(n.text, 1000) && when(n.said_at) && text(n.phone, 40) ? { id: n.id, text: n.text, said_at: n.said_at, phone: n.phone, parent: who(n.parent) } : invalid()),
    removed_unchecked: v.removed_unchecked as number,
    keys: v.keys.map((k): PhoneKey => object(k) && text(k.id, 36) && text(k.label, 40) && when(k.created_at) ? { id: k.id, label: k.label, created_at: k.created_at, parent: who(k.parent) } : invalid()),
  };
}
/** `null` when this installation has it switched off. */
export async function loadNotes(journal: string, csrf: string, signal?: AbortSignal): Promise<Notes | null> {
  const { status, json } = await careRequest("/notes", { journal_id: journal }, csrf, signal);
  if (status === 404) return null;
  if (status !== 200) throw new CareError(status, json);
  return parseNotes(json, journal);
}
async function change(path: string, journal: string, body: object, csrf: string): Promise<Notes> {
  const { status, json } = await careRequest(path, { journal_id: journal, ...body }, csrf);
  if (status !== 200) throw new CareError(status, json);
  return parseNotes(json, journal);
}
export const closeNote = (journal: string, note: string, how: "saved" | "discarded", csrf: string) => change("/notes/close", journal, { note_id: note, how }, csrf);
export const endKey = (journal: string, key: string, csrf: string) => change("/notes/keys/end", journal, { key_id: key }, csrf);
/** The key is in this one answer. `null` when the journal has the most keys it can. */
export async function makeKey(journal: string, label: string, csrf: string): Promise<{ key: string; notes: Notes } | null> {
  const { status, json } = await careRequest("/notes/keys", { journal_id: journal, label }, csrf);
  if (status === 409) return null;
  if (status !== 201) throw new CareError(status, json);
  if (!object(json) || typeof json.key !== "string" || !/^bcap_[A-Za-z0-9_-]{43}$/.test(json.key)) invalid();
  return { key: json.key, notes: parseNotes(json, journal) };
}
