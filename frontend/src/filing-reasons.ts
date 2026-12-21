// Plain-language explanations of a synthetic filing's state and reason (spec 077).
// Honesty rules: waiting is not failed, unknown is not lost, a retry is never a blind second write, and a terminal
// failure after three attempts says so even when the destination was only unreachable. Text only: no server state changes.
const REASONS: Record<string, string> = {
  ambiguous_outcome: "The destination did not confirm whether the filing was written, or cannot be asked right now. Nothing was lost. Butler will ask the destination again (when it cannot be reached, about every 15 minutes) and will not write a second time blindly.",
  transient_error: "The destination could not be reached for this attempt. Butler will try again later, up to three attempts in total.",
  reconciled_absent: "The destination confirmed that nothing was written yet. Butler will try once more.",
  attempts_exhausted: "Three attempts did not succeed and nothing was filed. This request is final, even if the destination was only unreachable. This plan revision cannot be filed again as it is: once the destination is back, change and approve the plan (a new plan revision) to make a new request.",
  ownership_unproven: "Butler may have started writing this copy but cannot prove that its own copy is at the approved name: it may be missing, moved, replaced or unreadable (identical bytes alone are never accepted). Nothing was overwritten, nothing was adopted and nothing will be written again automatically. The filing stays unknown; a person must look at the pilot folder.",
  authority_expired: "This folder request was made under a write authorization that no longer holds, for example because the database was restored or folder writing was released again. Nothing was written for it and it never will be. Review the current document, then change and approve the plan (a new plan revision) to make a new request.",
  collision: "A different file already holds this destination path. Nothing was overwritten. Choose another destination in the plan and approve it (a new plan revision) to make a new request.",
  plan_changed: "The document or its approved plan changed after the request, so the request was cancelled and nothing was filed. Make a new request for the current plan revision.",
  source_changed: "The document changed or was forgotten, so the request was cancelled and nothing was filed.",
  cancelled_by_owner: "You cancelled this request before it started. Nothing was filed. Filing this document again needs a new plan revision.",
  owner_unavailable: "The owner account was unavailable, so the request was cancelled and nothing was filed.",
  scope_unavailable: "Access to this scope was removed, so the request was cancelled and nothing was filed.",
};
export type FilingLike = { state: string; reason: string | null; attempts: number; destination?: string };
export function filingExplanation(f: FilingLike): string {
  const known = f.reason ? REASONS[f.reason] : undefined;
  if (known) return known;
  switch (f.state) {
    case "pending": return f.attempts === 0 ? "Waiting for the filing worker to start this request. Nothing has been written yet." : "Waiting for the next attempt. Nothing is final yet.";
    case "unknown": return REASONS.ambiguous_outcome;
    case "filed": return f.destination === "local_folder" ? "Butler published one synthetic test PDF in the pilot folder and recorded it. Deleting or editing that copy later does not repeat the filing, and forgetting the document cannot recall the copy." : "The synthetic destination recorded this filing once.";
    case "failed": return "The filing failed and nothing was filed. Check the document and the plan; a new request needs a new plan revision.";
    case "cancelled": return "This request was cancelled and nothing was filed.";
    default: return "";
  }
}

