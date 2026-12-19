import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { doc, documentPage, me, stamp, uid } from "../src/test-support/attention";

// Spec 081 invoice review: destination wording, focus and the opt-in one-screen prototype against a mocked,
// stateful API with a synthetic one-page PDF. It shows what the page asks for and displays; it is not evidence
// about the server, a worker or a folder.
const content = "Issuer: Synthetic Rehearsal Vendor\nInvoice number: INV-0042\nInvoice date: 2026-11-01\nDue date: 2026-11-30\nTotal: 123.45\nCurrency: EUR";
function pdf(): Buffer {
  const stream = "BT /F1 14 Tf 72 720 Td (Synthetic invoice) Tj ET";
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>", "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>", `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${body}\nendobj\n`; });
  const start = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map(o => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}
const bytes = pdf(), sha = createHash("sha256").update(bytes).digest("hex"), textSha = "d".repeat(64), docId = uid(90);
const names = ["issuer", "invoice_number", "issued_on", "due_on", "total", "currency"] as const;
const lines = content.split("\n");
const candidate = (line: number, value: string) => ({ raw: value, value, issue: null, evidence: { line, quote: lines[line - 1], pages: [1] } });
const candidates = { issuer: [candidate(1, "Synthetic Rehearsal Vendor")], invoice_number: [candidate(2, "INV-0042")], issued_on: [candidate(3, "2026-11-01")], due_on: [], total: [], currency: [] };
const alphaRoot = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const suggested = `2026-11-01_synthetic-rehearsal-vendor_inv-0042_${docId}.pdf`;

type Server = { drop: Record<string, boolean>; once: Record<string, number | "network">; stall: Record<string, boolean>; candidates: any; calls: string[]; bodies: Record<string, any>; fail: Record<string, number | "network">; revision: number; reviewRevision: number | null; state: "missing" | "draft" | "reviewed"; decisions: any; plan: any; filing: any; pilot: boolean; alpha?: boolean };
async function serve(page: Page, options: Partial<Server> = {}, reviewed = true): Promise<Server> {
  const s: Server = { drop: {}, once: {}, stall: {}, candidates, calls: [], bodies: {}, fail: {}, revision: 1, reviewRevision: null, state: "missing", decisions: null, plan: null, filing: null, pilot: true, ...options };
  const row = () => doc({ id: docId, revision: s.revision, owner_id: me, title: "Synthetic invoice", filename: "invoice.pdf", reviewed: reviewed || s.revision > 1, sha256: sha, byte_size: bytes.length, content_text: content, line_count: lines.length, text_origin: "pdf_text", text_sha256: textSha, extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: lines.length }], empty_pages: [] } });
  const receipt = () => ({ schema_version: 1, document_id: docId, scope: row().scope, current_document_revision: s.revision, status: s.state, review_revision: s.reviewRevision, can_edit: true,
    review: s.state === "missing" || (s.state as string) === "forgotten" ? null : { document_id: docId, owner_id: me, scope: row().scope, state: s.state, revision: s.reviewRevision, source_revision: s.revision, created_at: stamp, updated_at: stamp,
      data: { extractor: "invoice-labels-v1", source: { revision: s.revision, sha256: sha, text_sha256: textSha, ocr_uncertain: false }, truncated: false, candidates: s.candidates, decisions: s.decisions, filing_plan: s.plan } } });
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname, body = route.request().postDataJSON();
    const name = path.replace("/api/v1/", "").replace(`/${docId}`, "");
    s.calls.push(name); s.bodies[name] = body;
    if (s.stall[name]) return; // never answered
    const fail = s.once[name] ?? s.fail[name];
    delete s.once[name];
    if (fail === "network") return route.abort("connectionreset");
    if (fail) return route.fulfill({ status: fail, json: { detail: "Access denied" } });
    if (name === "documents/query") return route.fulfill({ json: { ...documentPage([{ ...row(), content_text: undefined }]), filters: body } });
    if (name === "documents/read") return route.fulfill({ json: row() });
    if (name === "documents/correct") { s.revision += 1; s.state = "missing"; s.reviewRevision = null; return route.fulfill({ json: row() }); }
    if (name === "documents/original") return route.fulfill({ json: { schema_version: 1, document_id: docId, current_revision: s.revision, revision: s.revision, managed_copy: false, original_base64: bytes.toString("base64"), sha256: sha, download_filename: `${docId}-v${s.revision}.pdf` } });
    if (name === "invoices/read") return route.fulfill({ json: receipt() });
    if (name === "invoices/prepare") { s.state = "draft"; s.reviewRevision = (s.reviewRevision ?? 0) + 1; s.decisions = null; s.plan = null; return route.fulfill({ json: receipt() }); }
    if (/^invoices\/(review|plan|approve_plan)$/.test(name) && body.expected_review_revision !== s.reviewRevision) return route.fulfill({ status: 409, json: { detail: "Access denied" } });
    // "drop": the change is committed and the answer is lost on the way back.
    const reply = (json: object, status = 200) => s.drop[name] ? (delete s.drop[name], route.abort("connectionreset")) : route.fulfill({ status, json });
    if (name === "invoices/review") { s.state = "reviewed"; s.reviewRevision! += 1; s.plan = null; s.decisions = Object.fromEntries(names.map(f => { const d = body.decisions[f]; return [f, { state: d.state, value: d.value, note: d.note, evidence: d.line === null ? null : { line: d.line, quote: lines[d.line - 1], pages: [1] } }]; })); return reply(receipt()); }
    if (name === "invoices/plan") { s.reviewRevision! += 1; const folder = body.folder ?? "invoices/2026/synthetic-rehearsal-vendor", filename = body.filename ?? suggested; s.plan = { schema_version: 1, policy: "invoice-filing-v1", state: "proposed", source_revision: s.revision, source_sha256: sha, based_on_review_revision: s.reviewRevision! - 1, manual: !!body.folder, folder, filename, relative_path: `${folder}/${filename}`, execution_authorized: false, approved_revision: null }; return reply(receipt()); }
    if (name === "invoices/approve_plan") { s.reviewRevision! += 1; s.plan = { ...s.plan, state: "approved", approved_revision: s.reviewRevision }; return reply(receipt()); }
    if (name === "filing/query") return route.fulfill({ json: { schema_version: 1, checked_at: stamp, owner_id: me, scope: row().scope, state: "all", items: s.filing ? [s.filing] : [], next_cursor: null, notice: "Each record names its destination.", ...(s.pilot ? { local_folder_available: true } : {}), ...(s.pilot && s.alpha ? { local_folder_alpha: { root_id: alphaRoot } } : {}) } });
    if (name === "filing/request") { s.filing = filing(s, body.destination ?? "synthetic", "pending", null, 0); return reply({ schema_version: 1, replayed: false, filing: s.filing }, 201); }
    return route.fulfill({ status: 404, json: { detail: "Unexpected request" } });
  });
  return s;
}
function filing(s: Server, destination: string, state: string, reason: string | null, attempts: number) {
  const final = ["filed", "failed", "cancelled"].includes(state);
  return { id: uid(95), document_id: docId, owner_id: me, scope: "member_a_private", destination, state, revision: 1 + attempts, plan_revision: s.reviewRevision, source_revision: s.revision, attempts, next_attempt_at: null, resolved_at: final ? stamp : null, reason, created_at: stamp, updated_at: stamp, scrubbed: false };
}
function approvedState(): Partial<Server> {
  const folder = "invoices/2026/synthetic-rehearsal-vendor";
  return { state: "reviewed", reviewRevision: 4, decisions: Object.fromEntries(names.map(f => [f, { state: "unknown", value: null, note: "", evidence: null }])),
    plan: { schema_version: 1, policy: "invoice-filing-v1", state: "approved", source_revision: 1, source_sha256: sha, based_on_review_revision: 2, manual: true, folder, filename: suggested, relative_path: `${folder}/${suggested}`, execution_authorized: false, approved_revision: 4 } };
}
async function open(page: Page, query = "") {
  await page.goto(`/test-harness/invoice.html${query}`);
  await page.getByRole("button", { name: "Synthetic invoice", exact: true }).click();
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toBeVisible();
}
const focused = (page: Page) => page.evaluate(() => (document.activeElement as HTMLElement).getAttribute("aria-label") || document.activeElement!.textContent!.trim().slice(0, 80));
const noOverflow = (page: Page) => expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
const count = (s: Server, name: string) => s.calls.filter(c => c === name).length;
const pilotPath = `Pilot folder / invoices/2026/synthetic-rehearsal-vendor/${suggested}`;

