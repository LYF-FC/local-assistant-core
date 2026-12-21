import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { doc, documentPage, me, stamp, uid } from "../src/test-support/attention";

// Spec 119 in a real browser with a mocked API: the "File original" panel for a copy-restricted (encrypted) PDF. It shows
// what the page sends and how it words the answer; the real filing, the database seal and the worker are proved by the
// backend and PostgreSQL tests, and by the recorded Mini case. Synthetic data only.
const ROOT = "44444444-4444-4444-8444-444444444444", SHA = "ab".repeat(32);
const DOC = uid(119), SIZE = 2048;
// A copy-restricted PDF has no text: its text hash is the SHA-256 of the empty string.
const EMPTY_TEXT_SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
const extraction = (status: string) => ({ engine: "poppler-text-v1", version: "25.03.0", status, pages: status === "ready" ? 1 : 0, page_spans: status === "ready" ? [{ page: 1, start_line: 1, end_line: 1 }] : [], empty_pages: [] });

type Server = { calls: string[]; bodies: Record<string, any>; filing: any[]; advertise: boolean; refuse: number | null; status: string };
function filingRow(state: string, reason: string | null, attempts: number, request = 1, change: object = {}) {
  const done = ["filed", "failed", "cancelled"].includes(state);
  return { id: uid(1190 + request), document_id: DOC, owner_id: me, scope: "member_a_private", destination: "local_folder", state, revision: 1 + attempts, plan_revision: request, source_revision: 1, attempts, next_attempt_at: done ? null : stamp, resolved_at: done ? stamp : null, reason, created_at: stamp, updated_at: stamp, scrubbed: false, ...change };
}
async function open(page: Page, options: Partial<Server> = {}) {
  const s: Server = { calls: [], bodies: {}, filing: [], advertise: true, refuse: null, status: "encrypted", ...options };
  const ready = () => s.status === "ready";
  const row = () => doc({ id: DOC, revision: 1, title: "Synthetic restricted PDF", filename: "restricted.pdf", sha256: SHA, byte_size: SIZE, content_text: ready() ? "synthetic" : "", line_count: ready() ? 1 : 0, text_origin: "pdf_text", text_sha256: ready() ? "d".repeat(64) : EMPTY_TEXT_SHA, reviewed: false, extraction: extraction(s.status) } as any);
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname, name = path.replace("/api/v1/", "");
    s.calls.push(name);
    if (route.request().method() === "POST" && route.request().postData()) s.bodies[name] = route.request().postDataJSON();
    if (path === "/api/v1/documents/query") return route.fulfill({ json: { ...documentPage([{ ...row(), content_text: undefined }]), filters: route.request().postDataJSON() } });
    if (path.endsWith("/read")) return route.fulfill({ json: row() });
    if (name === "filing/query") return route.fulfill({ json: { schema_version: 1, checked_at: stamp, owner_id: me, scope: "member_a_private", state: "all", items: s.filing, next_cursor: null, notice: "Each record names its destination.", ...(s.advertise ? { local_folder_available: true, local_folder_alpha: { root_id: ROOT } } : {}) } });
    if (name === "filing/request-original") {
      if (s.refuse) return route.fulfill({ status: s.refuse, json: { detail: "refused" } });
      const created = filingRow("pending", null, 0, s.filing.length + 1);
      s.filing = [created, ...s.filing];
      return route.fulfill({ status: 201, json: { schema_version: 1, replayed: false, filing: created } });
    }
    if (name === "filing/history") return route.fulfill({ json: { schema_version: 1, execution_id: s.bodies[name].execution_id, items: [{ revision: 1, operation: "requested", recorded_at: stamp, snapshot: null }], next_cursor: null } });
    if (name === "filing/cancel") { s.filing = s.filing.map(f => f.id === s.bodies[name].execution_id ? filingRow("cancelled", "cancelled_by_owner", 0, f.plan_revision) : f); return route.fulfill({ json: { schema_version: 1, filing: s.filing[0] } }); }
    return route.fulfill({ status: 404, json: { detail: "Unexpected request" } });
  });
  await page.goto("/test-harness/documents.html");
  await page.getByRole("button", { name: "Synthetic restricted PDF", exact: true }).click();
  return s;
}
const panel = (page: Page) => page.getByRole("region", { name: "File original", exact: true });
const count = (s: Server, name: string) => s.calls.filter(c => c === name).length;

