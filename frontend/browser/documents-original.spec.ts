import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { doc, documentPage, me, uid } from "../src/test-support/attention";

// Spec 078 R6 with the real pdf.js and a mocked API: a page is either drawn with something visible or refused with the
// "could not be shown" alert. Synthetic one-page PDFs with one 14 pt line of Helvetica.
function pdf(width: number, height: number): Buffer {
  const stream = "BT /F1 14 Tf 72 720 Td (Synthetic page-size test) Tj ET".replace("72 720", `72 ${Math.min(720, height - 72)}`);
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

async function view(page: Page, width: number, height: number) {
  const bytes = pdf(width, height), sha256 = createHash("sha256").update(bytes).digest("hex");
  const row = doc({ id: uid(90), revision: 1, owner_id: me, title: "Synthetic sized page", filename: "sized.pdf", sha256, byte_size: bytes.length, content_text: "synthetic", line_count: 1, text_origin: "pdf_text", text_sha256: "d".repeat(64), extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: 1 }], empty_pages: [] } });
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/documents/query") return route.fulfill({ json: { ...documentPage([{ ...row, content_text: undefined }]), filters: route.request().postDataJSON() } });
    if (path.endsWith("/read")) return route.fulfill({ json: row });
    if (path.endsWith("/original")) return route.fulfill({ json: { schema_version: 1, document_id: row.id, current_revision: 1, revision: 1, managed_copy: false, original_base64: bytes.toString("base64"), sha256, download_filename: `${row.id}-v1.pdf` } });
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
    });
  }
}
for (const [name, width, height] of [["just past the bound", 4001, 4001], ["the huge fixture's size", 100000, 100000]] as const) {
  test(`a page ${name} is refused with the alert and no canvas`, async ({ page }) => {
    const region = await view(page, width, height);
    await expect(region.getByRole("alert")).toContainText("could not be shown", { timeout: 15000 });
    await expect(page.getByRole("img", { name: /Original page/ })).toHaveCount(0);
  });
}
