// Unified Home dashboard (spec 106): a read-and-link composition of existing protected reads for one granted
// scope. It adds no route, parser or write. It holds only the minimal fields it shows, in memory, for at most one
// view lifetime, and it can never decide, cancel, snooze, acknowledge, retry, file, send or complete anything.
import type { Session } from "./api";
import { AttentionError, listApprovals, listFiling, listNotifications, type ApprovalItem } from "./attention-api";
import { isDenial, VIEW_LIFETIME_MS } from "./attention-inbox";
import { CalendarError, getBriefing, type Briefing } from "./calendars-api";
import { displayTimezone, localDay, validSelection, type Destination, type Selection } from "./daily-overview";
import { OperationsError, readOperations, type Snapshot } from "./operations-api";
import { validQuery } from "./record-search";
import { listReminders, ReminderError, type Reminder } from "./reminders-api";
import { taskScopes, type Task, type TaskScope } from "./tasks-api";

export const PREVIEW = 5;
export type Widget<T> = { state: "available"; readAt: string; data: T } | { state: "unavailable" };
export type Counted = { shown: number; more: boolean };
export type ActiveReminder = { reminder: Reminder; task: Task };
export type ReminderView = { examined: number; enabled: boolean; more: boolean; active: ActiveReminder[] };
export type ApprovalView = { items: ApprovalItem[]; more: boolean };
export const FAILURE_KEYS = ["filing_failed", "filing_unknown", "notifications_failed", "notifications_unknown"] as const;
export type FailureKey = (typeof FAILURE_KEYS)[number];
export const FAILURE_LABEL: Record<FailureKey, string> = {
  filing_failed: "Filing failed", filing_unknown: "Filing outcome not confirmed",
  notifications_failed: "Reminder notification delivery failed", notifications_unknown: "Reminder notification delivery not confirmed",
};
export type Infra = Widget<Snapshot> | { state: "not_granted" };
export type Home = {
  scope: TaskScope | null; day: string; timezone: string; startedAt: number; expiresAt: number;
  agenda: Widget<Briefing>; approvals: Widget<ApprovalView>; reminders: Widget<ReminderView>;
  failures: Record<FailureKey, Widget<Counted>>; infra: Infra;
};
// Where a widget link goes; RecordsWorkspace maps it onto the existing view handlers.
export type HomeTarget = { type: "destination"; destination: Destination } | { type: "view"; view: "approvals" | "inbox" | "operations" };
export class HomeDenied extends Error {
  constructor(public status: number) { super("Home access is no longer available. Refresh your session before retrying."); }
}
export const IDLE_NOTE = "Not read yet. Press Refresh Home; nothing is read until you do.";
export const EXPIRED_NOTE = "This view expired. Refresh Home to check current records.";

function statusOf(error: unknown): number | null {
  return error instanceof AttentionError || error instanceof CalendarError || error instanceof ReminderError || error instanceof OperationsError ? error.status : null;
}
// One source settles on its own. An authority denial anywhere discards the whole view; any other failure
// (transport, 5xx, a payload the strict parser refuses) makes only that source unavailable, never empty.
async function settle<T>(read: () => Promise<{ readAt: string; data: T }>, signal: AbortSignal): Promise<Widget<T>> {
  try { return { state: "available", ...(await read()) }; } catch (error) {
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    const status = statusOf(error);
    if (isDenial(status)) throw new HomeDenied(status!);
    return { state: "unavailable" };
  }
}

export function hasInfrastructure(session: Session): boolean { return session.user.scopes.includes("technical_admin"); }
export function recordScopes(session: Session): TaskScope[] { return session.user.scopes.filter((scope): scope is TaskScope => Object.hasOwn(taskScopes, scope)); }
export function canSearch(session: Session): boolean { return recordScopes(session).length > 0; }

