// Spec 120 (provisional number): isolated background OCR candidate. The client only asks; the server, the database seal and
// the OCR worker decide. Every response is checked against the document it was asked about.
import { DocumentError, request, type Document } from "./documents-api";

export type JobState = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type Outcome = "ready" | "no_text" | "encrypted" | "invalid" | "resource_limit";
export type OcrJob = {
  id: string; document_id: string; state: JobState; revision: number; attempts: number; max_attempts: number; retries: number; max_retries: number;
  reason: string | null; outcome: Outcome | null; pages: number | null; source_revision: number; result_revision: number | null;
  created_at: string; updated_at: string; next_attempt_at: string | null; finished_at: string | null; can_retry: boolean;
};
export type OcrStatus = { enabled: boolean; current_revision: number; limits: { pages: number; queue_depth: number; attempts: number; retries: number }; jobs: OcrJob[] };

const STATES = ["queued", "running", "succeeded", "failed", "cancelled"];
const OUTCOMES = ["ready", "no_text", "encrypted", "invalid", "resource_limit"];
const REASONS = ["worker_unavailable", "lease_expired", "owner_unavailable", "scope_unavailable", "source_changed", "quota", "version_limit"];
const object = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const uuid = (v: unknown): v is string => typeof v === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v);
const count = (v: unknown, min: number, max: number): v is number => Number.isSafeInteger(v) && (v as number) >= min && (v as number) <= max;
const when = (v: unknown): v is string => typeof v === "string" && Number.isFinite(Date.parse(v));
const maybe = (v: unknown): v is string | null => v === null || when(v);
function invalid(): never { throw new Error("Invalid background OCR response"); }

export function parseJob(v: unknown, doc: Document): OcrJob {
  if (!object(v) || !uuid(v.id) || v.document_id !== doc.id || !STATES.includes(v.state as string) || !count(v.revision, 1, 1000)
    || !count(v.attempts, 0, 3) || !count(v.max_attempts, 1, 3) || !count(v.retries, 0, 3) || !count(v.max_retries, 0, 3)
    || !(v.reason === null || REASONS.includes(v.reason as string)) || !(v.outcome === null || OUTCOMES.includes(v.outcome as string))
    || !(v.pages === null || count(v.pages, 0, 12)) || !count(v.source_revision, 1, 1_000_000)
    || !(v.result_revision === null || count(v.result_revision, 2, 1_000_000)) || !when(v.created_at) || !when(v.updated_at)
    || !maybe(v.next_attempt_at) || !maybe(v.finished_at) || typeof v.can_retry !== "boolean") invalid();
  const job = v as unknown as OcrJob;
  // A finished job carries exactly what its state says; a running or queued one carries no result.
  const done = job.state === "succeeded";
  if (done !== (job.outcome !== null) || done !== (job.result_revision !== null) || done !== (job.pages !== null)
    || (job.state === "failed" || job.state === "cancelled") !== (job.reason !== null)
    || (job.can_retry && job.state !== "failed")) invalid();
  return job;
}

export function parseStatus(v: unknown, doc: Document): OcrStatus {
  if (!object(v) || v.schema_version !== 1 || typeof v.enabled !== "boolean" || v.document_id !== doc.id || !count(v.current_revision, 1, 1_000_000)
    || !object(v.limits) || !count(v.limits.pages, 1, 12) || !count(v.limits.queue_depth, 1, 100) || !count(v.limits.attempts, 1, 3)
    || !count(v.limits.retries, 0, 3) || !Array.isArray(v.jobs) || v.jobs.length > 5 || (!v.enabled && v.jobs.length > 0)) invalid();
  const jobs = v.jobs.map(x => parseJob(x, doc));
  if (jobs.filter(j => j.state === "queued" || j.state === "running").length > 1) invalid();
  return { enabled: v.enabled, current_revision: v.current_revision as number, limits: v.limits as OcrStatus["limits"], jobs };
}

export async function status(doc: Document, csrf: string, signal: AbortSignal): Promise<OcrStatus> {
  return parseStatus(await request(`/${doc.id}/ocr-jobs/status`, { scope: doc.scope }, csrf, signal), doc);
}
export async function queue(doc: Document, csrf: string, signal: AbortSignal): Promise<OcrJob> {
  const job = parseJob(await request(`/${doc.id}/ocr-jobs`, { scope: doc.scope, expected_revision: doc.revision }, csrf, signal), doc);
  if (job.source_revision !== doc.revision) invalid();
  return job;
}
export async function retry(doc: Document, job: OcrJob, csrf: string, signal: AbortSignal): Promise<OcrJob> {
  const next = parseJob(await request(`/${doc.id}/ocr-jobs/retry`, { scope: doc.scope, job_id: job.id, expected_job_revision: job.revision }, csrf, signal), doc);
  if (next.id !== job.id || next.state !== "queued" || next.retries !== job.retries + 1) invalid();
  return next;
}

export function describeJob(job: OcrJob): string {
  const of = `attempt ${Math.max(job.attempts, 1)} of ${job.max_attempts}`;
  switch (job.state) {
    case "queued": return job.attempts ? `Queued again after an unavailable PDF reader (${job.attempts} of ${job.max_attempts} tries used).` : "Queued. Waiting for the OCR worker.";
    case "running": return `Running (${of}).`;
    case "succeeded":
      switch (job.outcome) {
        case "ready": return `Done: ${job.pages} page${job.pages === 1 ? "" : "s"} recognized. Saved as a new unreviewed version. OCR is uncertain: compare every name, number and date with the original.`;
        case "no_text": return "Done: no text was found. Saved as a new unreviewed version.";
        case "encrypted": return "Done: this PDF is copy-protected, so nothing was read. Saved as a new unreviewed version.";
        case "resource_limit": return "Done: the document is over the page or size limit, or could not be read within bounds. Nothing was truncated and no text was saved.";
        default: return "Done: the PDF could not be read. Saved as a new unreviewed version.";
      }
    case "failed": return job.reason === "lease_expired"
      ? `Failed: the worker stopped ${job.max_attempts} times. Nothing was saved.`
      : `Failed: the PDF reader was unavailable ${job.max_attempts} times. Nothing was saved.`;
    default: return job.reason === "source_changed"
      ? "Cancelled: the document changed before a result could be saved. Nothing was saved. Start it again for the new version."
      : `Cancelled (${(job.reason ?? "unknown").replaceAll("_", " ")}). Nothing was saved.`;
  }
}
export { DocumentError };