test("the folder request names the file and folder, and each outcome has its own result and next step", async ({ page }) => {
  const s = await serve(page, approvedState());
  await open(page);
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
  const folder = panel.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder" });
  await expect(folder).toContainText("invoice.pdf"); await expect(folder).toContainText(pilotPath);
  await expect(folder).not.toContainText("synthetic metadata simulation");
  await expect(panel.getByRole("group", { name: "File this exact reviewed PDF (family alpha)" })).toHaveCount(0); // no alpha root named: no consent offered
  await folder.getByRole("checkbox").nth(0).check(); await folder.getByRole("checkbox").nth(1).check();
  expect(count(s, "filing/request")).toBe(0);
  await folder.getByRole("button", { name: "Write synthetic PDF to pilot folder", exact: true }).click();
  const receipt = panel.getByRole("status", { name: /^Filing receipt/ });
  await expect(receipt).toContainText("Pilot folder: waiting, not started");
  await expect(receipt).toContainText("Cancelling now is safe");
  await expect(receipt).toBeFocused();
  expect(s.bodies["filing/request"]).toMatchObject({ destination: "local_folder", acknowledge_local_folder: true, acknowledge_exact_plan: true });
  const outcomes = [
    ["filed", null, 1, "Filed: one synthetic test PDF published in the pilot folder", `Copy: ${pilotPath}`],
    ["failed", "collision", 1, "another file already has this name", "left unchanged"],
    ["unknown", "ownership_unproven", 1, "cannot prove the copy", "Leave its files as they are"],
    ["unknown", "ambiguous_outcome", 1, "outcome not confirmed", "may or may not be at"],
    ["cancelled", "authority_expired", 0, "cancelled, not filed", "wrote no copy"],
  ] as const;
  for (const [state, reason, attempts, one, two] of outcomes) {
    s.filing = filing(s, "local_folder", state, reason, attempts);
    await panel.getByRole("button", { name: "Refresh filing status", exact: true }).click();
    await expect(receipt).toContainText(one); await expect(receipt).toContainText(two); await expect(receipt).toContainText("Next:");
    await expect(page.getByRole("region", { name: "Documents", exact: true })).not.toContainText(/No file, folder or network effect|writes no file|No file was written\./);
  }
  s.filing = filing(s, "synthetic", "filed", null, 1);
  await panel.getByRole("button", { name: "Refresh filing status", exact: true }).click();
  await expect(receipt).toContainText("Filed in the synthetic metadata destination");
  await expect(receipt).toContainText("No file was written");
  await expect(receipt).not.toContainText(/pilot folder/i);
});

