import type { Session } from "./api";

export const componentKeys = ["api", "database", "archive", "pdf_parser", "local_answers", "workers", "storage_capacity", "backup_restore", "certificates", "independent_observer", "remote_hardware"] as const;
export const softwareKeys = ["api_build", "python", "fastapi", "sqlalchemy", "psycopg", "pydantic"] as const;
const states = ["observed", "configured_unverified", "disabled", "unknown"] as const;
export const jobStates = ["queued", "running", "succeeded", "dead_letter", "other"] as const;
export type Snapshot = {
  schema_version: 1; scope: "technical_admin"; actor_id: string;
  checked_at: string; valid_until: string; window_start: string; window_end: string;
  components: { key: typeof componentKeys[number]; state: typeof states[number] }[];
  software: { key: typeof softwareKeys[number]; version: string | null; source: "declared_build" | "runtime_metadata"; assessment: "not_assessed" }[];
  activity: { state: "not_available" };
  jobs: { sampled: number; has_more: boolean; counts: { [K in typeof jobStates[number]]: number } };
};
export class OperationsError extends Error {
  constructor(public status: number) { super([401,403,404,410].includes(status) ? "Operations access is no longer available. Refresh your session." : "Operations observations unavailable. Reload explicitly; no system health is inferred."); }
}
function fail(): never { throw new Error("Invalid operations observations"); }
function obj(value: unknown): { [key: string]: unknown } { if (!value || typeof value !== "object" || Array.isArray(value)) return fail(); return value as { [key: string]: unknown }; }
function exact(value: { [key: string]: unknown }, keys: readonly string[]) { if (Object.keys(value).sort().join() !== [...keys].sort().join()) fail(); }
function choice<T extends string>(value: unknown, options: readonly T[]): T { if (typeof value !== "string" || !options.includes(value as T)) return fail(); return value as T; }
function stamp(value: unknown): string { if (typeof value !== "string" || value.length > 40 || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(value) || !Number.isFinite(Date.parse(value))) return fail(); return value; }
function count(value: unknown): number { if (typeof value !== "number" || !Number.isInteger(value) || value < 0 || value > 25) return fail(); return value; }
function more(value: unknown, length: number): boolean { if (typeof value !== "boolean" || (value && length !== 25)) return fail(); return value; }
function array(value: unknown, max: number): unknown[] { if (!Array.isArray(value) || value.length > max) return fail(); return value; }
export function parseSnapshot(value: unknown, session: Session): Snapshot {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "window_start", "window_end", "components", "software", "activity", "jobs"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until), window_start = stamp(v.window_start), window_end = stamp(v.window_end);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000 || Date.parse(window_end) !== checked || Date.parse(window_start) !== checked - 86400000) fail();
  const components = array(v.components, componentKeys.length).map((item, i) => {
    const r = obj(item); exact(r, ["key", "state"]);
    const key = choice(r.key, componentKeys), state = choice(r.state, states);
    if (key !== componentKeys[i]) fail();
    if (key === "api" || key === "database") { if (state !== "observed") fail(); }
    else if (key === "local_answers") { if (!["configured_unverified", "disabled"].includes(state)) fail(); }
    else if (key === "archive" || key === "pdf_parser") { if (!["configured_unverified", "unknown"].includes(state)) fail(); }
    else if (state !== "unknown") fail();
    return { key, state };
  });
  if (components.length !== componentKeys.length) fail();
  const software = array(v.software, softwareKeys.length).map((item, i) => {
    const r = obj(item); exact(r, ["key", "version", "source", "assessment"]);
    const key = choice(r.key, softwareKeys), source = choice(r.source, ["declared_build", "runtime_metadata"] as const);
    if (key !== softwareKeys[i] || source !== (key === "api_build" ? "declared_build" : "runtime_metadata") || r.assessment !== "not_assessed") fail();
    const version = r.version;
    if (version !== null && (typeof version !== "string" || !/^[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}$/.test(version))) fail();
    return { key, version: version as string | null, source, assessment: "not_assessed" as const };
  });
  if (software.length !== softwareKeys.length) fail();
  const activity = obj(v.activity); exact(activity, ["state"]);
  if (activity.state !== "not_available") fail();
  const jobs = obj(v.jobs); exact(jobs, ["sampled", "has_more", "counts"]);
  const sampled = count(jobs.sampled), rawCounts = obj(jobs.counts); exact(rawCounts, jobStates);
  const counts = Object.fromEntries(jobStates.map(key => [key, count(rawCounts[key])])) as Snapshot["jobs"]["counts"];
  if (Object.values(counts).reduce((a,b) => a+b, 0) !== sampled) fail();
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, window_start, window_end, components, software, activity: { state: "not_available" }, jobs: { sampled, has_more: more(jobs.has_more, sampled), counts } };
}
export async function readOperations(session: Session, signal: AbortSignal): Promise<Snapshot> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/read", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseSnapshot(await response.json(), session);
}

