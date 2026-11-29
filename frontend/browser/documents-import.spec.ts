import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";
import { doc, documentPage, me, scope, stamp, uid } from "../src/test-support/attention";

// The document list must show an imported attachment without a manual reload. Mocked API data only.
const imported = doc({ id: uid(77), revision: 1, owner_id: me, title: "Synthetic imported invoice", filename: "invoice.txt", content_text: "synthetic" });
const intake = (status: "imported" | "replayed") => ({
  schema_version: 1, status, document: imported,
  provenance: { schema_version: 1, document_id: imported.id, scope, current_document_revision: 1, state: "active", source_revision: 1, message_sha256: "b".repeat(64), message_size: 200, attachment_sha256: imported.sha256, attachment_filename: "invoice.txt", attachment_is_current: true, created_at: stamp, forgotten_at: null, notice: "Synthetic" },
});
type Filters = { scope: string; reviewed_only: boolean; search: string; after: string | null };

async function mock(page: Page, options: { status?: "imported" | "replayed"; afterImport?: (filters: Filters, route: Route) => Promise<boolean> } = {}) {
  const queries: Filters[] = [];
  let done = false;
  await page.route("**/api/**", async (route: Route) => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === "/api/v1/email-intake") { done = true; return route.fulfill({ json: intake(options.status ?? "imported") }); }
    if (path === "/api/v1/documents/query") {
      const filters = request.postDataJSON() as Filters;
      queries.push(filters);
      if (done && await options.afterImport?.(filters, route)) return;
      const items = done && filters.scope === scope && !filters.reviewed_only ? [{ ...imported, content_text: undefined }] : [];
      return route.fulfill({ json: { ...documentPage(items), filters } });
    }
    return route.fulfill({ status: 404, json: { detail: "Unexpected request" } });
  });
  return { queries };
}
const panel = (page: Page) => page.getByRole("region", { name: "Documents", exact: true });
const row = (page: Page) => panel(page).getByRole("listitem").filter({ hasText: "Synthetic imported invoice" });
async function submitImport(page: Page) {
  await panel(page).getByRole("button", { name: "Import forwarded email…", exact: true }).click();
  await page.getByLabel("Email document title", { exact: true }).fill("Synthetic imported invoice");
  await page.getByLabel("Forwarded email file", { exact: true }).setInputFiles({ name: "synthetic.eml", mimeType: "message/rfc822", buffer: Buffer.from("Subject: synthetic\r\n\r\nbody") });
  await page.getByRole("button", { name: "Import email attachment", exact: true }).click();
}
async function open(page: Page) {
  await page.goto("/test-harness/documents.html");
  await expect(panel(page)).toContainText("No documents match this page.");
}

for (const [status, message] of [["imported", "Attachment imported unreviewed."], ["replayed", "Exact email already imported."]] as const) {
  test(`${status} import refreshes the list and keeps the import result`, async ({ page }) => {
    const { queries } = await mock(page, { status });
    await open(page);
    await submitImport(page);
    await expect(row(page)).toBeVisible();
    await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toContainText(message);
    await expect(page.getByRole("button", { name: "Open imported document", exact: true })).toBeVisible();
    expect(queries).toHaveLength(2);
  });
}

test("the refresh keeps scope, search and reviewed-only", async ({ page }) => {
  const { queries } = await mock(page);
  await open(page);
  await page.getByLabel("Find document text", { exact: true }).fill("invoice");
  await page.getByRole("button", { name: "Search documents", exact: true }).click();
  await page.getByLabel("Reviewed documents only", { exact: true }).check();
  await expect(panel(page)).toContainText("No documents match this page.");
  const before = queries.length;
  await submitImport(page);
  await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toContainText("Attachment imported unreviewed.");
  await expect.poll(() => queries.length).toBe(before + 1);
  expect(queries.at(-1)).toEqual({ scope, reviewed_only: true, search: "invoice", after: null });
});

