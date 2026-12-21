import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Spec 119 on the real stack of the isolated PDF-worker phase. This stack has no marked folder and no folder worker, so the
// honest result is that the real PDF worker reports a copy-restricted PDF as `encrypted`, the page shows the "File original"
// panel without any way to file, the server refuses the route with a fixed 422, and nothing is recorded. The filing itself
// (marked folder, worker, database seal) is proved by the backend and PostgreSQL tests and by the recorded Mini case.
test.skip(process.env.BUTLER_PDF_BROWSER_TESTS !== "1", "Requires the isolated PDF worker phase");
const cases: { name: string; original: string; status: string }[] = process.env.BUTLER_PDF_BROWSER_TESTS === "1" ? JSON.parse(readFileSync(process.env.BUTLER_PDF_BROWSER_CASES!, "utf8")) : [];

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill("browser-documents-filing");
  await page.getByLabel("Password", { exact: true }).fill("synthetic-browser-password-only-0123456789");
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login"));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const r = await response;
  expect(r.status()).toBe(200);
  const csrf = (await r.json()).csrf_token as string;
  await page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("button", { name: "Reload documents", exact: true })).toBeEnabled();
  return csrf;
}
async function add(page: Page, name: string, title: string) {
  await page.getByRole("button", { name: "Upload document", exact: true }).click();
  await page.getByLabel("Document title", { exact: true }).fill(title);
  await page.getByLabel("Original file", { exact: true }).setInputFiles({ name: "synthetic.pdf", mimeType: "application/pdf", buffer: Buffer.from(cases.find(x => x.name === name)!.original, "base64") });
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/documents") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Save document", exact: true }).click();
  const r = await response;
  expect(r.status()).toBe(201);
  const row = await r.json();
  await expect(page.getByRole("form", { name: "Upload document form" })).toHaveCount(0);
  await page.getByRole("button", { name: title, exact: true }).click();
  await expect(page.getByRole("region", { name: "PDF extraction", exact: true })).toBeVisible();
  return row;
}

test("a copy-restricted PDF is kept, offered no filing without a marked folder, and the route refuses with nothing recorded", async ({ page }) => {
  const csrf = await login(page);
  const row = await add(page, "encrypted", "Synthetic restricted original");
  expect(row.extraction.status).toBe("encrypted");
  expect(row.content_text).toBe("");
  const panel = page.getByRole("region", { name: "File original", exact: true });
  await expect(panel).toContainText("does not read, extract, convert or change anything");
  await expect(panel).toContainText("not set up for this installation");
  await expect(panel.getByRole("button", { name: "File original", exact: true })).toHaveCount(0);
  // The same route, called directly with a valid session, is refused by the server with a fixed 422 and records nothing.
  const refused = await page.evaluate(async ({ id, scope, revision, sha256, size, token }) => {
    const r = await fetch("/api/v1/filing/request-original", {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
      body: JSON.stringify({ scope, document_id: id, expected_document_revision: revision, acknowledge_local_folder: true, acknowledge_unchanged_original: true,
        consent: { acknowledge_exact_original: true, source_sha256: sha256, source_byte_size: size, relative_path: `invoices/originals/${id}.pdf`, folder_root_id: "00000000-0000-4000-8000-000000000001" } }),
    });
    const q = await fetch("/api/v1/filing/query", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF-Token": token }, body: JSON.stringify({ scope, state: "all", document_id: id }) });
    return { status: r.status, listed: (await q.json()).items.length };
  }, { id: row.id, scope: row.scope, revision: row.revision, sha256: row.sha256, size: row.byte_size, token: csrf });
  expect(refused.status).toBe(422);
  expect(refused.listed).toBe(0);
  // Invoice review still refuses this document: the original route is not a back door to it.
  await page.getByRole("button", { name: "Correct and review", exact: true }).click();
  await expect(page.getByRole("form", { name: "Correct document form" }).getByRole("checkbox")).toBeDisabled();
  await page.getByRole("button", { name: "Cancel editing", exact: true }).click();
});

test("an unrestricted PDF never shows the original panel and keeps its own journey", async ({ page }) => {
  await login(page);
  const row = await add(page, "pages", "Synthetic unrestricted pages");
  expect(row.extraction.status).toBe("ready");
  await expect(page.getByRole("region", { name: "File original", exact: true })).toHaveCount(0);
});