test("the panel offers one explicit action, gated by two acknowledgements, and sends exactly the consent", async ({ page }) => {
  const s = await open(page);
  const p = panel(page);
  await expect(p).toContainText("does not read, extract, convert or change anything");
  await expect(p).toContainText(`invoices/originals/${DOC}.pdf`);
  await expect(p).toContainText(SHA);
  const button = p.getByRole("button", { name: "File original", exact: true });
  await expect(button).toBeDisabled();
  await p.getByLabel(/I authorize writing one unchanged copy/).check();
  await expect(button).toBeDisabled();
  await p.getByLabel(/I understand this consent is used once/).check();
  await expect(button).toBeEnabled();
  expect(count(s, "filing/request-original")).toBe(0);
  await button.click();
  await expect(p.getByRole("status", { name: /Original filing receipt/ })).toContainText("Waiting, not started");
  expect(s.bodies["filing/request-original"]).toEqual({
    scope: "member_a_private", document_id: DOC, expected_document_revision: 1, acknowledge_local_folder: true, acknowledge_unchanged_original: true,
    consent: { acknowledge_exact_original: true, source_sha256: SHA, source_byte_size: SIZE, relative_path: `invoices/originals/${DOC}.pdf`, folder_root_id: ROOT },
  });
  // Nothing of the invoice journey or of extraction ran, and the same request is not offered again.
  expect(s.calls.filter(c => c.startsWith("invoices/") || c.endsWith("/extract") || c === "filing/request")).toEqual([]);
  await expect(button).toHaveCount(0);
  await expect(p).toContainText("already exists");
  // A later status read shows the filed copy with the honest limits.
  s.filing = [filingRow("filed", null, 1)];
  await p.getByRole("button", { name: "Refresh filing status", exact: true }).click();
  await expect(p.getByRole("status", { name: /Original filing receipt/ })).toContainText("Filed: one unchanged copy");
  await expect(p).toContainText("forgetting the document cannot recall the copy");
  expect(count(s, "filing/request-original")).toBe(1);
});

test("an unstarted request can be cancelled, and the ended request is never revived: a fresh one is offered", async ({ page }) => {
  const s = await open(page, { filing: [filingRow("pending", null, 0)] });
  const p = panel(page);
  await expect(p.getByRole("button", { name: "File original", exact: true })).toHaveCount(0);
  await p.getByRole("button", { name: /Cancel unstarted filing/ }).click();
  await expect(p).toContainText("Unstarted request cancelled");
  await expect(p.getByRole("status", { name: /Original filing receipt/ })).toContainText("Not filed (cancelled)");
  await expect(p).toContainText("never revived");
  await p.getByLabel(/I authorize writing one unchanged copy/).check();
  await p.getByLabel(/I understand this consent is used once/).check();
  await p.getByRole("button", { name: "File original", exact: true }).click();
  await expect(p.getByRole("status", { name: /Original filing receipt/ })).toHaveCount(2);
  expect(count(s, "filing/request-original")).toBe(1);
});

test("a stale authority is shown as ended, and a refusal says nothing was requested", async ({ page }) => {
  const s = await open(page, { filing: [filingRow("cancelled", "authority_expired", 0)], refuse: 409 });
  const p = panel(page);
  await expect(p.getByRole("status", { name: /Original filing receipt/ })).toContainText("Not filed (cancelled)");
  await expect(p).toContainText("folder write authorization that no longer holds");
  await p.getByLabel(/I authorize writing one unchanged copy/).check();
  await p.getByLabel(/I understand this consent is used once/).check();
  await p.getByRole("button", { name: "File original", exact: true }).click();
  await expect(p.getByRole("alert")).toContainText("Nothing was requested or written");
  expect(count(s, "filing/request-original")).toBe(1);
  await expect(p.getByLabel(/I authorize writing one unchanged copy/)).not.toBeChecked();
});

test("without a marked folder on the server nothing is offered", async ({ page }) => {
  const s = await open(page, { advertise: false });
  const p = panel(page);
  await expect(p).toContainText("not set up for this installation");
  await expect(p.getByRole("button", { name: "File original", exact: true })).toHaveCount(0);
  expect(count(s, "filing/request-original")).toBe(0);
});

test("a document that is not copy-restricted never gets the panel", async ({ page }) => {
  const s = await open(page, { status: "ready" });
  await expect(page.getByRole("region", { name: "PDF extraction", exact: true })).toBeVisible();
  await expect(panel(page)).toHaveCount(0);
  expect(count(s, "filing/query")).toBe(0);
});
