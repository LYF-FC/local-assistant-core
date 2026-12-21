import { expect, test, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { lstatSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";

// Spec 119 positive real-stack case: the actual "File original" action for a copy-restricted PDF, on a disposable
// BUTLER_ENV=family_alpha stack with one marked local bind mount, the real PDF worker, the real filing worker and the
// restricted runtime role. Two phases, each its own recorded test, started only by scripts/original-filing-browser/run.sh:
//   file    upload the synthetic restricted PDF, the real worker reports it `encrypted`, refusals, File original, the real
//           folder worker files it, the copy equals the upload, the same request replays without a second write;
//   restart run.sh has stopped and started the whole stack (database included); a fresh sign-in finds the same receipt,
//           the same file and the same unchanged original.
// Synthetic data only. No step may skip: a missing prerequisite throws and verify_report.py rejects a skip.
const need = (name: string): string => { const v = process.env[name]; if (!v) throw new Error(`${name} is required: start this through scripts/original-filing-browser/run.sh`); return v; };
const PHASE = need("S119_PHASE"), RUN = need("S119_RUN"), DEST = need("S119_DESTINATION"), ROOT_ID = need("S119_ROOT_ID"), HEAD = need("S119_HEAD");
const PDF_PATH = need("S119_PDF"), SHA = need("S119_PDF_SHA256"), SIZE = Number(need("S119_PDF_BYTES"));
const OWNER = "s119-owner", PASSWORD = need("S119_OWNER_PASSWORD"), TITLE = "Spec 119 synthetic restricted original", SCOPE = "household_shared";
const EVIDENCE = join(RUN, "evidence.json");
const TITLES = {
  file: "File original: encrypted upload, exact consent, real folder worker, unchanged bytes, replay on family_alpha",
  restart: "File original: after a full stack restart the receipt, the filed copy and the original are unchanged on family_alpha",
} as const;
const nav = (page: Page) => page.getByRole("navigation", { name: "Local records" });
const sha = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

type Entry = { path: string; size: number; sha256: string; inode: number; links: number };
/** Everything the folder worker may have written: the marker, lock, authority file and .evidence proofs are not filings. */
function filed(root: string): { files: Entry[]; evidence: string[]; other: string[] } {
  const files: Entry[] = [], evidence: string[] = [], other: string[] = [];
  const walk = (dir: string) => {
    for (const item of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, item.name), rel = relative(root, full);
      if (item.name === ".evidence" && dir === root) { for (const e of readdirSync(full)) evidence.push(e); continue; }
      if (dir === root && item.name.startsWith(".butler-")) { other.push(rel); continue; }
      if (item.isDirectory()) walk(full);
      else if (item.isFile()) { const st = lstatSync(full), bytes = readFileSync(full); files.push({ path: rel, size: bytes.length, sha256: sha(bytes), inode: st.ino, links: st.nlink }); }
      else other.push(`${rel} (not a regular file)`);
    }
  };
  walk(root);
  return { files, evidence, other };
}
const remember = (): Record<string, any> => { try { return JSON.parse(readFileSync(EVIDENCE, "utf8")); } catch { return {}; } };
const note = (name: string, value: unknown) => { const all = remember(); all[name] = value; writeFileSync(EVIDENCE, JSON.stringify(all, null, 2)); };

async function login(page: Page): Promise<string> {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(OWNER);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  const login = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const response = await login; expect(response.status()).toBe(200);
  const csrf = (await response.json()).csrf_token as string; expect(csrf).toMatch(/\S{16,}/);
  await expect(nav(page)).toBeVisible();
  await nav(page).getByRole("button", { name: "Documents", exact: true }).click();
  await page.getByLabel("Document scope", { exact: true }).selectOption(SCOPE);
  await expect(page.getByRole("button", { name: "Reload documents", exact: true })).toBeEnabled();
  return csrf;
}
const post = (page: Page, path: string, payload: object, csrf: string) => page.evaluate(async ([p, data, token]) => {
  const r = await fetch(p as string, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF-Token": token as string }, body: JSON.stringify(data) });
  return { status: r.status, json: await r.json().catch(() => null) };
}, [path, payload, csrf] as const);
const requestBody = (documentId: string, revision: number, over: Record<string, unknown> = {}) => ({
  scope: SCOPE, document_id: documentId, expected_document_revision: revision, acknowledge_local_folder: true, acknowledge_unchanged_original: true,
  consent: { acknowledge_exact_original: true, source_sha256: SHA, source_byte_size: SIZE, relative_path: `invoices/originals/${documentId}.pdf`, folder_root_id: ROOT_ID, ...over },
});

if (PHASE === "file") test(TITLES.file, async ({ page }, testInfo) => {
  const original = readFileSync(PDF_PATH);
  expect(original.length).toBe(SIZE); expect(sha(original)).toBe(SHA);
  expect(original.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  expect(original.includes(Buffer.from("/Encrypt"))).toBe(true);
  const empty = filed(DEST);
  note("run", { head: HEAD, environment: "family_alpha", pdf: { sha256: SHA, bytes: SIZE }, rootId: ROOT_ID, destinationBefore: empty });
  expect(empty.files).toEqual([]); expect(empty.other.sort()).toContain(".butler-filing-pilot-root-v1");
  const csrf = await login(page);

  let row: any;
  await test.step("upload the synthetic restricted PDF; the real PDF worker reports it encrypted", async () => {
    await page.getByRole("button", { name: "Upload document", exact: true }).click();
    await page.getByLabel("Document title", { exact: true }).fill(TITLE);
    await page.getByLabel("Original file", { exact: true }).setInputFiles({ name: "synthetic-restricted.pdf", mimeType: "application/pdf", buffer: original });
    const upload = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/documents" && r.request().method() === "POST");
    await page.getByRole("button", { name: "Save document", exact: true }).click();
    const response = await upload; expect(response.status()).toBe(201);
    row = await response.json();
    expect(row.extraction.status).toBe("encrypted"); // the answer of the real worker, not an assumption of this test
    expect(row.content_text).toBe("");
    expect(row.sha256).toBe(SHA); expect(row.byte_size).toBe(SIZE); expect(row.reviewed).toBe(false); expect(row.scope).toBe(SCOPE);
    note("document", { id: row.id, revision: row.revision, sha256: row.sha256, byte_size: row.byte_size, extraction: row.extraction.status });
    await expect(page.getByRole("form", { name: "Upload document form" })).toHaveCount(0);
    await page.getByRole("button", { name: TITLE, exact: true }).click();
    await expect(page.getByRole("region", { name: "PDF extraction", exact: true })).toBeVisible();
  });

  const panel = page.getByRole("region", { name: "File original", exact: true });
  const button = panel.getByRole("button", { name: "File original", exact: true });
  const exact = panel.getByLabel(/I authorize writing one unchanged copy/), limits = panel.getByLabel(/I understand this consent is used once/);
  const path = `invoices/originals/${row?.id}.pdf`;
  await test.step("the panel names the exact original, derived path and marked root; nothing is filed yet", async () => {
    await expect(panel).toContainText("does not read, extract, convert or change anything");
    await expect(panel).toContainText(path); await expect(panel).toContainText(ROOT_ID);
    await expect(panel).toContainText(SHA); await expect(panel).toContainText(`${SIZE} bytes`);
    await expect(panel).toContainText("No original has been filed or requested for this version");
    await expect(button).toBeDisabled();
    await exact.check(); await expect(button).toBeDisabled();
    await exact.uncheck(); await limits.check(); await expect(button).toBeDisabled();
    await limits.uncheck();
  });

  await test.step("direct refusals before consent record nothing and write nothing", async () => {
    expect((await post(page, "/api/v1/filing/request-original", requestBody(row.id, row.revision, { source_sha256: "0".repeat(64) }), csrf)).status).toBe(409);
    expect((await post(page, "/api/v1/filing/request-original", requestBody(row.id, row.revision, { folder_root_id: "00000000-0000-4000-8000-000000000000" }), csrf)).status).toBe(409);
    expect((await post(page, "/api/v1/filing/request-original", requestBody(row.id, row.revision + 1), csrf)).status).toBe(409);
    expect((await post(page, "/api/v1/filing/request-original", { ...requestBody(row.id, row.revision), consent: undefined }, csrf)).status).toBe(422);
    const listed = await post(page, "/api/v1/filing/query", { scope: SCOPE, state: "all", document_id: row.id }, csrf);
    expect(listed.json.items).toEqual([]);
    const after = filed(DEST); note("destinationAfterRefusals", after);
    expect(after.files).toEqual([]); expect(after.evidence).toEqual([]);
  });

  let filingId = "";
  await test.step("tick both acknowledgements and press File original: POST /api/v1/filing/request-original succeeds", async () => {
    await exact.check(); await limits.check();
    await expect(button).toBeEnabled();
    const created = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/filing/request-original");
    await button.click();
    const response = await created;
    expect(response.status()).toBe(201);
    expect(response.request().postDataJSON()).toEqual(requestBody(row.id, row.revision)); // the browser sent exactly the record it showed
    const made = await response.json();
    expect(made.replayed).toBe(false); expect(made.filing.destination).toBe("local_folder");
    expect(made.filing.document_id).toBe(row.id); expect(made.filing.source_revision).toBe(row.revision);
    expect(made.filing.state).toBe("pending"); expect(made.filing.attempts).toBe(0);
    filingId = made.filing.id;
    note("filing", { id: filingId, stateAtRequest: made.filing.state });
    await expect(panel.getByRole("status", { name: /^Original filing receipt/ }).first()).toContainText(/Waiting, not started|Attempt in progress|Filed/);
  });

  await test.step("the separate folder worker files it; the page shows the receipt", async () => {
    // The API only records the request; the worker (every 5 s) writes the file and this page polls the status.
    await expect(panel.getByRole("status", { name: /^Original filing receipt/ }).first()).toContainText("Filed: one unchanged copy of the original PDF is in the marked folder", { timeout: 150_000 });
    // The receipt renders the folder label then the path (folderPath in src/filing-reasons.ts): "Pilot folder / <path>".
    await expect(panel.getByRole("status", { name: `Original filing receipt ${filingId.slice(0, 8)}` })).toContainText(`Copy: Pilot folder / ${path}`);
    await panel.getByRole("button", { name: /^Show filing history/ }).first().click();
    await expect(panel.getByRole("list", { name: /^Filing history/ })).toContainText("filed");
    await expect(button).toHaveCount(0); await expect(panel).toContainText("already exists");
  });

  let entry: Entry;
  await test.step("the worker result and the copy: one file, byte for byte the upload", async () => {
    const result = filed(DEST); note("destinationAfterFiling", result);
    expect(result.files).toHaveLength(1);
    [entry] = result.files;
    expect(entry.path).toBe(path);
    expect(entry.size).toBe(SIZE); expect(entry.sha256).toBe(SHA);
    expect(readFileSync(join(DEST, entry.path)).equals(original)).toBe(true);
    expect(entry.links).toBeGreaterThanOrEqual(2); // published by link(2) from its evidence file, never copied over another name
    expect(result.evidence.length).toBeGreaterThanOrEqual(1);
    const listed = (await post(page, "/api/v1/filing/query", { scope: SCOPE, state: "all", document_id: row.id }, csrf)).json;
    expect(listed.items).toHaveLength(1);
    const f = listed.items[0];
    expect(f.id).toBe(filingId); expect(f.state).toBe("filed"); expect(f.destination).toBe("local_folder");
    expect(f.attempts).toBeGreaterThanOrEqual(1); expect(f.resolved_at).toBeTruthy(); expect(f.scrubbed).toBe(false);
    note("filingAfterFiling", f);
  });

  await test.step("the stored original is unchanged and still not readable as text", async () => {
    const read = (await post(page, `/api/v1/documents/${row.id}/read`, { scope: SCOPE }, csrf));
    expect(read.status).toBe(200);
    expect(read.json.sha256).toBe(SHA); expect(read.json.byte_size).toBe(SIZE); expect(read.json.revision).toBe(row.revision);
    expect(read.json.extraction.status).toBe("encrypted"); expect(read.json.content_text).toBe(""); expect(read.json.reviewed).toBe(false);
  });

  await test.step("asking again replays the request and writes nothing new", async () => {
    const again = await post(page, "/api/v1/filing/request-original", requestBody(row.id, row.revision), csrf);
    expect(again.status).toBe(200); expect(again.json.replayed).toBe(true); expect(again.json.filing.id).toBe(filingId);
    const result = filed(DEST);
    expect(result.files).toEqual([entry]); // same name, bytes, inode and link count: no second or replaced file
    await testInfo.attach("destination-after.json", { body: JSON.stringify(result, null, 2), contentType: "application/json" });
  });
});

if (PHASE === "restart") test(TITLES.restart, async ({ page }, testInfo) => {
  const original = readFileSync(PDF_PATH);
  expect(sha(original)).toBe(SHA);
  const before = remember();
  const documentId: string = before.document?.id, filingId: string = before.filing?.id;
  const entry: Entry = before.destinationAfterFiling?.files?.[0];
  expect(documentId, "the file phase left its evidence").toBeTruthy(); expect(filingId).toBeTruthy(); expect(entry).toBeTruthy();
  const path = `invoices/originals/${documentId}.pdf`;
  const csrf = await login(page); // a fresh sign-in on the restarted stack

  await test.step("the filed copy in the marked folder is the same file, untouched by the restart", async () => {
    const result = filed(DEST); note("destinationAfterRestart", result);
    expect(result.files).toEqual([entry]); // same path, size, SHA-256, inode and link count
    expect(readFileSync(join(DEST, entry.path)).equals(original)).toBe(true);
  });

  const panel = page.getByRole("region", { name: "File original", exact: true });
  await test.step("the receipt is durable: the page shows the same filed request after the restart", async () => {
    await page.getByRole("button", { name: TITLE, exact: true }).click();
    await expect(panel).toBeVisible();
    const receipt = panel.getByRole("status", { name: `Original filing receipt ${filingId.slice(0, 8)}` });
    await expect(receipt).toContainText("Filed: one unchanged copy of the original PDF is in the marked folder");
    await expect(receipt).toContainText(`Copy: Pilot folder / ${path}`);
    await expect(panel).toContainText(filingId);
    await expect(panel.getByRole("button", { name: "File original", exact: true })).toHaveCount(0);
    await expect(panel).toContainText("already exists");
    await panel.getByRole("button", { name: /^Show filing history/ }).first().click();
    await expect(panel.getByRole("list", { name: /^Filing history/ })).toContainText("filed");
  });

  await test.step("the stored record, the original and a repeated request after the restart", async () => {
    const listed = (await post(page, "/api/v1/filing/query", { scope: SCOPE, state: "all", document_id: documentId }, csrf)).json;
    expect(listed.items).toHaveLength(1);
    expect(listed.items[0].id).toBe(filingId); expect(listed.items[0].state).toBe("filed"); expect(listed.items[0].attempts).toBe(before.filingAfterFiling.attempts);
    const read = await post(page, `/api/v1/documents/${documentId}/read`, { scope: SCOPE }, csrf);
    expect(read.status).toBe(200);
    expect(read.json.sha256).toBe(SHA); expect(read.json.byte_size).toBe(SIZE); expect(read.json.revision).toBe(before.document.revision);
    expect(read.json.extraction.status).toBe("encrypted");
    const again = await post(page, "/api/v1/filing/request-original", requestBody(documentId, before.document.revision), csrf);
    expect(again.status).toBe(200); expect(again.json.replayed).toBe(true); expect(again.json.filing.id).toBe(filingId);
    const result = filed(DEST);
    expect(result.files).toEqual([entry]); // the replay wrote nothing
    await testInfo.attach("destination-after-restart.json", { body: JSON.stringify(result, null, 2), contentType: "application/json" });
  });
});
