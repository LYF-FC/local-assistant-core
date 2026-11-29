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