// Spec 114: the separate exact consent for an unlisted hash, offered only when the server names the family-alpha root.
// The mocked API shows what the page sends; the real filing of an unlisted PDF is proved by backend tests, not here.
test("family alpha offers a separate exact consent that sends the reviewed record and leaves the pilot request alone", async ({ page }) => {
  const s = await serve(page, { ...approvedState(), alpha: true });
  await open(page);
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
  const alpha = panel.getByRole("group", { name: "File this exact reviewed PDF (family alpha)" });
  await expect(alpha).toContainText(alphaRoot); await expect(alpha).toContainText(sha);
  await expect(alpha).toContainText(`${bytes.length} bytes`); await expect(alpha).toContainText(`invoices/2026/synthetic-rehearsal-vendor/${suggested}`);
  const send = alpha.getByRole("button", { name: "File this exact reviewed PDF", exact: true });
  await expect(send).toBeDisabled();
  await alpha.getByRole("checkbox").nth(0).check(); await expect(send).toBeDisabled();
  await alpha.getByRole("checkbox").nth(1).check();
  // The pilot offer is its own action and its checkboxes do not consent for the alpha.
  await expect(folderGroup(page)).toBeVisible();
  expect(count(s, "filing/request")).toBe(0);
  await send.click();
  await expect(panel.getByRole("status", { name: /^Filing receipt/ })).toBeFocused();
  expect(count(s, "filing/request")).toBe(1);
  expect(s.bodies["filing/request"]).toEqual({ scope: "member_a_private", document_id: docId, expected_document_revision: 1, expected_review_revision: 4,
    destination: "local_folder", acknowledge_local_folder: true, acknowledge_exact_plan: true,
    alpha_consent: { acknowledge_exact_pdf: true, source_sha256: sha, source_byte_size: bytes.length, relative_path: `invoices/2026/synthetic-rehearsal-vendor/${suggested}`, folder_root_id: alphaRoot } });
});

test("the pilot request carries no alpha consent", async ({ page }) => {
  const s = await serve(page, { ...approvedState(), alpha: true });
  await open(page);
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const folder = folderGroup(page);
  await folder.getByRole("checkbox").nth(0).check(); await folder.getByRole("checkbox").nth(1).check();
  await folder.getByRole("button", { name: "Write synthetic PDF to pilot folder", exact: true }).click();
  await expect(page.getByRole("status", { name: /^Filing receipt/ })).toBeFocused();
  expect(s.bodies["filing/request"].alpha_consent).toBeUndefined();
});

test("without an advertised pilot folder only the simulation is offered", async ({ page }) => {
  const s = await serve(page, { ...approvedState(), pilot: false });
  await open(page);
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
  const simulation = panel.getByRole("group", { name: "Request this exact filing" });
  await expect(simulation).toBeVisible();
  await expect(folderGroup(page)).toHaveCount(0);
  await expect(panel).not.toContainText(/pilot folder/i);
  await simulation.getByRole("checkbox").nth(0).check(); await simulation.getByRole("checkbox").nth(1).check();
  await simulation.getByRole("button", { name: "Request synthetic filing", exact: true }).click();
  await expect(panel.getByRole("status", { name: /^Filing receipt/ })).toBeFocused();
  expect(s.bodies["filing/request"]).toMatchObject({ acknowledge_synthetic_destination: true });
  expect(s.bodies["filing/request"].destination).toBeUndefined();
});

test("an earlier pilot-folder receipt stays visible when no pilot folder is advertised", async ({ page }) => {
  const s = await serve(page, { ...approvedState(), pilot: false });
  s.filing = { ...filing(s, "local_folder", "filed", null, 1), plan_revision: 2 };
  await open(page);
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
  await expect(panel.getByRole("status", { name: /^Filing receipt/ })).toContainText("Filed: one synthetic test PDF published in the pilot folder");
  await expect(panel.getByRole("group", { name: "Request this exact filing" })).toBeVisible();
  await expect(folderGroup(page)).toHaveCount(0);
});

test("the prototype offers no filing when no pilot folder is advertised", async ({ page }) => {
  const s = await serve(page, { ...approvedState(), pilot: false });
  const card = await prototype(page);
  const panel = card.getByRole("region", { name: "File this PDF", exact: true });
  await expect(panel).toContainText("Folder filing is not configured for this installation");
  await expect(panel.getByRole("checkbox")).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "File this PDF", exact: true })).toHaveCount(0);
  await expect(card).not.toContainText(/pilot folder/i);
  expect(count(s, "filing/request")).toBe(0);
});

for (const [fail, text] of [[422, "Nothing was requested or written"], [409, "already holds this folder and filename"], ["network", "could not confirm whether the request was recorded"]] as const) {
  test(`a folder request that ends with ${fail} says only what is known`, async ({ page }) => {
    const s = await serve(page, approvedState()); s.fail["filing/request"] = fail;
    await open(page);
    await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
    const folder = page.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder" });
    await folder.getByRole("checkbox").nth(0).check(); await folder.getByRole("checkbox").nth(1).check();
    await folder.getByRole("button", { name: "Write synthetic PDF to pilot folder", exact: true }).click();
    const alert = page.getByRole("alert");
    await expect(alert).toContainText(text); await expect(alert).toBeFocused();
    // A definite refusal leaves the earlier empty result standing; an unknown outcome does not.
    const none = page.getByText("No filing requested for this document.", { exact: true });
    if (fail === "network") { await expect(alert).not.toContainText("Nothing was requested"); await expect(none).toHaveCount(0); }
    else await expect(none).toBeVisible();
  });
}

test("saving metadata keeps the invoice selected and moves focus to the next action", async ({ page }) => {
  const s = await serve(page, {}, false);
  await open(page);
  await page.getByRole("button", { name: "Correct and review", exact: true }).press("Enter");
  const form = page.getByRole("form", { name: "Correct document form" });
  await form.getByRole("checkbox").check();
  await form.getByRole("button", { name: "Save document", exact: true }).press("Enter");
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toContainText("revision 2");
  const next = page.getByRole("button", { name: "Load invoice review", exact: true });
  await expect(next).toBeFocused();
  await expect(next).toHaveAccessibleDescription(/Document saved/);
  await expect(page.getByRole("status").filter({ hasText: "Document saved" })).toBeVisible();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Prepare invoice candidates", exact: true }).press("Enter");
  await expect.poll(() => focused(page)).toContain("Invoice status: draft");
  await page.getByLabel("I compared these fields with the original and accept the confirmed/unknown decisions.").check();
  await page.getByRole("button", { name: "Save invoice field review", exact: true }).press("Enter");
  await expect.poll(() => focused(page)).toContain("No current filing plan.");
  expect(count(s, "filing/request")).toBe(0);
});