// One receipt per filing (spec 081 invoice review): what happened, where the copy is, and the one safe next step.
// The two destinations never share a "where" or a next step: only the pilot folder ever holds a file.
export type FilingTarget = { folder: string; filename: string } | null; // null: an earlier or scrubbed plan
export type ReceiptText = { headline: string; where: string; next: string };
export const folderFiled = "Filed: one synthetic test PDF published in the pilot folder";
export const syntheticFiled = "Filed in the synthetic metadata destination";
export const folderPath = (target: { folder: string; filename: string }) => `Pilot folder / ${target.folder}/${target.filename}`;
const RENEW = "change and approve the filing plan (a new plan revision), then request again.";
const notFiledNext: Record<string, string> = {
  collision: `Choose another filename: ${RENEW}`,
  attempts_exhausted: `Once the destination is available again, ${RENEW}`,
  authority_expired: `Check the current document, then ${RENEW}`,
  source_changed: "Reload the document and review the current version before planning again.",
  plan_changed: "Check the current plan. A new request needs an approved plan revision that has not been requested.",
  owner_unavailable: "Ask the person who runs Butler about this account before planning again.",
  scope_unavailable: "Ask the person who runs Butler about access to this scope before planning again.",
};
export function filingReceipt(f: FilingLike, target: FilingTarget): ReceiptText {
  const folder = f.destination === "local_folder";
  const path = target ? (folder ? folderPath(target) : `${target.folder}/${target.filename}`) : "the destination of an earlier or removed plan (see invoice review history)";
  const label = folder ? "Pilot folder" : "Simulation";
  if (f.state === "filed") return folder
    ? { headline: folderFiled, where: `Copy: ${path}`, next: target ? `On the computer that holds the pilot folder, open it, then ${target.folder}, then ${target.filename}. Nothing else is needed; Butler cannot open the folder from this page.` : "Look for the copy in the pilot folder on its computer. Nothing else is needed." }
    : { headline: syntheticFiled, where: `Metadata record only, logical path ${path}. No file was written.`, next: "Nothing else is needed. There is no file to open." };
  if (f.state === "unknown") return folder
    ? { headline: f.reason === "ownership_unproven" ? "Pilot folder: Butler cannot prove the copy" : "Pilot folder: outcome not confirmed (Unknown)", where: `A copy may or may not be at ${path}`, next: f.reason === "ownership_unproven" ? "Ask the person who runs the pilot to look at the folder. Leave its files as they are." : "Wait, then use Refresh filing status. If the folder is disconnected, reconnect it. Do not copy, rename or request this file again meanwhile." }
    : { headline: "Simulation: outcome not confirmed (Unknown)", where: "This destination writes no file.", next: "Wait, then use Refresh filing status. Do not request it again meanwhile." };
  if (f.state === "pending") {
    const untouched = f.attempts === 0 || f.reason === "transient_error" || f.reason === "reconciled_absent";
    const where = !folder ? "This destination writes no file." : untouched ? `Nothing has been written yet. Requested copy: ${path}` : `A copy may be being written now at ${path}`;
    if (f.attempts === 0) return { headline: `${label}: waiting, not started`, where, next: folder ? "Wait, then use Refresh filing status. If it stays waiting, the folder worker, the pilot folder or the release of folder writing is unavailable: ask the person who runs the pilot. Cancelling now is safe." : "Wait, then use Refresh filing status. Cancelling now is safe." };
    return { headline: untouched ? `${label}: not filed yet, another attempt is scheduled` : `${label}: attempt in progress, not confirmed`, where, next: "Wait, then use Refresh filing status. Do not request it again meanwhile." };
  }
  const none = folder ? `Butler wrote no copy for this request. Requested name: ${path}` : "Nothing was recorded and no file was written.";
  if (f.reason === "collision") return folder
    ? { headline: "Not filed: another file already has this name", where: `The existing file at ${path} was left unchanged. Butler wrote no copy of this invoice.`, next: notFiledNext.collision }
    : { headline: "Simulation: not recorded, the path is already taken", where: "No file is involved.", next: notFiledNext.collision };
  return { headline: `${label}: ${f.state === "cancelled" ? "cancelled" : "failed"}, not filed`, where: none, next: (f.reason && notFiledNext[f.reason]) || `Check the document, then ${RENEW}` };
}
/** An open filing whose current status could not be read: nothing about "not yet written" may be claimed. */
export function unreadReceipt(f: FilingLike, target: FilingTarget): ReceiptText {
  const folder = f.destination === "local_folder";
  const path = target ? (folder ? folderPath(target) : `${target.folder}/${target.filename}`) : "the destination of an earlier or removed plan";
  return folder
    ? { headline: "Pilot folder: accepted request, current status not read", where: `A copy may already be, or may later be, at ${path}`, next: "Use Refresh filing status. Do not request it again meanwhile." }
    : { headline: "Simulation: accepted request, current status not read", where: "This destination writes no file.", next: "Use Refresh filing status. Do not request it again meanwhile." };
}
// A refused or unanswered request. Only a definite server refusal may say that nothing was requested.
export function requestRefusal(status: number | null, destination: "synthetic" | "local_folder"): string {
  const folder = destination === "local_folder";
  const nothing = folder ? "Nothing was requested or written." : "Nothing was requested.";
  if (status === 401 || status === 403 || status === 404) return `${nothing} Access to this document is no longer available. Reload the session or document.`;
  if (status === 409) return folder ? `${nothing} The source, review or plan changed, or another request already holds this folder and filename. Reload the document, check the plan, and choose another filename if this one is taken.` : `${nothing} The source, review or plan changed, or this path is already reserved. Reload the document and check the plan.`;
  if (status === 422) return folder ? `${nothing} The pilot folder refused it: folder writing may not be set up or released for this test project, or this PDF or filename is not allowed there. Ask the person who runs the pilot, or change the plan.` : `${nothing} The simulated destination refused it. Check the plan.`;
  if (status === 429) return `${nothing} Too many requests: wait, then try once.`;
  return "Butler could not confirm whether the request was recorded. Use Refresh filing status before anything else. Asking again for the same plan never starts a second filing.";
}

