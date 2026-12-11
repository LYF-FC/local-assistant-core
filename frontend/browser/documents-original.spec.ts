import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { syntheticJpxPdf } from "../e2e/fixtures/synthetic-jpx";
import { doc, documentPage, me, uid } from "../src/test-support/attention";

// Spec 078 R6 with the real pdf.js and a mocked API: a page is either drawn with something visible or refused with the
// "could not be shown" alert. Synthetic one-page PDFs with one 14 pt line of Helvetica.
function pdf(width: number, height: number, content?: string): Buffer {
  const stream = content ?? "BT /F1 14 Tf 72 720 Td (Synthetic page-size test) Tj ET".replace("72 720", `72 ${Math.min(720, height - 72)}`);
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${width} ${height}] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>`,
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => { offsets.push(out.length); out += `${i + 1} 0 obj\n${body}\nendobj\n`; });
  const start = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map(o => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}

async function view(page: Page, width: number, height: number, options: { content?: string; anotherDocument?: boolean; bytes?: Buffer; revision?: number } = {}) {
  const bytes = options.bytes ?? pdf(width, height, options.content), sha256 = createHash("sha256").update(bytes).digest("hex");
  const rev = options.revision ?? 1, row = doc({ id: uid(90), revision: rev, owner_id: me, title: "Synthetic sized page", filename: "sized.pdf", sha256, byte_size: bytes.length, content_text: "synthetic", line_count: 1, text_origin: "pdf_text", text_sha256: "d".repeat(64), extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: 1 }], empty_pages: [] } });
  const other = { ...row, id: uid(91), title: "Other synthetic document" };
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/documents/query") return route.fulfill({ json: { ...documentPage((options.anotherDocument ? [row, other] : [row]).map(item => ({ ...item, content_text: undefined }))), filters: route.request().postDataJSON() } });
    const selected = path.includes(other.id) ? other : row;
    if (path.endsWith("/read")) return route.fulfill({ json: selected });
    if (path.endsWith("/original")) return route.fulfill({ json: { schema_version: 1, document_id: selected.id, current_revision: rev, revision: rev, managed_copy: false, original_base64: bytes.toString("base64"), sha256, download_filename: `${selected.id}-v${rev}.pdf` } });
    return route.fulfill({ status: 404, json: { detail: "Unexpected request" } });
  });
  await page.goto("/test-harness/documents.html");
  await page.getByRole("button", { name: "Synthetic sized page", exact: true }).click();
  await page.getByLabel("Acknowledge document copy limits", { exact: true }).check();
  await page.getByRole("button", { name: "View original pages", exact: true }).click();
  return page.getByRole("region", { name: "Original pages", exact: true });
}
const ink = (page: Page) => page.getByRole("img", { name: /Original page 1/ }).evaluate((c: HTMLCanvasElement) => {
  const d = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
  let dark = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i] < 215 && d[i + 3] > 0) dark++;
  return { dark, pixels: c.width * c.height };
});

async function observeCanvas(page: Page, pageWidth: number, fontPoints: number) {
  const canvas = page.getByRole("img", { name: /Original page 1/ });
  const dimensions = await canvas.evaluate((c: HTMLCanvasElement) => ({
    canvasWidth: c.width, canvasHeight: c.height,
    cssWidth: c.getBoundingClientRect().width, cssHeight: c.getBoundingClientRect().height,
    viewportWidth: innerWidth, documentWidth: document.documentElement.scrollWidth,
  }));
  await test.info().attach("synthetic-canvas-css-observation", {
    body: JSON.stringify({ ...dimensions, ...await ink(page), knownFontPoints: fontPoints,
      estimatedFontCssPixels: fontPoints * dimensions.cssWidth / pageWidth,
      limitation: "Estimated from fixture and measured CSS scale; not a reading test or a legibility pass." }, null, 2),
    contentType: "application/json",
  });
}

for (const viewport of [{ width: 1280, height: 900 }, { width: 390, height: 844 }]) {
  for (const [name, width, height] of [["an A4-like page", 612, 792], ["an A0 page", 2384, 3370], ["a page just inside the bound", 4000, 4000], ["a photo-shaped page", 3024, 4032], ["a landscape photo page", 4032, 3024], ["a long export", 612, 6000]] as const) {
    test(`${name} is drawn with visible ink at ${viewport.width} px`, async ({ page }) => {
      await page.setViewportSize(viewport);
      const region = await view(page, width, height);
      await expect(region).toContainText(/Original page|page/);
      await expect(page.getByRole("img", { name: /Original page 1/ })).toBeVisible({ timeout: 15000 });
      await expect.poll(async () => (await ink(page)).dark, { timeout: 15000 }).toBeGreaterThan(50);
      expect((await ink(page)).pixels).toBeLessThanOrEqual(4_000_000);
      await expect(region.getByRole("alert")).toHaveCount(0);
      await observeCanvas(page, width, 14);
      if (viewport.width === 390 && name === "an A0 page")
        await test.info().attach("synthetic-A0-canvas-390px", { body: await page.getByRole("img", { name: /Original page 1/ }).screenshot(), contentType: "image/png" });
    });
  }
}

for (const viewportWidth of [1280, 390]) {
  for (const [name, content] of [
    ["empty content", ""],
    ["white text", "1 1 1 rg BT /F1 14 Tf 72 720 Td (Synthetic white text) Tj ET"],
    ["content outside the page", "BT /F1 14 Tf -1000 -1000 Td (Synthetic off-page text) Tj ET"],
  ] as const) {
    test(`a normal-sized page with ${name} shows an honest error at ${viewportWidth}px`, async ({ page }) => {
      await page.setViewportSize({ width: viewportWidth, height: 900 });
      const region = await view(page, 612, 792, { content });
      await expect(region.getByRole("alert")).toContainText("could not be shown", { timeout: 15000 });
      await expect(region.getByRole("alert")).toContainText(/blank|unsupported/);
      await expect(region.getByRole("alert")).toContainText("unchanged and still kept");
      await expect(page.getByRole("img", { name: /Original page/ })).toHaveCount(0);
      await expect(region.getByRole("status")).toHaveCount(0);
      if (name === "empty content" && viewportWidth === 390)
        await test.info().attach("synthetic-blank-refusal-390px", { body: await region.screenshot(), contentType: "image/png" });
    });
  }
}

test("tiny text is observed without treating nonblank pixels as proof of legibility", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const region = await view(page, 612, 792, { content: "BT /F1 2 Tf 72 720 Td (Synthetic tiny text observation) Tj ET" });
  const canvas = page.getByRole("img", { name: /Original page 1/ });
  await expect(region.getByRole("alert").or(canvas)).toBeVisible({ timeout: 15000 });
  if (await canvas.count()) {
    await observeCanvas(page, 612, 2);
    await test.info().attach("synthetic-tiny-text-canvas-390px", { body: await canvas.screenshot(), contentType: "image/png" });
  } else {
    await expect(region.getByRole("alert")).toContainText("could not be shown");
    await test.info().attach("tiny-text-observation", { body: "Refused; no readability claim.", contentType: "text/plain" });
  }
});

async function holdEngineModule(page: Page) {
  let moduleUrl = "";
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let captured!: () => void;
  const requested = new Promise<void>(resolve => { captured = resolve; });
  let resumed!: () => void;
  const continued = new Promise<void>(resolve => { resumed = resolve; });
  await page.addInitScript(() => {
    const OriginalWorker = window.Worker;
    const events = { created: 0 };
    Object.defineProperty(window, "__originalWorkerEvents", { value: events });
    window.Worker = class extends OriginalWorker {
      constructor(url: string | URL, options?: WorkerOptions) { super(url, options); events.created++; }
    };
  });
  await page.route(url => url.pathname.includes("pdfjs-dist"), async route => {
    if (!moduleUrl) moduleUrl = route.request().url();
    captured();
    await gate;
    try { await route.continue(); } finally { resumed(); }
  });
  return { requested, release, continued, moduleUrl: () => moduleUrl };
}

async function noLateWorker(page: Page, moduleUrl: string) {
  // Await evaluation of the exact released module, then browser frames; do not infer completion from a fixed sleep.
  await page.evaluate(url => import(url).then(() => undefined), moduleUrl);
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  expect(await page.evaluate(() => (window as unknown as { __originalWorkerEvents: { created: number } }).__originalWorkerEvents.created)).toBe(0);
  await expect(page.getByRole("img", { name: /Original page/ })).toHaveCount(0);
}

test("the 20-second error bound includes loading the real pdf.js module and no late view resurrects", async ({ page }) => {
  test.setTimeout(35000);
  const held = await holdEngineModule(page);
  try {
    const region = await view(page, 612, 792);
    await held.requested;
    await expect(region.getByRole("status")).toContainText("Drawing");
    const started = Date.now();
    await expect(region.getByRole("alert")).toContainText("could not be shown", { timeout: 25000 });
    expect(Date.now() - started).toBeLessThan(26000);
    await expect(region.getByRole("status")).toHaveCount(0);
    held.release();
    await held.continued;
    await noLateWorker(page, held.moduleUrl());
    await expect(region.getByRole("alert")).toContainText("could not be shown");
  } finally { held.release(); }
});

for (const action of ["hide", "switch document", "unmount"] as const) {
  test(`${action} while the real pdf.js module is loading prevents a late worker or view`, async ({ page }) => {
    const held = await holdEngineModule(page);
    try {
      const region = await view(page, 612, 792, { anotherDocument: true });
      await held.requested;
      await expect(region.getByRole("status")).toContainText("Drawing");
      if (action === "hide") await page.getByRole("button", { name: "Hide original pages", exact: true }).click();
      else if (action === "switch document") {
        await page.getByRole("button", { name: "Other synthetic document", exact: true }).click();
        await expect(page.getByRole("article", { name: "Selected document", exact: true })).toContainText("Other synthetic document");
        await expect(page.getByLabel("Acknowledge document copy limits", { exact: true })).not.toBeChecked();
      } else await page.getByRole("button", { name: "Unmount documents", exact: true }).click();
      await expect(region).toHaveCount(0);
      held.release();
      await held.continued;
      await noLateWorker(page, held.moduleUrl());
      await expect(region).toHaveCount(0);
    } finally { held.release(); }
  });
}
for (const [name, width, height] of [["just past the bound", 4001, 4001], ["the huge fixture's size", 100000, 100000]] as const) {
  test(`a page ${name} is refused with the alert and no canvas`, async ({ page }) => {
    const region = await view(page, width, height);
    await expect(region.getByRole("alert")).toContainText("could not be shown", { timeout: 15000 });
    await expect(page.getByRole("img", { name: /Original page/ })).toHaveCount(0);
  });
}

test("a synthetic JPX scan renders using the same-origin non-WASM codec", async ({ page }) => {
  const requested = page.waitForResponse(response => new URL(response.url()).pathname === "/pdf-codecs/openjpeg_nowasm_fallback.js");
  await view(page, 256, 256, { bytes: syntheticJpxPdf() });
  expect((await requested).ok()).toBe(true);
  await expect(page.getByRole("img", { name: /Original page 1/ })).toBeVisible();
});

// Spec 103 R6 with a mocked API: bytes that do not match the checksum, or a refused read, produce no file.
for (const [name, reply] of [
  ["the bytes do not match the checksum", "tampered"],
  ["the audit or service fails", 503],
  ["the stored original is missing", 404],
  ["the document was forgotten", 410],
  ["the scope is refused", 403],
] as const) {
  test(`no checksum export is saved when ${name}`, async ({ page }) => {
    await view(page, 612, 792);
    // The viewer's own original read must finish before the reply is replaced.
    await expect(page.getByRole("img", { name: /Original page 1/ })).toBeVisible({ timeout: 15000 });
    await page.route("**/api/v1/documents/*/original", async route => {
      if (reply !== "tampered") return route.fulfill({ status: reply, json: { detail: "Synthetic denial" } });
      const sha256 = createHash("sha256").update(pdf(612, 792)).digest("hex");
      return route.fulfill({ json: { schema_version: 1, document_id: uid(90), current_revision: 1, revision: 1, managed_copy: false, original_base64: Buffer.from("%PDF-tampered").toString("base64"), sha256, download_filename: `${uid(90)}-v1.pdf` } });
    });
    let downloads = 0;
    page.on("download", () => downloads++);
    await page.getByLabel("Acknowledge export copy limits", { exact: true }).check();
    await page.getByRole("button", { name: "Export original with checksum", exact: true }).click();
    await expect(page.getByRole("alert").filter({ hasText: /unavailable|no longer available/ })).toBeVisible();
    expect(downloads).toBe(0);
  });
}

// Spec 104 R4/R6 with a mocked API: an incomplete, changed, forgotten or refused history gives no file.
const snap = (revision: number) => doc({ id: uid(90), revision, can_edit: false, filename: "sized.pdf", content_text: "synthetic", line_count: 1, text_origin: "pdf_text", text_sha256: "d".repeat(64), extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: 1 }], empty_pages: [] } });
const entry = (revision: number) => ({ revision, actor_id: me, operation: revision === 1 ? "uploaded" : "corrected", created_at: "2026-12-01T10:00:00Z", snapshot: snap(revision) });
const historyPage = (after: number, current: number, change: object = {}) => ({ schema_version: 1, document_id: uid(90), current_revision: current, state: "active", items: Array.from({ length: Math.min(25, current - after) }, (_, i) => entry(after + i + 1)), next_cursor: current - after > 25 ? after + 25 : null, ...change });
for (const [name, handler, expected] of [
  ["the second page is refused", (after: number) => (after === 25 ? { status: 503, json: { detail: "Synthetic outage" } } : { json: historyPage(0, 27) }), /unavailable|no longer available/],
  ["the record changed between pages", (after: number) => ({ json: historyPage(after, after === 25 ? 28 : 27) }), /changed while its history was being read/],
  ["the document was forgotten meanwhile", (after: number) => ({ json: { ...historyPage(after, 27), state: "forgotten", items: [], next_cursor: null } }), /forgotten/],
  ["the scope is refused", () => ({ status: 403, json: { detail: "Synthetic denial" } }), /no longer available/],
  ["the history stops short of the open record", (after: number) => ({ json: historyPage(after, 27, after === 25 ? { items: [entry(26)] } : {}) }), /cannot be exported completely|does not match/],
] as const) {
  test(`no history export is saved when ${name}`, async ({ page: browser }) => {
    await view(browser, 612, 792, { revision: 27 });
    await expect(browser.getByRole("img", { name: /Original page 1/ })).toBeVisible({ timeout: 15000 });
    await browser.route("**/api/v1/documents/*/history", async route => route.fulfill(handler((route.request().postDataJSON() as { after: number }).after)));
    let downloads = 0;
    browser.on("download", () => downloads++);
    await browser.getByLabel("Acknowledge export copy limits", { exact: true }).check();
    await browser.getByRole("button", { name: "Export document history", exact: true }).click();
    await expect(browser.getByRole("alert").filter({ hasText: expected }).or(browser.getByRole("status").filter({ hasText: expected }))).toBeVisible();
    expect(downloads).toBe(0);
  });
}