export const auditCategories = ["sign_in", "denied_access", "access_change", "recovery_admin", "other_admin", "operations_read", "other_security"] as const;
export const auditOutcomes = ["success", "denied", "other"] as const;
export const auditWindows = { "24h": 86400000, "7d": 604800000 } as const;
export const auditExcludes = ["content_domain_events", "overdue_jobs", "capacity", "per_event_detail"] as const;
export type AuditWindow = keyof typeof auditWindows;
export type AuditSummary = {
  schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string;
  window: AuditWindow; window_start: string; window_end: string;
  categories: ({ key: typeof auditCategories[number] } & { [K in typeof auditOutcomes[number]]: number })[];
  totals: { [K in typeof auditOutcomes[number]]: number };
  excludes: typeof auditExcludes;
};
function total(value: unknown): number { if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) return fail(); return value; }
export function parseAuditSummary(value: unknown, session: Session, expected: AuditWindow): AuditSummary {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "window", "window_start", "window_end", "categories", "totals", "excludes"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  const window = choice(v.window, Object.keys(auditWindows) as AuditWindow[]);
  if (window !== expected) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until), window_start = stamp(v.window_start), window_end = stamp(v.window_end);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000 || Date.parse(window_end) !== checked || Date.parse(window_start) !== checked - auditWindows[window]) fail();
  const rows = array(v.categories, auditCategories.length);
  if (rows.length !== auditCategories.length) fail();
  const categories = rows.map((item, i) => {
    const r = obj(item); exact(r, ["key", ...auditOutcomes]);
    if (choice(r.key, auditCategories) !== auditCategories[i]) fail();
    return { key: auditCategories[i], success: total(r.success), denied: total(r.denied), other: total(r.other) };
  });
  const sums = obj(v.totals); exact(sums, auditOutcomes);
  const totals = { success: total(sums.success), denied: total(sums.denied), other: total(sums.other) };
  for (const outcome of auditOutcomes) if (categories.reduce((a, c) => a + c[outcome], 0) !== totals[outcome]) fail();
  const excludes = array(v.excludes, auditExcludes.length);
  if (excludes.length !== auditExcludes.length || excludes.some((item, i) => item !== auditExcludes[i])) fail();
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, window, window_start, window_end, categories, totals, excludes: auditExcludes };
}
export async function readAuditSummary(session: Session, window: AuditWindow, signal: AbortSignal): Promise<AuditSummary> {
  if (!session.user.scopes.includes("technical_admin") || !Object.hasOwn(auditWindows, window)) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/audit-summary", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin", window }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseAuditSummary(await response.json(), session, window);
}