for (const width of [390, 1280]) {
  test(`the original acknowledgement sits by its button and closing the view returns focus at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await serve(page);
    await open(page);
    const section = page.getByRole("region", { name: "PDF extraction", exact: true });
    const view = section.getByRole("button", { name: "View original pages", exact: true });
    const ack = section.getByLabel("Acknowledge original viewing copy limits", { exact: true });
    await expect(view).toBeDisabled();
    const gap = (await view.boundingBox())!.y - (await ack.boundingBox())!.y;
    expect(gap).toBeGreaterThan(0); expect(gap).toBeLessThan(120);
    await ack.focus(); await page.keyboard.press("Space"); await page.keyboard.press("Tab");
    await expect(view).toBeFocused(); await page.keyboard.press("Enter");
    const viewer = page.getByRole("region", { name: "Original pages", exact: true });
    await expect(viewer.getByRole("heading")).toBeFocused();
    await expect(viewer.getByRole("img", { name: /Original page 1/ })).toBeVisible({ timeout: 15000 });
    await viewer.getByRole("button", { name: "Hide original pages", exact: true }).press("Enter");
    await expect(viewer).toHaveCount(0);
    await expect(view).toBeFocused();
    await expect(view).toBeDisabled();
    await page.keyboard.press("Shift+Tab"); await expect(ack).toBeFocused();
    await noOverflow(page);
  });
}

test("the prototype is absent unless asked for", async ({ page }) => {
  await serve(page);
  await open(page);
  await expect(page.getByRole("button", { name: /One-screen invoice review/ })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Invoice field review", exact: true })).toBeVisible();
});

async function prototype(page: Page, query = "") {
  await open(page, `?prototype=1${query}`);
  await page.getByRole("button", { name: "One-screen invoice review (synthetic prototype)", exact: true }).click();
  const card = page.getByRole("region", { name: "One-screen invoice review", exact: true });
  await expect(card.getByRole("group", { name: "Issuer", exact: true })).toBeVisible();
  return card;
}
const answer = (page: Page, change: object = {}) => page.evaluate(([change, quotes]) => {
  const d = window.drafts[window.drafts.length - 1], r = d.request;
  const s = (value: string, line: number) => ({ value, line, quote: quotes[line - 1] });
  d.answer({ document_id: r.document_id, source_revision: r.source_revision, source_sha256: r.source_sha256, review_revision: r.review_revision, suggestions: r.candidates.total.length ? { due_on: s("2026-11-30", 4), total: s("123.45", 5), currency: s("EUR", 6) } : {}, ...(change as object) });
}, [change, lines] as const);
const more = { ...candidates, due_on: [candidate(4, "2026-11-30")], total: [candidate(5, "123.45")], currency: [candidate(6, "EUR")] };
declare const window: any;

test("a late draft appears only on undecided fields and writes nothing", async ({ page }) => {
  const s = await serve(page, { candidates: more });
  const card = await prototype(page);
  await expect(card).toContainText("scope:"); await expect(card).toContainText("A sample background draft is on its way");
  await card.getByLabel("Total confirmed value", { exact: true }).fill("99.00");
  await card.getByRole("button", { name: "Due date is Unknown", exact: true }).click();
  await card.getByLabel("Total note", { exact: true }).fill("Compared with the original");
  const note = card.getByLabel("Total note", { exact: true }); await note.focus();
  const scroll = await page.evaluate(() => scrollY);
  await answer(page);
  await expect(card).toContainText("The sample draft arrived");
  await expect(note).toBeFocused(); expect(await page.evaluate(() => scrollY)).toBeLessThanOrEqual(scroll + 80);
  await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("99.00");
  await expect(card.getByRole("group", { name: "Total", exact: true })).not.toContainText("123.45");
  await expect(card.getByRole("group", { name: "Due date", exact: true })).toContainText("Unknown (your decision");
  await expect(card.getByRole("group", { name: "Due date", exact: true })).not.toContainText("2026-11-30");
  const currency = card.getByRole("group", { name: "Currency", exact: true });
  await expect(currency).toContainText("Sample draft suggestion, not confirmed: EUR");
  await expect(currency).toContainText("Not decided");
  await expect(card.getByLabel("Currency confirmed value", { exact: true })).toHaveValue("");
  for (const box of await card.getByRole("group", { name: "Save review and plan (writes no file)" }).getByRole("checkbox").all()) await expect(box).not.toBeChecked();
  expect(s.calls.filter(c => /invoices\/(review|plan|approve_plan)|filing\//.test(c))).toEqual([]);
  // Evidence is one step away and returns to the field.
  await currency.getByRole("button", { name: "Show sample draft Currency evidence" }).press("Enter");
  await expect(card.locator('[data-line="6"]')).toBeFocused();
  await card.getByRole("button", { name: "Back to Currency" }).press("Enter");
  await expect(card.getByLabel("Currency confirmed value", { exact: true })).toBeFocused();
});

for (const [name, change, text] of [["for an earlier review", { review_revision: 99 }, "arrived for an earlier source or review"], ["for an earlier source", { source_revision: 9 }, "arrived for an earlier source or review"], ["with ungrounded evidence", { suggestions: { total: { value: "123.45", line: 4, quote: "Total: 123.45" } } }, "was not valid against the source"]] as const) {
  test(`a draft ${name} is discarded and manual review continues`, async ({ page }) => {
    await serve(page);
    const card = await prototype(page);
    await answer(page, change);
    await expect(card).toContainText(text);
    await expect(card).not.toContainText("Sample draft suggestion");
    await card.getByLabel("Total confirmed value", { exact: true }).fill("0.00");
  });
}

test("a drafter that fails leaves manual review ready", async ({ page }) => {
  await serve(page);
  await page.addInitScript(() => { const list: any[] = []; list.push = (entry: any) => { entry.answer(Promise.reject(new Error("synthetic drafter failure"))); return Array.prototype.push.call(list, entry); }; Object.defineProperty(window, "drafts", { get: () => list, set: () => {} }); });
  const card = await prototype(page);
  await expect(card).toContainText("No sample draft could be produced");
  await card.getByRole("button", { name: "Total is Unknown", exact: true }).click();
});

for (const [name, query] of [["that never arrives", "&timeout=300"], ["the owner stops waiting for", ""]] as const) {
  test(`a draft ${name} leaves manual review ready`, async ({ page }) => {
    await serve(page);
    const card = await prototype(page, query);
    if (!query) await card.getByRole("button", { name: "Continue without the draft", exact: true }).click();
    await expect(card).toContainText(query ? "No sample draft arrived in time" : "Continuing manually");
    expect(await page.evaluate(() => (window as any).drafts.every((d: any) => d.aborted))).toBe(true);
    await answer(page);
    await card.getByRole("button", { name: "Total is Unknown", exact: true }).click();
    await expect(card).not.toContainText("Sample draft suggestion");
  });
}

test("a draft that arrives after access is withdrawn removes the protected content", async ({ page }) => {
  const s = await serve(page);
  await prototype(page);
  s.fail["invoices/read"] = 403;
  await answer(page);
  await expect(page.getByRole("alert")).toContainText("no longer available");
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Documents", exact: true })).not.toContainText("Synthetic Rehearsal Vendor");
  await expect(page.getByRole("region", { name: "Documents", exact: true })).not.toContainText("EUR");
});

for (const width of [1280, 390]) {
  test(`one screen: saving writes no file, filing is separate, and an edit withdraws it at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const s = await serve(page);
    const card = await prototype(page);
    const save = card.getByRole("button", { name: "Save review and plan", exact: true });
    const view = card.getByRole("button", { name: "View original beside the fields", exact: true });
    await expect(view).toBeDisabled();
    await card.getByLabel("Acknowledge copy limits to view the original here").check(); await view.press("Enter");
    const viewer = card.getByRole("region", { name: "Original pages", exact: true });
    await expect(viewer.getByRole("img", { name: /Original page 1/ })).toBeVisible({ timeout: 15000 });
    await viewer.getByRole("button", { name: "Hide original pages", exact: true }).press("Enter");
    await expect(view).toBeFocused();
    await card.getByRole("button", { name: "Use all 3 single suggestions", exact: true }).click();
    await expect(save).toBeDisabled();
    await card.getByRole("button", { name: "Mark all undecided fields Unknown", exact: true }).click();
    await expect(card).toContainText(`Planned path invoices/2026/synthetic-rehearsal-vendor/${suggested}`);
    const consent = card.getByRole("group", { name: "Save review and plan (writes no file)" });
    await consent.getByRole("checkbox").nth(0).check(); await expect(save).toBeDisabled();
    await consent.getByRole("checkbox").nth(1).check();
    await save.click();
    const saved = card.getByRole("status").filter({ hasText: "Review and plan saved. No file was written" });
    await expect(saved).toBeFocused();
    expect(s.bodies["invoices/plan"]).toMatchObject({ folder: "invoices/2026/synthetic-rehearsal-vendor", filename: suggested });
    expect(s.bodies["invoices/review"].decisions.total).toMatchObject({ state: "unknown", value: null });
    expect(count(s, "filing/request")).toBe(0);
    const filingArea = card.getByRole("region", { name: "File this PDF", exact: true });
    const file = filingArea.getByRole("button", { name: "File this PDF", exact: true });
    await expect(filingArea).toContainText(pilotPath); await expect(filingArea).toContainText(sha);
    await expect(filingArea.getByRole("button", { name: "Request synthetic filing" })).toHaveCount(0);
    await expect(file).toBeDisabled();
    await filingArea.getByRole("checkbox").check();
    // Any change withdraws what was authorized for the earlier view.
    await card.getByLabel("Destination filename", { exact: true }).fill("renamed.pdf");
    await expect(filingArea).toHaveCount(0);
    await card.getByRole("button", { name: "Use the suggested name", exact: true }).click();
    await expect(filingArea).toHaveCount(0);
    await consent.getByRole("checkbox").nth(0).check(); await consent.getByRole("checkbox").nth(1).check(); await save.click();
    await expect(filingArea.getByRole("checkbox")).not.toBeChecked();
    await filingArea.getByRole("checkbox").check(); await file.click();
    await expect(filingArea.getByRole("status", { name: /^Filing receipt/ })).toBeFocused();
    expect(count(s, "filing/request")).toBe(1);
    expect(s.bodies["filing/request"]).toMatchObject({ destination: "local_folder", expected_document_revision: 1, expected_review_revision: s.reviewRevision });
    await expect(file).toHaveCount(0);
    await noOverflow(page);
  });
}

