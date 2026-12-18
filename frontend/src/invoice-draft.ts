// Spec 081/082 one-screen invoice prototype: draft suggestions and the destination shown before saving.
// The default sample drafter uses no model: it replays the labelled candidates after a delay so that late, stale,
// withdrawn and invalid drafts can be exercised. The opt-in local provider asks Butler's own draft endpoint. A draft
// is data: it never writes a decision, a consent, a plan, a destination or a filing.
import type { Document } from "./documents-api";
import { draft, fields, type Data, type Decisions, type DraftReply, type FieldName } from "./invoices-api";

export type Suggestion = { value: string; line: number; quote: string };
export type Suggestions = Partial<Record<FieldName, Suggestion>>;
export type DraftRequest = { document_id: string; source_revision: number; source_sha256: string; review_revision: number; candidates: Data["candidates"] };
export type DraftProvider = (request: DraftRequest, signal: AbortSignal) => Promise<unknown>;
export type DraftSetup = { provider: DraftProvider; timeoutMs: number; local?: boolean };

/** The server's inference deadline when nothing is configured (spec 082), and its configurable bounds (spec 113). */
export const DEFAULT_SERVER_DEADLINE_SECONDS = 12;
export const MAX_SERVER_DEADLINE_SECONDS = 45;
/** Margin over the server deadline for its authority transactions and the reads around the call. */
export const CLIENT_MARGIN_SECONDS = 8;
/**
 * The browser deadline for the opt-in local draft call: the server inference deadline plus a fixed margin, so the browser
 * never gives up before the server does. 20 seconds for the default 12, at most 53 for 45, inside the server's 60-second
 * preparation lifetime. `configured` is the build-time VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS, which the operator sets
 * to the same value as the server's BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS. Anything but whole seconds from 12 to 45
 * (including blank) keeps the default, so a bad value never lengthens the wait.
 */
export function localDraftDeadlineMs(configured?: string | number): number {
  const text = typeof configured === "number" ? String(configured) : (configured ?? "").trim();
  const seconds = /^\d{1,2}$/.test(text) ? Number(text) : DEFAULT_SERVER_DEADLINE_SECONDS;
  return (seconds >= DEFAULT_SERVER_DEADLINE_SECONDS && seconds <= MAX_SERVER_DEADLINE_SECONDS ? seconds : DEFAULT_SERVER_DEADLINE_SECONDS) * 1000 + CLIENT_MARGIN_SECONDS * 1000;
}

/** Opt-in. The server bounds inference at its configured deadline (12 to 45 seconds); this deadline also covers its authority transactions. */
export const localDraftSetup = (scope: Document["scope"], csrf: string, deadline: string | number | undefined = import.meta.env.VITE_BUTLER_INVOICE_DRAFT_DEADLINE_SECONDS): DraftSetup => ({
  local: true,
  timeoutMs: localDraftDeadlineMs(deadline),
  provider: (request, signal) => draft({ id: request.document_id, scope }, request.source_revision, request.review_revision, csrf, signal),
});
const withoutSuggestions: Partial<Record<DraftReply["status"], "abstained" | "disabled" | "nothing" | "model" | "invalid">> = { abstained: "abstained", disabled: "disabled", no_candidates: "nothing", unavailable: "model", invalid: "invalid" };
/** Why a local reply carries no suggestion, or null for a draft (the sample has no status). */
export const draftRefusal = (raw: unknown) => (obj(raw) && typeof raw.status === "string" ? withoutSuggestions[raw.status as DraftReply["status"]] ?? null : null);

export const sampleDraft: DraftProvider = (request, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(() => {
    const suggestions: Suggestions = {};
    for (const f of fields) {
      const c = request.candidates[f].find(x => x.value !== null);
      if (c) suggestions[f] = { value: c.value!, line: c.evidence.line, quote: c.evidence.quote };
    }
    resolve({ document_id: request.document_id, source_revision: request.source_revision, source_sha256: request.source_sha256, review_revision: request.review_revision, suggestions });
  }, 3000);
  signal.addEventListener("abort", () => { clearTimeout(timer); reject(new DOMException("Aborted", "AbortError")); }, { once: true });
});
export const sampleDraftSetup: DraftSetup = { provider: sampleDraft, timeoutMs: 10000 };