// Spec 073: queue-level overdue/stalled work states only. Never counts, ages, owners, scopes,
// ids, payloads, recipients, destinations, reasons or attempts; not a worker-health check.
export const workQueues = ["approved_jobs", "reminders", "notifications", "filing"] as const;
export const workStates = ["none_observed", "overdue", "stalled"] as const;
export const workNotObserved = ["calendar_sync", "routines", "work"] as const;
export const workExcludes = ["counts", "ages", "owners_and_scopes", "items", "worker_liveness", "capacity", "backups", "restore"] as const;
export type WorkState = typeof workStates[number];
export type WorkStatus = {
  schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string;
  queues: { key: typeof workQueues[number]; state: WorkState }[];
  not_observed: typeof workNotObserved; excludes: typeof workExcludes;
};
export function parseWorkStatus(value: unknown, session: Session): WorkStatus {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "queues", "not_observed", "excludes"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000) fail();
  const rows = array(v.queues, workQueues.length);
  if (rows.length !== workQueues.length) fail();
  const queues = rows.map((item, i) => {
    const r = obj(item); exact(r, ["key", "state"]);
    const key = choice(r.key, workQueues), state = choice(r.state, workStates);
    if (key !== workQueues[i] || (key === "reminders" && state === "stalled")) fail();
    return { key, state };
  });
  const unobserved = array(v.not_observed, workNotObserved.length), excludes = array(v.excludes, workExcludes.length);
  if (unobserved.length !== workNotObserved.length || unobserved.some((item, i) => item !== workNotObserved[i])) fail();
  if (excludes.length !== workExcludes.length || excludes.some((item, i) => item !== workExcludes[i])) fail();
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, queues, not_observed: workNotObserved, excludes: workExcludes };
}
export async function readWorkStatus(session: Session, signal: AbortSignal): Promise<WorkStatus> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/work-status", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseWorkStatus(await response.json(), session);
}

// Spec 084: categories from recorded backup/restore observations only. Never ids, times, paths,
// payloads or key material; not proof that a backup exists or can be restored.
export const backupAges = ["none_observed", "fresh", "stale"] as const;
export const restoreOutcomes = ["succeeded", "failed", "quarantined"] as const;
export const restoreAges = ["within_48h", "within_30d", "older"] as const;
export const recoveryNotObserved = ["nas_headroom", "certificate_validity", "remote_hardware", "independent_alerting"] as const;
export type RecoveryStatus = {
  schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string;
  backup_age: typeof backupAges[number];
  last_restore: { state: "none_observed"; outcome: null; age: null } | { state: "recorded"; outcome: typeof restoreOutcomes[number]; age: typeof restoreAges[number] };
  not_observed: typeof recoveryNotObserved;
};
export function parseRecoveryStatus(value: unknown, session: Session): RecoveryStatus {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "backup_age", "last_restore", "not_observed"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000) fail();
  const backup_age = choice(v.backup_age, backupAges);
  const r = obj(v.last_restore); exact(r, ["state", "outcome", "age"]);
  let last_restore: RecoveryStatus["last_restore"];
  if (r.state === "recorded") last_restore = { state: "recorded", outcome: choice(r.outcome, restoreOutcomes), age: choice(r.age, restoreAges) };
  else if (r.state === "none_observed" && r.outcome === null && r.age === null) last_restore = { state: "none_observed", outcome: null, age: null };
  else return fail();
  const unobserved = array(v.not_observed, recoveryNotObserved.length);
  if (unobserved.length !== recoveryNotObserved.length || unobserved.some((item, i) => item !== recoveryNotObserved[i])) fail();
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, backup_age, last_restore, not_observed: recoveryNotObserved };
}
export async function readRecoveryStatus(session: Session, signal: AbortSignal): Promise<RecoveryStatus> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/recovery-status", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseRecoveryStatus(await response.json(), session);
}

// Spec 095: latest recorded heartbeat per resident worker. A record shows a loop iteration, never
// that work succeeds; the bound is an engineering bound, not an alerting policy.
export const observedWorkers = ["routine_worker", "reminder_worker", "notification_worker", "filing_worker", "calendar_worker"] as const;
export const unobservedWorkers = ["worker", "work_capture_worker", "work_confirmation_worker", "work_notes_worker"] as const;
export const WORKER_ALIVE_SECONDS = 360;
export const WORKER_SKEW_SECONDS = 5;
export type WorkerRow = { key: typeof observedWorkers[number] } & (
  { state: "never_observed"; last_heartbeat_at: null; age_seconds: null }
  | { state: "alive"; last_heartbeat_at: string; age_seconds: number }
  | { state: "stale"; last_heartbeat_at: string; age_seconds: number | null });