for (const [step, fail, text] of [["invoices/review", 422, "No step of this save was confirmed. Butler refused saving the field review"], ["invoices/plan", 422, "Confirmed: the field review was saved. Butler refused saving the plan"], ["invoices/approve_plan", "network", "Butler could not confirm approving the plan: it may or may not have been saved"]] as const) {
  test(`one screen: a failure at ${step} says what was saved, keeps edits and offers no filing`, async ({ page }) => {
    const s = await serve(page); s.fail[step] = fail;
    const card = await prototype(page);
    await card.getByRole("button", { name: "Use all 3 single suggestions", exact: true }).click();
    await card.getByRole("button", { name: "Mark all undecided fields Unknown", exact: true }).click();
    const consent = card.getByRole("group", { name: "Save review and plan (writes no file)" });
    await consent.getByRole("checkbox").nth(0).check(); await consent.getByRole("checkbox").nth(1).check();
    await card.getByRole("button", { name: "Save review and plan", exact: true }).click();
    await expect(card.getByRole("alert")).toContainText(text);
    await expect(card.getByRole("alert")).toContainText("Nothing was filed. Your edits are kept.");
    if (fail === 422) await expect(card.getByRole("alert")).toBeFocused();
    await expect(card.getByLabel("Issuer confirmed value", { exact: true })).toHaveValue("Synthetic Rehearsal Vendor");
    await expect(card.getByRole("region", { name: "File this PDF", exact: true })).toHaveCount(0);
    await expect(consent.getByRole("checkbox").nth(0)).not.toBeChecked();
    expect(count(s, "filing/request")).toBe(0);
    delete s.fail[step];
    await consent.getByRole("checkbox").nth(0).check(); await consent.getByRole("checkbox").nth(1).check();
    await card.getByRole("button", { name: "Save review and plan", exact: true }).click();
    await expect(card.getByRole("region", { name: "File this PDF", exact: true })).toBeVisible();
  });
}