test("a refresh still in flight is dropped when the scope changes", async ({ page }) => {
  let release: () => void = () => undefined;
  const held = new Promise<void>(resolve => { release = resolve; });
  let answered = false;
  await mock(page, {
    afterImport: async (filters, route) => {
      if (filters.scope !== scope) return false;
      await held;
      await route.fulfill({ json: { ...documentPage([{ ...imported, content_text: undefined }]), filters } }).catch(() => undefined);
      answered = true;
      return true;
    },
  });
  await open(page);
  await submitImport(page);
  await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toContainText("Attachment imported unreviewed.");
  await page.getByLabel("Document scope", { exact: true }).selectOption("household_shared");
  await expect(panel(page)).toContainText("No documents match this page.");
  release();
  await expect.poll(() => answered).toBe(true);
  await page.waitForTimeout(300);
  await expect(row(page)).toHaveCount(0);
});

test("a failed refresh keeps the import result and says the list may be out of date", async ({ page }) => {
  await mock(page, { afterImport: async (_filters, route) => { await route.fulfill({ status: 503, json: { detail: "x" } }); return true; } });
  await open(page);
  await submitImport(page);
  await expect(page.getByRole("alert")).toContainText("could not be refreshed");
  await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toContainText("Attachment imported unreviewed.");
});

test("a refresh refused as signed out clears the library and signs out", async ({ page }) => {
  await mock(page, { afterImport: async (_filters, route) => { await route.fulfill({ status: 401, json: { detail: "x" } }); return true; } });
  await open(page);
  await submitImport(page);
  await expect(page.getByLabel("Signed out", { exact: true })).toHaveAttribute("data-count", "1");
  await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toHaveCount(0);
});

// Holds the list re-read that follows an import until `release` is called.
function holdRefresh() {
  let release: () => void = () => undefined;
  const held = new Promise<void>(resolve => { release = resolve; });
  const state = { answered: false, release: () => release(), afterImport: async (filters: Filters, route: Route) => {
    await held;
    await route.fulfill({ json: { ...documentPage([{ ...imported, content_text: undefined }]), filters } }).catch(() => undefined);
    state.answered = true;
    return true;
  } };
  return state;
}
const openImported = (page: Page) => page.getByRole("button", { name: "Open imported document", exact: true }).click();
const readAnswers = (page: Page, status: number) => page.route(`**/api/v1/documents/${imported.id}/read`, route => route.fulfill(status === 200 ? { json: imported } : { status, json: { detail: "x" } }));

for (const status of [403, 404, 410]) {
  test(`a read refused with ${status} drops the refresh in flight, so the cleared library stays empty`, async ({ page }) => {
    const refresh = holdRefresh();
    await mock(page, { afterImport: refresh.afterImport });
    await readAnswers(page, status);
    await open(page);
    await submitImport(page);
    await openImported(page);
    await expect(page.getByRole("alert")).toContainText("no longer available");
    refresh.release();
    await expect.poll(() => refresh.answered).toBe(true);
    await page.waitForTimeout(300);
    await expect(row(page)).toHaveCount(0);
  });
  test(`a refresh refused with ${status} clears the library without signing out`, async ({ page }) => {
    await mock(page, { afterImport: async (_filters, route) => { await route.fulfill({ status, json: { detail: "x" } }); return true; } });
    await open(page);
    await submitImport(page);
    await expect(page.getByRole("alert")).toContainText("no longer available");
    await expect(page.getByRole("region", { name: "Offline email import", exact: true })).toHaveCount(0);
    await expect(page.getByLabel("Signed out", { exact: true })).toHaveAttribute("data-count", "0");
  });
}

test("opening the imported document does not cancel the refresh", async ({ page }) => {
  const refresh = holdRefresh();
  await mock(page, { afterImport: refresh.afterImport });
  await readAnswers(page, 200);
  await open(page);
  await submitImport(page);
  await openImported(page);
  await expect(page.getByRole("article", { name: "Selected document", exact: true })).toBeVisible();
  refresh.release();
  await expect(row(page)).toBeVisible();
});