export type WorkerStatus = {
  schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string;
  alive_within_seconds: typeof WORKER_ALIVE_SECONDS; clock_skew_seconds: typeof WORKER_SKEW_SECONDS;
  workers: WorkerRow[]; not_observed: typeof unobservedWorkers;
};
export function parseWorkerStatus(value: unknown, session: Session): WorkerStatus {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "alive_within_seconds", "clock_skew_seconds", "workers", "not_observed"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  if (v.alive_within_seconds !== WORKER_ALIVE_SECONDS || v.clock_skew_seconds !== WORKER_SKEW_SECONDS) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000) fail();
  const rows = array(v.workers, observedWorkers.length);
  if (rows.length !== observedWorkers.length) fail();
  const workers = rows.map((item, i): WorkerRow => {
    const r = obj(item); exact(r, ["key", "state", "last_heartbeat_at", "age_seconds"]);
    const key = choice(r.key, observedWorkers), state = choice(r.state, ["alive", "stale", "never_observed"] as const);
    if (key !== observedWorkers[i]) fail();
    if (state === "never_observed") {
      if (r.last_heartbeat_at !== null || r.age_seconds !== null) fail();
      return { key, state, last_heartbeat_at: null, age_seconds: null };
    }
    const last_heartbeat_at = stamp(r.last_heartbeat_at), age = r.age_seconds;
    if (age === null) {
      // Only a record ahead of the check time by more than the tolerance has no age.
      if (state !== "stale" || Date.parse(last_heartbeat_at) < checked + WORKER_SKEW_SECONDS * 1000) fail();
      return { key, state: "stale", last_heartbeat_at, age_seconds: null };
    }
    if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 0) return fail();
    // Both stamps are whole seconds, so the age must match their difference (0 up to the skew tolerance).
    if (Math.abs(Math.max(0, (checked - Date.parse(last_heartbeat_at)) / 1000) - age) > 1.5) fail();
    if (state === "alive") {
      if (age > WORKER_ALIVE_SECONDS) fail();
      return { key, state, last_heartbeat_at, age_seconds: age };
    }
    if (age < WORKER_ALIVE_SECONDS) fail();
    return { key, state, last_heartbeat_at, age_seconds: age };
  });
  const unobserved = array(v.not_observed, unobservedWorkers.length);
  if (unobserved.length !== unobservedWorkers.length || unobserved.some((item, i) => item !== unobservedWorkers[i])) fail();
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, alive_within_seconds: WORKER_ALIVE_SECONDS, clock_skew_seconds: WORKER_SKEW_SECONDS, workers, not_observed: unobservedWorkers };
}
export async function readWorkerStatus(session: Session, signal: AbortSignal): Promise<WorkerStatus> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/worker-status", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseWorkerStatus(await response.json(), session);
}
// Spec 096: latest recorded capacity sample per category. A record is a writer's statement, never a
// verified measurement; the bound is an engineering bound, not a capacity threshold.
export const capacityCategories = ["database_storage", "disk_headroom"] as const;
export const CAPACITY_FRESH_SECONDS = 86400;
export const CAPACITY_SKEW_SECONDS = 5;
export type CapacityRow = { key: typeof capacityCategories[number] } & (
  { state: "not_observed"; recorded_at: null; value_bytes: null; age_seconds: null }
  | { state: "observed"; recorded_at: string; value_bytes: number; age_seconds: number }
  | { state: "stale"; recorded_at: string; value_bytes: number; age_seconds: number | null });