// A4 review findings: the interleavings, reproduced with injected answers (not a real server).
const folderGroup = (page: Page) => page.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder" });
async function requestFolder(page: Page) {
  await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
  const folder = folderGroup(page);
  await folder.getByRole("checkbox").nth(0).check(); await folder.getByRole("checkbox").nth(1).check();
  return folder.getByRole("button", { name: "Write synthetic PDF to pilot folder", exact: true });
}
for (const status of [429, 500, "network"] as const) {
  test(`an accepted request whose status read ends with ${status} stays accepted and is not offered again`, async ({ page }) => {
    const s = await serve(page, approvedState());
    await open(page);
    const send = await requestFolder(page);
    s.fail["filing/query"] = status;
    await send.click();
    const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
    await expect(panel.getByRole("alert")).toContainText("The request was accepted");
    await expect(panel.getByRole("alert")).toContainText(uid(95));
    const receipt = panel.getByRole("status", { name: /^Filing receipt/ });
    await expect(receipt).toContainText("accepted request, current status not read");
    await expect(receipt).toContainText("may already be, or may later be, at");
    await expect(panel).not.toContainText(/Nothing was requested|Nothing has been written/);
    await expect(folderGroup(page)).toHaveCount(0);
    await expect(panel.getByRole("button", { name: /Request synthetic filing|Cancel unstarted/ })).toHaveCount(0);
    delete s.fail["filing/query"];
    s.filing = filing(s, "local_folder", "filed", null, 1);
    await panel.getByRole("button", { name: "Refresh filing status", exact: true }).click();
    await expect(receipt).toContainText("Filed: one synthetic test PDF");
    await expect(panel.getByRole("alert")).toHaveCount(0);
    expect(count(s, "filing/request")).toBe(1);
  });
}
for (const prototypeOn of [false, true]) {
  for (const committed of [true, false]) {
    test(`a lost request answer (${committed ? "recorded" : "not recorded"}, ${prototypeOn ? "one screen" : "standard"}) offers nothing until a status read succeeds`, async ({ page }) => {
      const s = await serve(page, approvedState());
      let panel;
      if (prototypeOn) panel = (await prototype(page)).getByRole("region", { name: "File this PDF", exact: true });
      else { await open(page); await page.getByRole("button", { name: "Load invoice review", exact: true }).click(); panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true }); }
      const consent = prototypeOn ? panel : panel.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder" });
      const send = consent.getByRole("button", { name: prototypeOn ? "File this PDF" : "Write synthetic PDF to pilot folder", exact: true });
      const none = panel.getByText("No filing requested for this document.", { exact: true });
      const refresh = panel.getByRole("button", { name: "Refresh filing status", exact: true });
      const unconfirmed = panel.getByRole("alert").filter({ hasText: /could not confirm whether the request was recorded|Whether the last change was recorded is not known/ });
      // The last successful check found nothing; that stops being a statement about now once an answer is lost.
      await expect(none).toBeVisible();
      for (const box of await consent.getByRole("checkbox").all()) await box.check();
      if (committed) s.drop["filing/request"] = true; else s.once["filing/request"] = "network";
      await send.click();
      await expect(unconfirmed).toContainText("could not confirm whether the request was recorded");
      await expect(none).toHaveCount(0);
      await expect(send).toHaveCount(0);
      s.fail["filing/query"] = 500;
      const reads = count(s, "filing/query");
      await refresh.click();
      await expect.poll(() => count(s, "filing/query")).toBe(reads + 1);
      await expect(refresh).toBeEnabled();
      await expect(unconfirmed).toBeVisible();
      await expect(none).toHaveCount(0);
      await expect(send).toHaveCount(0);
      delete s.fail["filing/query"];
      await refresh.click();
      if (committed) { await expect(panel.getByRole("status", { name: /^Filing receipt/ })).toContainText("waiting, not started"); await expect(none).toHaveCount(0); await expect(send).toHaveCount(0); }
      else { await expect(none).toBeVisible(); await expect(consent.getByRole("checkbox").first()).not.toBeChecked(); await expect(send).toBeDisabled(); }
      await expect(panel.getByRole("alert")).toHaveCount(0);
      expect(count(s, "filing/request")).toBe(1);
    });
  }
}
for (const prototypeOn of [false, true]) {
  for (const step of ["filing/query", "filing/request"]) {
    test(`confirmed access loss on ${step} clears the selected view (${prototypeOn ? "one screen" : "standard"})`, async ({ page }) => {
      const s = await serve(page, approvedState());
      let panel;
      if (prototypeOn) panel = (await prototype(page)).getByRole("region", { name: "File this PDF", exact: true });
      else { await open(page); await page.getByRole("button", { name: "Load invoice review", exact: true }).click(); panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true }); }
      const consent = prototypeOn ? panel : panel.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder" });
      await expect(consent.getByRole("checkbox").first()).toBeVisible();
      for (const box of await consent.getByRole("checkbox").all()) await box.check();
      s.fail[step] = 403;
      await panel.getByRole("button", { name: step === "filing/query" ? "Refresh filing status" : prototypeOn ? "File this PDF" : "Write synthetic PDF to pilot folder", exact: true }).click();
      await expect(page.getByRole("alert")).toContainText("no longer available");
      await expect(page.getByRole("article", { name: "Selected document", exact: true })).toHaveCount(0);
      await expect(page.getByRole("checkbox", { name: /authorize/ })).toHaveCount(0);
      await expect(page.getByRole("region", { name: "Documents", exact: true })).not.toContainText("Synthetic Rehearsal Vendor");
    });
  }
}
test("a folder write-authority refusal keeps the authorised document on screen", async ({ page }) => {
  const s = await serve(page, approvedState()); s.fail["filing/request"] = 422;
  const card = await prototype(page);
  const panel = card.getByRole("region", { name: "File this PDF", exact: true });
  await panel.getByRole("checkbox").check(); await panel.getByRole("button", { name: "File this PDF", exact: true }).click();
  await expect(panel.getByRole("alert")).toContainText("Nothing was requested or written");
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toBeVisible();
  await expect(card.getByLabel("Issuer confirmed value", { exact: true })).toBeVisible();
});