test("unmounting the panel aborts the refresh in flight", async ({ page }) => {
  const refresh = holdRefresh();
  await mock(page, { afterImport: refresh.afterImport });
  await open(page);
  const sent = page.waitForRequest("**/api/v1/documents/query");
  await submitImport(page);
  const request = await sent;
  const failed = page.waitForEvent("requestfailed", { predicate: item => item === request, timeout: 5000 });
  await page.getByRole("button", { name: "Unmount documents", exact: true }).click();
  await failed;
  refresh.release();
});

test("the refresh re-reads the page the list is on", async ({ page }) => {
  const many = Array.from({ length: 25 }, (_, n) => ({ ...doc({ id: uid(n + 1), title: `Synthetic filler ${n + 1}` }), content_text: undefined }));
  const queries: Filters[] = [];
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/email-intake") return route.fulfill({ json: intake("imported") });
    const filters = route.request().postDataJSON() as Filters;
    queries.push(filters);
    return route.fulfill({ json: { ...documentPage(filters.after ? [] : many), filters, next_cursor: filters.after ? null : uid(25) } });
  });
  await page.goto("/test-harness/documents.html");
  await panel(page).getByRole("button", { name: "Next document page", exact: true }).click();
  await expect(panel(page)).toContainText("No documents match this page.");
  await submitImport(page);
  await expect.poll(() => queries.length).toBe(3);
  expect(queries.at(-1)!.after).toBe(uid(25));
});

test("a later successful refresh removes the refresh alert", async ({ page }) => {
  let failures = 1;
  await mock(page, { afterImport: async (_filters, route) => { if (failures-- > 0) { await route.fulfill({ status: 503, json: { detail: "x" } }); return true; } return false; } });
  await open(page);
  await submitImport(page);
  await expect(page.getByRole("alert")).toContainText("could not be refreshed");
  await page.getByRole("button", { name: "Import email attachment", exact: true }).click();
  await expect(row(page)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a successful refresh leaves an unrelated error in place", async ({ page }) => {
  await mock(page);
  await page.route("**/api/v1/documents/export", route => route.fulfill({ status: 503, json: { detail: "x" } }));
  await open(page);
  await panel(page).getByRole("button", { name: "Import forwarded email…", exact: true }).click();
  await page.getByLabel("Acknowledge document copy limits", { exact: true }).check();
  await panel(page).getByRole("button", { name: "Export current document page", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Documents are unavailable");
  await page.getByLabel("Email document title", { exact: true }).fill("Synthetic imported invoice");
  await page.getByLabel("Forwarded email file", { exact: true }).setInputFiles({ name: "synthetic.eml", mimeType: "message/rfc822", buffer: Buffer.from("Subject: synthetic\r\n\r\nbody") });
  await page.getByRole("button", { name: "Import email attachment", exact: true }).click();
  await expect(row(page)).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Documents are unavailable");
});

// Serves one document: the list shows its current state and `change` answers the owner's write.
async function mockOne(page: Page, start: object, changes: Record<string, object>) {
  let current = start as Record<string, unknown>;
  const queries: Filters[] = [];
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/documents/query") {
      const filters = route.request().postDataJSON() as Filters;
      queries.push(filters);
      return route.fulfill({ json: { ...documentPage(current.state === "forgotten" ? [] : [{ ...current, content_text: undefined }]), filters } });
    }
    const operation = path.split("/").at(-1)!;
    if (operation === "read") return route.fulfill({ json: current });
    if (changes[operation]) { current = changes[operation] as Record<string, unknown>; return route.fulfill({ json: current }); }
    return route.fulfill({ status: 404, json: { detail: "Unexpected request" } });
  });
  await page.goto("/test-harness/documents.html");
  return { queries };
}
const scan = doc({ id: uid(78), revision: 1, title: "Synthetic scan", filename: "scan.pdf", content_text: "", line_count: 0, text_origin: "pdf_text", text_sha256: "c".repeat(64), extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "no_text", pages: 1, page_spans: [], empty_pages: [] } });
const read = (engine: "poppler-text-v1" | "poppler-tesseract-v1") => ({ ...scan, revision: 2, content_text: "synthetic line", line_count: 1, extraction: { engine, version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: 1 }], empty_pages: [] } });