export type CapacityStatus = {
  schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string;
  fresh_within_seconds: typeof CAPACITY_FRESH_SECONDS; clock_skew_seconds: typeof CAPACITY_SKEW_SECONDS;
  categories: CapacityRow[];
};
export function parseCapacityStatus(value: unknown, session: Session): CapacityStatus {
  const v = obj(value);
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "fresh_within_seconds", "clock_skew_seconds", "categories"]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  if (v.fresh_within_seconds !== CAPACITY_FRESH_SECONDS || v.clock_skew_seconds !== CAPACITY_SKEW_SECONDS) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000) fail();
  const rows = array(v.categories, capacityCategories.length);
  if (rows.length !== capacityCategories.length) fail();
  const categories = rows.map((item, i): CapacityRow => {
    const r = obj(item); exact(r, ["key", "state", "recorded_at", "value_bytes", "age_seconds"]);
    const key = choice(r.key, capacityCategories), state = choice(r.state, ["observed", "stale", "not_observed"] as const);
    if (key !== capacityCategories[i]) fail();
    if (state === "not_observed") {
      if (r.recorded_at !== null || r.value_bytes !== null || r.age_seconds !== null) fail();
      return { key, state, recorded_at: null, value_bytes: null, age_seconds: null };
    }
    const recorded_at = stamp(r.recorded_at), value_bytes = r.value_bytes, age = r.age_seconds;
    if (typeof value_bytes !== "number" || !Number.isSafeInteger(value_bytes) || value_bytes < 0) return fail();
    if (age === null) {
      // Only a record ahead of the check time by more than the tolerance has no age.
      if (state !== "stale" || Date.parse(recorded_at) < checked + CAPACITY_SKEW_SECONDS * 1000) fail();
      return { key, state: "stale", recorded_at, value_bytes, age_seconds: null };
    }
    if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 0) return fail();
    // Both stamps are whole seconds, so the age must match their difference (0 up to the skew tolerance).
    if (Math.abs(Math.max(0, (checked - Date.parse(recorded_at)) / 1000) - age) > 1.5) fail();
    if (state === "observed") {
      if (age > CAPACITY_FRESH_SECONDS) fail();
      return { key, state, recorded_at, value_bytes, age_seconds: age };
    }
    if (age < CAPACITY_FRESH_SECONDS) fail();
    return { key, state, recorded_at, value_bytes, age_seconds: age };
  });
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, fresh_within_seconds: CAPACITY_FRESH_SECONDS, clock_skew_seconds: CAPACITY_SKEW_SECONDS, categories };
}
export async function readCapacityStatus(session: Session, signal: AbortSignal): Promise<CapacityStatus> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch("/api/v1/operations/capacity-status", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return parseCapacityStatus(await response.json(), session);
}
// Spec 109: latest recorded certificate expiry and model availability statements. A record is a
// writer's statement, never an inspection of a certificate or a check of a model; the bounds are
// engineering bounds, not a renewal or availability policy.
export const certificateKeys = ["local_https", "remote_access"] as const;
export const modelKeys = ["local_answer_model", "embedding_model"] as const;
export const OBSERVATION_FRESH_SECONDS = 86400;
export const OBSERVATION_SKEW_SECONDS = 5;
export const CERTIFICATE_EXPIRING_SECONDS = 2592000;
export type ObservationState = "observed" | "stale" | "not_observed";
export type CertificateValidity = "valid" | "expiring" | "expired";
export type CertificateRow = { key: typeof certificateKeys[number]; state: ObservationState; recorded_at: string | null; expires_at: string | null; validity: CertificateValidity | null; age_seconds: number | null };
export type ModelRow = { key: typeof modelKeys[number]; state: ObservationState; recorded_at: string | null; availability: "available" | "unavailable" | null; age_seconds: number | null };
export type CertificateStatus = { schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string; fresh_within_seconds: 86400; clock_skew_seconds: 5; expiring_within_seconds: 2592000; certificates: CertificateRow[] };
export type ModelStatus = { schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string; fresh_within_seconds: 86400; clock_skew_seconds: 5; models: ModelRow[] };
// Shared envelope and per-row timing rules; returns the check time in milliseconds.
function recordedEnvelope(v: { [key: string]: unknown }, extra: readonly string[], session: Session) {
  exact(v, ["schema_version", "scope", "actor_id", "checked_at", "valid_until", "fresh_within_seconds", "clock_skew_seconds", ...extra]);
  if (v.schema_version !== 1 || v.scope !== "technical_admin" || v.actor_id !== session.user.id || !session.user.scopes.includes("technical_admin")) fail();
  if (v.fresh_within_seconds !== OBSERVATION_FRESH_SECONDS || v.clock_skew_seconds !== OBSERVATION_SKEW_SECONDS) fail();
  const checked_at = stamp(v.checked_at), valid_until = stamp(v.valid_until);
  const checked = Date.parse(checked_at), until = Date.parse(valid_until);
  if (checked > Date.now() + 5000 || until <= Date.now() || until !== checked + 60000) fail();
  return { checked_at, valid_until, checked };
}
function recordedTiming(r: { [key: string]: unknown }, state: ObservationState, checked: number): { recorded_at: string | null; age_seconds: number | null } {
  if (state === "not_observed") {
    if (r.recorded_at !== null || r.age_seconds !== null) fail();
    return { recorded_at: null, age_seconds: null };
  }
  const recorded_at = stamp(r.recorded_at), age = r.age_seconds;
  if (age === null) {
    // Only a record ahead of the check time by more than the tolerance has no age.
    if (state !== "stale" || Date.parse(recorded_at) < checked + OBSERVATION_SKEW_SECONDS * 1000) fail();
    return { recorded_at, age_seconds: null };
  }
  if (typeof age !== "number" || !Number.isSafeInteger(age) || age < 0) return fail();
  if (Math.abs(Math.max(0, (checked - Date.parse(recorded_at)) / 1000) - age) > 1.5) fail();
  if (state === "observed" ? age > OBSERVATION_FRESH_SECONDS : age < OBSERVATION_FRESH_SECONDS) fail();
  return { recorded_at, age_seconds: age };
}
export function parseCertificateStatus(value: unknown, session: Session): CertificateStatus {
  const v = obj(value), { checked_at, valid_until, checked } = recordedEnvelope(v, ["expiring_within_seconds", "certificates"], session);
  if (v.expiring_within_seconds !== CERTIFICATE_EXPIRING_SECONDS) fail();
  const rows = array(v.certificates, certificateKeys.length);
  if (rows.length !== certificateKeys.length) fail();
  const certificates = rows.map((item, i): CertificateRow => {
    const r = obj(item); exact(r, ["key", "state", "recorded_at", "expires_at", "validity", "age_seconds"]);
    const key = choice(r.key, certificateKeys), state = choice(r.state, ["observed", "stale", "not_observed"] as const);
    if (key !== certificateKeys[i]) fail();
    const timing = recordedTiming(r, state, checked);
    if (state === "not_observed") {
      if (r.expires_at !== null || r.validity !== null) fail();
      return { key, state, ...timing, expires_at: null, validity: null };
    }
    const expires_at = stamp(r.expires_at), validity = choice(r.validity, ["valid", "expiring", "expired"] as const);
    // The server derived the validity from the expiry at the check time; it must agree.
    const ahead = Date.parse(expires_at) - checked;
    if (validity !== (ahead <= 0 ? "expired" : ahead <= CERTIFICATE_EXPIRING_SECONDS * 1000 ? "expiring" : "valid")) fail();
    return { key, state, ...timing, expires_at, validity };
  });
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, fresh_within_seconds: OBSERVATION_FRESH_SECONDS, clock_skew_seconds: OBSERVATION_SKEW_SECONDS, expiring_within_seconds: CERTIFICATE_EXPIRING_SECONDS, certificates };
}
export function parseModelStatus(value: unknown, session: Session): ModelStatus {
  const v = obj(value), { checked_at, valid_until, checked } = recordedEnvelope(v, ["models"], session);
  const rows = array(v.models, modelKeys.length);
  if (rows.length !== modelKeys.length) fail();
  const models = rows.map((item, i): ModelRow => {
    const r = obj(item); exact(r, ["key", "state", "recorded_at", "availability", "age_seconds"]);
    const key = choice(r.key, modelKeys), state = choice(r.state, ["observed", "stale", "not_observed"] as const);
    if (key !== modelKeys[i]) fail();
    const timing = recordedTiming(r, state, checked);
    if (state === "not_observed") {
      if (r.availability !== null) fail();
      return { key, state, ...timing, availability: null };
    }
    return { key, state, ...timing, availability: choice(r.availability, ["available", "unavailable"] as const) };
  });
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, fresh_within_seconds: OBSERVATION_FRESH_SECONDS, clock_skew_seconds: OBSERVATION_SKEW_SECONDS, models };
}
async function readRecorded(path: string, session: Session, signal: AbortSignal): Promise<unknown> {
  if (!session.user.scopes.includes("technical_admin")) throw new OperationsError(403);
  const response = await fetch(path, { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal, headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrfToken }, body: JSON.stringify({ scope: "technical_admin" }) });
  if (!response.ok) throw new OperationsError(response.status);
  return response.json();
}
export async function readCertificateStatus(session: Session, signal: AbortSignal): Promise<CertificateStatus> {
  return parseCertificateStatus(await readRecorded("/api/v1/operations/certificate-status", session, signal), session);
}
export async function readModelStatus(session: Session, signal: AbortSignal): Promise<ModelStatus> {
  return parseModelStatus(await readRecorded("/api/v1/operations/model-status", session, signal), session);
}
// Spec 110: latest recorded asset version statements beside owner-approved targets. A statement is
// a writer's claim and a target is whatever custody stored; the relation is information only and
// approves nothing. The bounds are the spec 109 engineering bounds, not a policy.
export const assetKeys = ["application_backend", "application_frontend", "database_engine", "local_answer_model"] as const;
export const assetStatuses = ["reported", "absent", "unreadable"] as const;
export const assetRelations = ["matches_target", "differs_from_target", "not_comparable"] as const;
export type AssetRow = { key: typeof assetKeys[number]; state: ObservationState; status: typeof assetStatuses[number] | null; observed_version: string | null; recorded_at: string | null; age_seconds: number | null; target_version: string | null; relation: typeof assetRelations[number] };
export type AssetVersionStatus = { schema_version: 1; scope: "technical_admin"; actor_id: string; checked_at: string; valid_until: string; fresh_within_seconds: 86400; clock_skew_seconds: 5; assets: AssetRow[] };
function assetVersion(value: unknown): string { if (typeof value !== "string" || !/^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$/.test(value)) return fail(); return value; }
export function parseAssetVersionStatus(value: unknown, session: Session): AssetVersionStatus {
  const v = obj(value), { checked_at, valid_until, checked } = recordedEnvelope(v, ["assets"], session);
  const rows = array(v.assets, assetKeys.length);
  if (rows.length !== assetKeys.length) fail();
  const assets = rows.map((item, i): AssetRow => {
    const r = obj(item); exact(r, ["key", "state", "status", "observed_version", "recorded_at", "age_seconds", "target_version", "relation"]);
    const key = choice(r.key, assetKeys), state = choice(r.state, ["observed", "stale", "not_observed"] as const), relation = choice(r.relation, assetRelations);
    if (key !== assetKeys[i]) fail();
    const target_version = r.target_version === null ? null : assetVersion(r.target_version);
    const timing = recordedTiming(r, state, checked);
    if (state === "not_observed") {
      if (r.status !== null || r.observed_version !== null || relation !== "not_comparable") fail();
      return { key, state, ...timing, status: null, observed_version: null, target_version, relation };
    }
    const status = choice(r.status, assetStatuses);
    // A version belongs to a reported statement only, and the relation must follow from the two versions.
    if ((status === "reported") !== (r.observed_version !== null)) fail();
    const observed_version = r.observed_version === null ? null : assetVersion(r.observed_version);
    const expected = status === "reported" && target_version !== null ? (observed_version === target_version ? "matches_target" : "differs_from_target") : "not_comparable";
    if (relation !== expected) fail();
    return { key, state, ...timing, status, observed_version, target_version, relation };
  });
  return { schema_version: 1, scope: "technical_admin", actor_id: session.user.id, checked_at, valid_until, fresh_within_seconds: OBSERVATION_FRESH_SECONDS, clock_skew_seconds: OBSERVATION_SKEW_SECONDS, assets };
}
export async function readAssetVersionStatus(session: Session, signal: AbortSignal): Promise<AssetVersionStatus> {
  return parseAssetVersionStatus(await readRecorded("/api/v1/operations/asset-version-status", session, signal), session);
}