async function filled(page: Page) {
  const card = await prototype(page);
  await card.getByRole("button", { name: "Use all 3 single suggestions", exact: true }).click();
  await card.getByRole("button", { name: "Mark all undecided fields Unknown", exact: true }).click();
  await card.getByLabel("Total confirmed value", { exact: true }).fill("11.00");
  await card.getByLabel("Total note", { exact: true }).fill("Mine");
  return card;
}
async function saveIt(card: ReturnType<Page["getByRole"]>) {
  const consent = card.getByRole("group", { name: "Save review and plan (writes no file)" });
  await consent.getByRole("checkbox").nth(0).check(); await consent.getByRole("checkbox").nth(1).check();
  await consent.getByRole("button", { name: "Save review and plan", exact: true }).click();
}
/** Another tab saves a different decision and approves its own plan. */
function elsewhere(s: Server) {
  const folder = "invoices/manual", filename = "theirs.pdf";
  s.state = "reviewed"; s.reviewRevision = (s.reviewRevision ?? 0) + 3;
  s.decisions = Object.fromEntries(names.map(f => [f, f === "total" ? { state: "confirmed", value: "999.00", note: "Theirs", evidence: null } : { state: "unknown", value: null, note: "", evidence: null }]));
  s.plan = { schema_version: 1, policy: "invoice-filing-v1", state: "approved", source_revision: 1, source_sha256: sha, based_on_review_revision: s.reviewRevision - 2, manual: true, folder, filename, relative_path: `${folder}/${filename}`, execution_authorized: false, approved_revision: s.reviewRevision };
}
for (const when of ["before the save", "between the steps"]) {
  test(`a newer review saved elsewhere ${when} is never overwritten without reconciliation`, async ({ page }) => {
    const s = await serve(page);
    const card = await filled(page);
    if (when === "before the save") elsewhere(s);
    else await page.route("**/invoices/*/plan", async route => { elsewhere(s); await route.fallback(); }, { times: 1 });
    await saveIt(card);
    const compare = card.getByRole("group", { name: "The saved review changed" });
    await expect(compare).toBeFocused();
    await expect(compare).toContainText("999.00"); await expect(compare).toContainText("11.00"); await expect(compare).toContainText("invoices/manual/theirs.pdf");
    await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("11.00");
    await expect(card.getByRole("button", { name: "Save review and plan", exact: true })).toHaveCount(0);
    await expect(card.getByRole("region", { name: "File this PDF", exact: true })).toHaveCount(0);
    const theirs = JSON.stringify([s.reviewRevision, s.decisions, s.plan]), sent = count(s, "invoices/review");
    expect(JSON.stringify([s.reviewRevision, s.decisions, s.plan])).toBe(theirs);
    await compare.getByRole("button", { name: "Keep my edits and replace the saved review", exact: true }).press("Enter");
    await expect(card.getByRole("status").filter({ hasText: "Your edits are now based on" })).toBeFocused();
    const consent = card.getByRole("group", { name: "Save review and plan (writes no file)" });
    await expect(consent.getByRole("checkbox").nth(0)).not.toBeChecked();
    expect(count(s, "invoices/review")).toBe(sent);
    expect(JSON.stringify([s.reviewRevision, s.decisions, s.plan])).toBe(theirs);
    await saveIt(card);
    await expect(card.getByRole("region", { name: "File this PDF", exact: true })).toBeVisible();
    expect(s.decisions.total.value).toBe("11.00");
  });
}
test("loading the saved review discards my edits and asks for fresh consent", async ({ page }) => {
  const s = await serve(page);
  const card = await filled(page);
  elsewhere(s); await saveIt(card);
  await card.getByRole("button", { name: "Load the saved review and discard my edits", exact: true }).click();
  await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("999.00");
  const panel = card.getByRole("region", { name: "File this PDF", exact: true });
  await expect(panel).toContainText("invoices/manual/theirs.pdf");
  await expect(panel.getByRole("checkbox")).not.toBeChecked();
  expect(s.decisions.total.value).toBe("999.00");
});
for (const [step, saved, matches] of [["invoices/review", "No step of this save was confirmed.", false], ["invoices/plan", "Confirmed: the field review was saved.", false], ["invoices/approve_plan", "Confirmed: the field review and a proposed plan were saved.", true]] as const) {
  test(`a committed ${step} whose answer is lost is reported as unconfirmed and reconciled first`, async ({ page }) => {
    const s = await serve(page); s.drop[step] = true;
    const card = await filled(page);
    await saveIt(card);
    const alert = card.getByRole("alert");
    await expect(alert).toContainText(saved); await expect(alert).toContainText("it may or may not have been saved");
    await expect(alert).not.toContainText(/was not saved|is not approved/);
    const compare = card.getByRole("group", { name: "The saved review changed" });
    await expect(compare).toBeVisible();
    if (matches) await expect(compare).toContainText("matches your edits, with an approved plan");
    await expect(card.getByRole("button", { name: "Save review and plan", exact: true })).toHaveCount(0);
    await expect(card.getByRole("region", { name: "File this PDF", exact: true })).toHaveCount(0);
  });
}
test("when the saved state cannot be checked, save and filing stay blocked until it can", async ({ page }) => {
  const s = await serve(page);
  const card = await filled(page);
  s.drop["invoices/approve_plan"] = true;
  await page.route("**/invoices/*/approve_plan", async route => { s.fail["invoices/read"] = 500; await route.fallback(); }, { times: 1 });
  await saveIt(card);
  const check = card.getByRole("button", { name: "Check the saved review", exact: true });
  await expect(check).toBeVisible();
  await expect(card.getByRole("button", { name: "Save review and plan", exact: true })).toHaveCount(0);
  await check.click(); await expect(check).toBeVisible();
  delete s.fail["invoices/read"];
  await check.click();
  await expect(card.getByRole("group", { name: "The saved review changed" })).toContainText("matches your edits");
  await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("11.00");
});