const obj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const shapes: Partial<Record<FieldName, RegExp>> = { issued_on: /^\d{4}-\d\d-\d\d$/, due_on: /^\d{4}-\d\d-\d\d$/, total: /^-?\d{1,12}\.\d\d$/, currency: /^(EUR|USD|GBP|CHF|CAD)$/ };
export class DraftRejected extends Error { constructor(public kind: "stale" | "invalid") { super(kind); } }
/**
 * The whole draft is refused if anything in it is for another source or review, or is not exactly one of the extracted
 * candidates of that same field: same value, line and quote. A real line proves nothing about another field or value.
 * This contract fits drafters that only point at extracted candidates (the replaying sample and the local selector).
 * A drafter that proposes anything else needs its own grounding rules and negative tests before it is used.
 */
export function parseDraft(raw: unknown, request: DraftRequest, current: { document: Document; reviewRevision: number | null }): Suggestions {
  if (!obj(raw) || !obj(raw.suggestions)) throw new DraftRejected("invalid");
  if (raw.document_id !== request.document_id || raw.source_revision !== request.source_revision || raw.source_sha256 !== request.source_sha256 || raw.review_revision !== request.review_revision
    || current.document.id !== request.document_id || current.document.revision !== request.source_revision || current.document.sha256 !== request.source_sha256 || current.reviewRevision !== request.review_revision) throw new DraftRejected("stale");
  const lines = current.document.content_text?.split("\n") ?? [];
  const out: Suggestions = {};
  for (const [name, s] of Object.entries(raw.suggestions)) {
    const f = name as FieldName;
    if (!fields.includes(f) || !obj(s) || typeof s.value !== "string" || !s.value.trim() || Array.from(s.value).length > 160 || (shapes[f] && !shapes[f]!.test(s.value))
      || !Number.isSafeInteger(s.line) || typeof s.quote !== "string" || !s.quote.trim() || lines[(s.line as number) - 1] !== s.quote
      || !request.candidates[f].some(c => c.issue === null && c.value === s.value && c.evidence.line === s.line && c.evidence.quote === s.quote)) throw new DraftRejected("invalid");
    out[f] = { value: s.value, line: s.line as number, quote: s.quote };
  }
  return out;
}

export type Destination = { folder: string; filename: string };
const reserved = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/;
function slug(value: string, limit: number): string | null {
  const result = value.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, limit).replace(/-+$/, "");
  return result && !reserved.test(result) ? result : null;
}
const extension = (doc: Document) => doc.filename?.toLowerCase().endsWith(".pdf") ? "pdf" : "txt";
/** Mirrors the server's suggested name (invoice_filing.propose); it is sent as the explicit plan, so what is shown is what is saved. */
export function proposeDestination(decided: Partial<Record<FieldName, { state: string; value: string | null } | null>>, doc: Document): Destination {
  const value = (f: FieldName) => decided[f]?.state === "confirmed" ? decided[f]!.value ?? "" : "";
  const issuer = slug(value("issuer"), 48), number = slug(value("invoice_number"), 32), date = value("issued_on");
  if (!issuer || !number || !/^\d{4}-\d\d-\d\d$/.test(date)) return { folder: "invoices/manual", filename: `${doc.id}.${extension(doc)}` };
  return { folder: `invoices/${date.slice(0, 4)}/${issuer}`, filename: `${date}_${issuer}_${number}_${doc.id}.${extension(doc)}` };
}
export function destinationProblem(d: Destination, doc: Document): string | null {
  const parts = d.folder.split("/");
  if (parts.length < 2 || parts.length > 3 || parts[0] !== "invoices" || parts.some(p => !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(p) || reserved.test(p))) return "The folder must be invoices/year/vendor or invoices/manual, in lowercase letters, digits, - or _.";
  if (!/^[a-z0-9][a-z0-9_.-]{0,159}$/.test(d.filename) || d.filename.includes("..") || reserved.test(d.filename.split(".")[0]) || !d.filename.endsWith("." + extension(doc))) return `The filename must be lowercase and end in .${extension(doc)}.`;
  return null;
}
/** Six explicit decisions, or null while any field is undecided or incomplete. */
export function completeDecisions(form: Record<FieldName, Decisions[FieldName] | null>): Decisions | null {
  for (const f of fields) {
    const d = form[f];
    if (!d || (d.state === "confirmed" && (!d.value?.trim() || (d.line === null && !d.note.trim())))) return null;
  }
  return form as Decisions;
}