// Spec 119: wording for "File original" (a copy-restricted PDF filed unchanged). The honest limits: the file is copied
// byte for byte, nothing in it was read, its restrictions travel with it, and an ended request is never revived.
export const ORIGINAL_NOT_READ = "The file is copied exactly as uploaded. Butler does not read, extract, convert or change anything in it, and the copy keeps every restriction of the original.";
const ORIGINAL_REASONS: Record<string, string> = {
  collision: "A different file already holds this name, so nothing was written and nothing was overwritten. Nothing will be written for this request again.",
  attempts_exhausted: "Three attempts did not succeed and nothing was filed. This request is final.",
  authority_expired: "This request was made under a folder write authorization that no longer holds (for example after a restore or a new release of folder writing). Nothing was written and it never will be. A fresh request can be made while folder writing is released.",
  plan_changed: "The document changed after the request (a new version, or it is no longer a copy-restricted PDF), so the request was cancelled and nothing was filed.",
  source_changed: "The document changed or was forgotten, so the request was cancelled and nothing was filed.",
  cancelled_by_owner: "You cancelled this request before it started. Nothing was filed.",
  owner_unavailable: "The owner account was unavailable, so the request was cancelled and nothing was filed.",
  scope_unavailable: "Access to this scope was removed, so the request was cancelled and nothing was filed.",
  ownership_unproven: "Butler may have started writing this copy but cannot prove that its own copy is at the name: nothing was overwritten or adopted and nothing will be written again automatically. A person must look at the folder.",
};
export function originalReceipt(f: FilingLike, filename: string): ReceiptText {
  const name = folderPath({ folder: "invoices/originals", filename });
  switch (f.state) {
    case "filed": return { headline: "Filed: one unchanged copy of the original PDF is in the marked folder", where: `Copy: ${name}`, next: "Nothing else is needed. Butler cannot open the folder from this page; the copy is on the computer that holds it." };
    case "unknown": return { headline: "Outcome not confirmed (Unknown)", where: `A copy may or may not be at ${name}`, next: "Wait, then use Refresh filing status. Asking again only shows this request; Butler checks the folder first and never writes a second copy blindly." };
    case "pending": return f.attempts === 0
      ? { headline: "Waiting, not started", where: `Nothing has been written yet. Requested copy: ${name}`, next: "Wait, then use Refresh filing status. Cancelling now is safe." }
      : { headline: "Attempt in progress, not confirmed", where: `A copy may be being written now at ${name}`, next: "Wait, then use Refresh filing status. Do not request it again meanwhile." };
    default: return { headline: `Not filed (${f.state})`, where: `Butler wrote no copy for this request. Requested name: ${name}`, next: f.reason === "collision" ? "Another file holds this name and was left unchanged. Ask the person who runs Butler to look at the folder." : "A fresh request can be made when the cause is fixed; this ended request is never revived." };
  }
}
export function originalExplanation(f: FilingLike): string {
  const known = f.reason ? ORIGINAL_REASONS[f.reason] : undefined;
  if (known) return known;
  if (f.state === "filed") return "Butler published one unchanged copy and recorded it. Deleting or editing that copy later does not repeat the filing, and forgetting the document cannot recall the copy.";
  if (f.state === "unknown") return "The folder did not confirm whether the copy was written. Nothing was lost; Butler asks the folder again and does not write a second time blindly.";
  if (f.state === "pending") return "Waiting for the filing worker. Nothing is final yet.";
  return "";
}
export function originalRefusal(status: number | null): string {
  const nothing = "Nothing was requested or written.";
  if (status === 401 || status === 403 || status === 404) return `${nothing} Access to this document is no longer available. Reload the session or document.`;
  if (status === 409) return `${nothing} The document changed, is not a copy-restricted PDF any more, or an earlier request holds this name or has reached its limit. Reload the document and check the filing status.`;
  if (status === 422) return `${nothing} Folder writing is not set up or released for this installation. Ask the person who runs Butler.`;
  if (status === 429) return `${nothing} Too many requests: wait, then try once.`;
  return "Butler could not confirm whether the request was recorded. Use Refresh filing status before anything else. Asking again for the same document never starts a second filing.";
}