for (const [name, suggestion] of [["another field's line", { currency: { value: "EUR", line: 4, quote: lines[3] } }], ["a value its candidate does not support", { issuer: { value: "Somebody Else", line: 1, quote: lines[0] } }]] as const) {
  test(`a draft citing ${name} is discarded`, async ({ page }) => {
    await serve(page);
    const card = await prototype(page);
    await answer(page, { suggestions: suggestion });
    await expect(card).toContainText("was not valid against the source");
    await expect(card).not.toContainText("Sample draft suggestion");
  });
}
test("a stalled access check ends with the draft discarded and manual review ready", async ({ page }) => {
  const s = await serve(page);
  const card = await prototype(page, "&timeout=1500");
  s.stall["invoices/read"] = true;
  await answer(page, { suggestions: {} });
  await expect(card).toContainText("could not be checked against your current access");
  await expect(card).not.toContainText("A sample background draft is on its way");
  await card.getByRole("button", { name: "Total is Unknown", exact: true }).click();
});
/** Spec 082 local provider against a mocked draft endpoint; registered after serve(), so it answers first. */
async function localDrafts(page: Page, s: Server, status: string, code = 200) {
  await page.route("**/api/v1/invoices/*/draft", route => {
    s.calls.push("invoices/draft"); s.bodies["invoices/draft"] = route.request().postDataJSON();
    if (code !== 200) return route.fulfill({ status: code, json: { detail: "Access denied" } });
    return route.fulfill({ json: { schema_version: 1, request_id: uid(96), document_id: docId, scope: s.bodies["invoices/read"].scope, source_revision: s.revision, source_sha256: sha, review_revision: s.reviewRevision, status, model_invoked: status === "drafted", execution_allowed: false, valid_until: stamp,
      suggestions: status === "drafted" ? { total: { value: "123.45", line: 5, quote: lines[4] } } : {} } });
  });
}
test("a local draft is asked for the exact revisions and confirms, plans and files nothing", async ({ page }) => {
  const s = await serve(page, { candidates: more });
  await localDrafts(page, s, "drafted");
  const card = await prototype(page, "&local=1");
  await expect(card).toContainText("The local model draft arrived");
  await expect(card.getByRole("group", { name: "Total", exact: true })).toContainText("Local draft suggestion, not confirmed: 123.45");
  await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("");
  expect(s.bodies["invoices/draft"]).toMatchObject({ expected_document_revision: 1, expected_review_revision: 1 });
  expect(s.calls.filter(c => /invoices\/(review|plan|approve_plan)|filing\//.test(c))).toEqual([]);
});
for (const [status, text] of [["disabled", "Local drafting is not enabled"], ["abstained", "The local model abstained"], ["no_candidates", "Nothing was sent to a model"], ["unavailable", "busy, unavailable or too slow"], ["invalid", "was not valid against the source"]] as const) {
  test(`a local draft answered ${status} leaves manual review ready`, async ({ page }) => {
    const s = await serve(page);
    await localDrafts(page, s, status);
    const card = await prototype(page, "&local=1");
    await expect(card).toContainText(text);
    await expect(card).not.toContainText("Local draft suggestion");
    await card.getByRole("button", { name: "Total is Unknown", exact: true }).click();
  });
}
test("a local draft refused as stale is discarded and manual review stays", async ({ page }) => {
  const s = await serve(page);
  await localDrafts(page, s, "drafted", 409);
  const card = await prototype(page, "&local=1");
  await expect(card).toContainText("arrived for an earlier source or review");
  await card.getByRole("button", { name: "Total is Unknown", exact: true }).click();
});
test("a local draft refused for lost access removes the protected content", async ({ page }) => {
  const s = await serve(page);
  await localDrafts(page, s, "drafted", 403);
  await open(page, "?prototype=1&local=1");
  await page.getByRole("button", { name: "One-screen invoice review (synthetic prototype)", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("no longer available");
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toHaveCount(0);
});

test("a review forgotten elsewhere keeps the authorised document and offers only the saved state", async ({ page }) => {
  const s = await serve(page);
  const card = await filled(page);
  await page.route("**/invoices/*/review", async route => { s.state = "forgotten" as Server["state"]; s.reviewRevision! += 1; s.once["invoices/review"] = 410; await route.fallback(); }, { times: 1 });
  await saveIt(card);
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toBeVisible();
  const compare = card.getByRole("group", { name: "The saved review changed" });
  await expect(compare).toContainText("Saved now: forgotten");
  await expect(compare.getByRole("button", { name: /Keep my edits/ })).toHaveCount(0);
  await expect(card.getByLabel("Total confirmed value", { exact: true })).toHaveValue("11.00");
});
