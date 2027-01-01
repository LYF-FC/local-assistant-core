import type { Session } from "./api";

// Spec 143: which local model reads the childcare journal. The list is what Ollama on the home computer holds now.
export type LocalModel = { name: string; digest: string; size: number; parameters: string; quantization: string; loaded: boolean; always_thinks: boolean };
export type Chosen = { name: string; digest: string };
export type State = "ready" | "none" | "changed" | "restored" | "off" | "slow" | "failed" | "busy";
export type ModelSettings = { state: State; models: LocalModel[]; selected: Chosen | null };
export type Trial = { name: string; digest: string; of: number; results: { text: string; right: boolean; seconds: number | null; reason: string | null }[] };
export class ModelError extends Error {
  constructor(public status: number, public code = "") {
    super(status === 409 ? (code === "changed" ? "That model was updated or removed. The list below is new: choose again." : code === "unknown" ? "Butler could not check whether the model was changed. Wait a minute, then reload the list to see which one is in use." : "The model was not changed. Try again.") : status === 401 ? "Your session has ended. Sign in again." : status === 403 ? "Only an administrator can change this." : "The settings are unavailable. Try again.");
  }
}
const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const name = (v: unknown): v is string => typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9_./-]{0,127}:[A-Za-z0-9_.-]{1,64}$/.test(v);
const digest = (v: unknown): v is string => typeof v === "string" && /^[a-f0-9]{64}$/.test(v);
const short = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;
function invalid(): never { throw new Error("Invalid model response"); }

export function parseSettings(v: unknown): ModelSettings {
  if (!object(v) || !["ready", "none", "changed", "restored", "off", "slow", "failed", "busy"].includes(v.state as string) || !Array.isArray(v.models) || v.models.length > 64) return invalid();
  const models = v.models.map((m): LocalModel => {
    if (!object(m) || !name(m.name) || !digest(m.digest) || !Number.isSafeInteger(m.size) || (m.size as number) <= 0 || !short(m.parameters, 32) || !short(m.quantization, 32) || typeof m.loaded !== "boolean" || typeof m.always_thinks !== "boolean") return invalid();
    return { name: m.name, digest: m.digest, size: m.size as number, parameters: m.parameters, quantization: m.quantization, loaded: m.loaded, always_thinks: m.always_thinks };
  });
  const s = v.selected;
  if (s !== null && (!object(s) || !name(s.name) || !digest(s.digest))) return invalid();
  return { state: v.state as State, models, selected: s === null ? null : { name: s.name as string, digest: s.digest as string } };
}
export function parseTrial(v: unknown, asked: Chosen): Trial {
  if (!object(v) || v.name !== asked.name || v.digest !== asked.digest || !Number.isSafeInteger(v.of) || !Array.isArray(v.results) || v.results.length > (v.of as number)) return invalid();
  return { ...asked, of: v.of as number, results: v.results.map(r => {
    if (!object(r) || !short(r.text, 200) || typeof r.right !== "boolean" || !(r.seconds === null || (typeof r.seconds === "number" && r.seconds >= 0)) || !(r.reason === null || short(r.reason, 16))) return invalid();
    return { text: r.text, right: r.right, seconds: r.seconds, reason: r.reason };
  }) };
}
/** "3 of 3 right, 2.1 s each". Only the sentences that were answered count for the time. */
export function trialText(t: Trial): string {
  const right = t.results.filter(r => r.right).length, times = t.results.flatMap(r => r.seconds === null ? [] : [r.seconds]);
  const slow = t.results.some(r => r.reason === "slow"), gone = t.results.some(r => r.reason === "changed");
  if (gone) return "This model was updated or removed. Reload the list.";
  const each = times.length ? `, about ${(times.reduce((a, b) => a + b, 0) / times.length).toFixed(1)} s each` : "";
  return `${right} of ${t.of} test sentences right${each}${slow ? ". It took too long and was stopped" : ""}.`;
}
export const gigabytes = (size: number) => `${(size / 1e9).toFixed(1)} GB`;
export const stateText: Record<State, string> = {
  ready: "", none: "No model is chosen: Butler's simple rules read what you write.",
  changed: "The chosen model was updated or removed, so the simple rules are used. Choose a model again.",
  restored: "The database was restored after this model was chosen, so the simple rules are used. Choose a model again.",
  off: "Local AI for the journal is switched off on this installation. The simple rules are used.",
  slow: "Ollama did not answer in time. Is it running on the home computer?", failed: "Ollama could not be reached. Is it running on the home computer?", busy: "Ollama is busy. Try again in a moment.",
};
async function request(session: Session, path: string, body: object, signal?: AbortSignal): Promise<unknown> {
  const r = await fetch(`/api/v1/childcare-model/${path}`, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin", ...body }) });
  const json: unknown = await r.json().catch(() => null);
  if (!r.ok) throw new ModelError(r.status, object(json) && typeof json.code === "string" ? json.code : "");
  return json;
}
export const readModels = async (session: Session, signal?: AbortSignal) => parseSettings(await request(session, "read", {}, signal));
export const chooseModel = async (session: Session, chosen: Chosen | null, signal?: AbortSignal) => parseSettings(await request(session, "select", { name: chosen?.name ?? null, digest: chosen?.digest ?? null }, signal));
export const tryModel = async (session: Session, chosen: Chosen, signal?: AbortSignal) => parseTrial(await request(session, "try", chosen, signal), chosen);