for (const [button, engine, badge] of [["Run OCR (up to 2 pages)", "poppler-tesseract-v1", "OCR text (uncertain)"], ["Re-extract PDF text", "poppler-text-v1", "Text extracted"]] as const) {
  test(`after "${button}" the list badge matches the open document without a reload`, async ({ page }) => {
    await mockOne(page, scan, { extract: read(engine) });
    const item = panel(page).getByRole("listitem").filter({ hasText: "Synthetic scan" });
    await expect(item).toContainText("No text found");
    await item.getByRole("button", { name: "Synthetic scan", exact: true }).click();
    await page.getByRole("button", { name: button, exact: true }).click();
    await expect(item).toContainText(badge);
    await expect(item).not.toContainText("No text found");
    await expect(panel(page).getByText("new unreviewed version")).toBeVisible();
    await expect(page.getByRole("article", { name: "Selected document", exact: true })).toContainText(badge);
  });
}

test("the source-save notice stays after the list reloads, until the next action", async ({ page }) => {
  const before = doc({ id: uid(79), title: "Synthetic note", content_text: "synthetic" });
  const { queries } = await mockOne(page, before, { correct: { ...before, revision: before.revision + 1, reviewed: true } });
  await panel(page).getByRole("button", { name: "Synthetic note", exact: true }).click();
  await page.getByRole("button", { name: "Correct and review", exact: true }).click();
  await page.getByRole("button", { name: "Save document", exact: true }).click();
  await expect.poll(() => queries.length).toBe(2);
  await expect(panel(page).getByRole("listitem")).toContainText("Reviewed");
  await page.waitForTimeout(300);
  await expect(panel(page).getByText("Document saved. Replacements require a fresh review.")).toBeVisible();
  await panel(page).getByRole("button", { name: "Reload documents", exact: true }).click();
  await expect.poll(() => queries.length).toBe(3);
  await expect(page.getByText("Document saved.")).toHaveCount(0);
});

test("the forgotten notice stays after the list reloads", async ({ page }) => {
  const before = doc({ id: uid(80), title: "Synthetic to forget", content_text: "synthetic" });
  const { queries } = await mockOne(page, before, { forget: { id: before.id, owner_id: before.owner_id, scope: before.scope, state: "forgotten", revision: before.revision + 1, created_at: stamp, updated_at: stamp, can_edit: true } });
  await panel(page).getByRole("button", { name: "Synthetic to forget", exact: true }).click();
  await page.getByRole("button", { name: "Forget document", exact: true }).click();
  await page.getByRole("button", { name: "Confirm forget document", exact: true }).click();
  await expect.poll(() => queries.length).toBe(2);
  await expect(panel(page)).toContainText("No documents match this page.");
  await page.waitForTimeout(300);
  await expect(panel(page).getByText("Document and all managed versions forgotten.")).toBeVisible();
});

test("the forgotten-history notice stays after the list reloads", async ({ page }) => {
  const before = doc({ id: uid(81), title: "Synthetic forgotten elsewhere", content_text: "synthetic" });
  await mockOne(page, before, {});
  await page.route(`**/api/v1/documents/${before.id}/history`, route => route.fulfill({ json: { schema_version: 1, document_id: before.id, current_revision: before.revision, state: "forgotten", items: [], next_cursor: null } }));
  await panel(page).getByRole("button", { name: "Synthetic forgotten elsewhere", exact: true }).click();
  await page.getByRole("button", { name: "Document history", exact: true }).click();
  await page.waitForTimeout(500);
  await expect(panel(page).getByText("This document was forgotten. Current library reloaded.")).toBeVisible();
});
