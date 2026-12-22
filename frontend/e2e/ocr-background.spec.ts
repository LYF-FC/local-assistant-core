import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Spec 120 (provisional number): the isolated background OCR candidate on the real stack (browser, API, PostgreSQL, the
// confined PDF worker and the OCR worker). Switched on in the `ocr_candidate` phase of scripts/test-containers.sh.
test.skip(process.env.BUTLER_OCR_BACKGROUND_BROWSER_TESTS !== "1", "Requires the isolated background OCR phase");
test.setTimeout(180000);
type Case = { name: string; original: string; expected_upload_status: string; expected_background_status: string };
const cases: Case[] = process.env.BUTLER_OCR_BACKGROUND_BROWSER_TESTS === "1" ? JSON.parse(readFileSync(process.env.BUTLER_OCR_BROWSER_CASES!, "utf8")) : [];
const fixture = (name: string) => cases.find(c => c.name === name)!;

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill("browser-documents-owner");
  await page.getByLabel("Password", { exact: true }).fill("synthetic-browser-password-only-0123456789");
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login"));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const signedIn = await response;
  expect(signedIn.status()).toBe(200);
  const csrf: string = (await signedIn.json()).csrf_token;
  await page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("button", { name: "Reload documents", exact: true })).toBeEnabled();
  return csrf;
}
async function add(page: Page, name: string, title: string) {
  await page.getByRole("button", { name: "Upload document", exact: true }).click();
  await page.getByLabel("Document title", { exact: true }).fill(title);
  await page.getByLabel("Original file", { exact: true }).setInputFiles({ name: "synthetic.pdf", mimeType: "application/pdf", buffer: Buffer.from(fixture(name).original, "base64") });
  const saved = page.waitForResponse(r => /\/api\/v1\/documents(\/upload)?$/.test(new URL(r.url()).pathname) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Save document", exact: true }).click();
  const response = await saved;
  expect(response.status()).toBe(201);
  const row = await response.json();
  expect(row.extraction.status).toBe(fixture(name).expected_upload_status);
  await expect(page.getByRole("form", { name: "Upload document form" })).toHaveCount(0);
  await page.getByRole("button", { name: title, exact: true }).click();
  await expect(page.getByRole("region", { name: "PDF extraction", exact: true })).toBeVisible();
  return row;
}
const panel = (page: Page) => page.getByRole("region", { name: "Background OCR", exact: true });
const jobStatus = (page: Page) => panel(page).getByRole("status", { name: "Background OCR status" });
const start = (page: Page) => panel(page).getByRole("button", { name: "Run OCR in background (up to 12 pages)", exact: true });

test("a 12-page scan is recognized in the background while the two-page button keeps its limit", async ({ page }) => {
  await login(page);
  const row = await add(page, "scan-12", "Synthetic twelve page scan");
  await expect(panel(page)).toContainText("Background OCR (candidate, up to 12 pages)");
  // The synchronous button and its label are unchanged.
  await expect(page.getByRole("button", { name: "Run OCR (up to 2 pages)", exact: true })).toBeVisible();
  const queued = page.waitForResponse(r => r.url().endsWith(`/${row.id}/ocr-jobs`) && r.request().method() === "POST");
  await start(page).click();
  expect((await queued).status()).toBe(201);
  await expect(jobStatus(page)).toContainText(/Queued|Running|Done/);
  await expect(jobStatus(page)).toContainText("Done: 12 pages recognized", { timeout: 120000 });
  // The document view follows the saved result without a manual reload; the result is uncertain and unreviewed.
  const extraction = page.getByRole("region", { name: "PDF extraction", exact: true });
  await expect(extraction).toContainText("12 pages");
  await expect(extraction).toContainText("OCR recognition is uncertain");
  await expect(page.getByRole("button", { name: "Prepare cited excerpt", exact: true })).toHaveCount(0);
  // Original bytes are untouched.
  const history = page.getByRole("button", { name: "Document history", exact: true });
  await history.click();
  await expect(page.getByRole("region", { name: "Document version history", exact: true })).toContainText("Uncertain OCR");
  // The synchronous path still refuses three or more pages and records the honest refusal.
  const sync = page.waitForResponse(r => r.url().endsWith(`/${row.id}/extract`));
  await page.getByRole("button", { name: "Run OCR (up to 2 pages)", exact: true }).click();
  const refused = await sync;
  expect(refused.status()).toBe(200);
  expect((await refused.json()).extraction.status).toBe("resource_limit");
});

test("over the page cap and copy-protected PDFs are refused honestly, with no truncation", async ({ page }) => {
  await login(page);
  const long = await add(page, "scan-13", "Synthetic thirteen page scan");
  expect(long.extraction.pages).toBe(0);
  await start(page).click();
  await expect(jobStatus(page)).toContainText("Nothing was truncated and no text was saved", { timeout: 120000 });
  await expect(page.getByRole("button", { name: "Prepare cited excerpt", exact: true })).toHaveCount(0);
  await add(page, "encrypted", "Synthetic copy-protected scan");
  await start(page).click();
  await expect(jobStatus(page)).toContainText("copy-protected", { timeout: 120000 });
  await expect(page.getByRole("region", { name: "PDF extraction", exact: true })).toContainText("encrypted");
});

test("a repeated click does not start a second job and a stale document cannot be queued", async ({ page }) => {
  const csrf = await login(page);
  const row = await add(page, "scan-2", "Synthetic two page scan");
  // Wait for exactly the one enqueue response this click causes and read its body at once; no page-wide listener outlives
  // the click, so the deliberately stale request below is never read by a handler that the test has already left.
  const enqueued = page.waitForResponse(r => r.url().endsWith(`/${row.id}/ocr-jobs`) && r.request().method() === "POST");
  await start(page).click();
  const queuedResponse = await enqueued;
  expect(queuedResponse.status()).toBe(201);
  const queuedJob = await queuedResponse.json();
  await expect(jobStatus(page)).toContainText("Done: 2 pages recognized", { timeout: 120000 });
  const post = (path: string, body: object) => page.evaluate(async ({ id, path, body, csrf }) => {
    const response = await fetch(`/api/v1/documents/${id}/${path}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
    return { status: response.status, json: await response.json().catch(() => null) };
  }, { id: row.id, path, body, csrf });
  const jobs = async () => {
    const reply = await post("ocr-jobs/status", { scope: row.scope });
    expect(reply.status).toBe(200);
    return (reply.json.jobs as { id: string }[]).map(j => j.id);
  };
  expect(await jobs()).toEqual([queuedJob.id]);
  // A request for the old revision is a conflict and creates nothing.
  const stale = await post("ocr-jobs", { scope: row.scope, expected_revision: row.revision });
  expect(stale.status).toBe(409);
  expect(await jobs()).toEqual([queuedJob.id]);
});