const readInfra = (session: Session, signal: AbortSignal) => async () => { const value = await readOperations(session, signal); return { readAt: value.checked_at, data: value }; };
const NONE = { state: "unavailable" } as const;
// `scope` is null only for a technical administrator who holds no record scope: then just the infrastructure read is made.
export async function loadHome(session: Session, scope: TaskScope | null, signal: AbortSignal, now = () => Date.now(), selection: Pick<Selection, "day" | "timezone"> = { day: localDay(), timezone: displayTimezone() }): Promise<Home> {
  if (scope === null ? !hasInfrastructure(session) : !Object.hasOwn(taskScopes, scope) || !session.user.scopes.includes(scope)) throw new HomeDenied(403);
  if (scope !== null && !validSelection({ scope, ...selection })) throw new Error("Choose a valid day and IANA timezone.");
  if (scope === null) {
    const startedAt = now(), infra = await settle<Snapshot>(readInfra(session, signal), signal);
    if (signal.aborted) throw new DOMException("Aborted", "AbortError");
    const home = { scope, ...selection, startedAt, expiresAt: 0, agenda: NONE, approvals: NONE, reminders: NONE, failures: Object.fromEntries(FAILURE_KEYS.map(key => [key, NONE])) as Home["failures"], infra };
    return { ...home, expiresAt: deadline(home) };
  }
  const startedAt = now(), csrf = session.csrfToken;
  const page = <P extends { checked_at: string }>(read: Promise<P>) => read.then(value => ({ readAt: value.checked_at, value }));
  const [agenda, approvals, reminders, ...rest] = await Promise.all([
    settle<Briefing>(async () => {
      const value = await getBriefing(scope, selection.day, selection.timezone, csrf, signal, 1);
      // Same rule as the Daily overview: in a private scope every calendar, task and routine is the viewer's own.
      if (scope !== "household_shared" && (value.calendars.some(row => row.owner_id !== session.user.id) || value.tasks.some(row => row.owner_id !== session.user.id))) throw new Error("Invalid private briefing");
      if (value.routines?.some(row => row.owner_id !== session.user.id)) throw new Error("Invalid private briefing");
      return { readAt: value.checked_at, data: value };
    }, signal),
    settle<ApprovalView>(async () => { const { readAt, value } = await page(listApprovals(scope, session, signal)); return { readAt, data: { items: value.items, more: value.next_cursor !== null } }; }, signal),
    settle<ReminderView>(async () => {
      const { readAt, value } = await page(listReminders({ scope, state: "all", after: null }, session, signal));
      return { readAt, data: { examined: value.items.length, enabled: value.preferences.enabled, more: value.next_cursor !== null, active: value.items.filter(row => ["scheduled", "delivered"].includes(row.reminder.state)) } };
    }, signal),
    ...FAILURE_KEYS.map(key => settle<Counted>(async () => {
      const state = key.endsWith("failed") ? "failed" : "unknown";
      const value = await (key.startsWith("filing") ? listFiling(scope, state, session, signal) : listNotifications(scope, state, session, signal));
      return { readAt: value.checked_at, data: { shown: value.items.length, more: value.next_cursor !== null } };
    }, signal)),
    // The only infrastructure read. It is not made at all for a session without technical_admin.
    hasInfrastructure(session) ? settle<Snapshot>(readInfra(session, signal), signal) : Promise.resolve({ state: "not_granted" } as const),
  ]);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const failures = Object.fromEntries(FAILURE_KEYS.map((key, i) => [key, rest[i]])) as Home["failures"];
  const infra = rest[FAILURE_KEYS.length] as Infra;
  const home = { scope, day: selection.day, timezone: selection.timezone, startedAt, expiresAt: 0, agenda, approvals, reminders, failures, infra };
  return { ...home, expiresAt: deadline(home) };
}

// Never later than one view lifetime, the briefing's and snapshot's own validity, or the earliest pending approval's expiry.
export function deadline(home: Pick<Home, "startedAt" | "agenda" | "approvals" | "infra">): number {
  let end = home.startedAt + VIEW_LIFETIME_MS;
  if (home.agenda.state === "available") end = Math.min(end, Date.parse(home.agenda.data.valid_until));
  if (home.infra.state === "available") end = Math.min(end, Date.parse(home.infra.data.valid_until));
  if (home.approvals.state === "available") for (const row of home.approvals.data.items) end = Math.min(end, Date.parse(row.expires_at));
  return end;
}
export function expired(home: Pick<Home, "expiresAt">, now = Date.now()): boolean { return now >= home.expiresAt; }

export function failureText(widget: Widget<Counted>): string {
  if (widget.state === "unavailable") return "Unavailable. This is not an empty result.";
  const { shown, more } = widget.data;
  return `${shown} shown on the first page${more ? "; more exist, so this is not a complete count" : ""}. Read ${widget.readAt}.`;
}

// Hand-off to the existing Search records view: the query is validated here but never run or kept here.
export type SearchHandoff = { query: string; scope: TaskScope };
export function searchHandoff(session: Session, scope: TaskScope, query: string): SearchHandoff | null {
  if (!Object.hasOwn(taskScopes, scope) || !session.user.scopes.includes(scope) || !validQuery(query)) return null;
  return { query: query.trim(), scope };
}
