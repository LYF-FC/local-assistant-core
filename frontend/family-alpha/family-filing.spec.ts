import { expect, test, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { lstatSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";

// Spec 117 browser case: the Spec 114 synthetic case (one synthetic PDF over 128 KiB given by run.sh --pdf, hash not listed anywhere),
// replayed against a disposable stack that runs as BUTLER_ENV=family_alpha on the restricted runtime role:
// Home -> binary upload -> review and plan -> refusals before consent -> separate exact consent -> the actual folder
// worker files it -> the copy in the marked bind mount equals the upload -> the same request again replays.
// Started only by scripts/family-alpha-browser/run.sh, which marks the folder, seeds the users, activates writes and
// exports S117_*. Synthetic data only. No step may skip: a missing prerequisite throws and verify_report.py rejects a skip.
const need = (name: string): string => { const v = process.env[name]; if (!v) throw new Error(`${name} is required: start this through scripts/family-alpha-browser/run.sh`); return v; };
const PDF_PATH = need("S117_PDF"), DEST = need("S117_DESTINATION"), ROOT_ID = need("S117_ROOT_ID"), RUN = need("S117_RUN"), HEAD = need("S117_HEAD");
const SHA = need("S117_PDF_SHA256"), SIZE = Number(need("S117_PDF_BYTES"));
const OWNER = "s117-owner", PASSWORD = need("S117_OWNER_PASSWORD");
const TITLE = "Spec 117 synthetic alpha invoice";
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

test("Home to binary upload, review, refusal before consent, separate exact consent, a worker filing that equals the upload, and replay on family_alpha", async ({ page }, testInfo) => {
  const original = readFileSync(PDF_PATH);
  expect(original.length).toBe(SIZE); expect(sha(original)).toBe(SHA);
  expect(original.length).toBeGreaterThan(128 * 1024); // the binary upload path, not the old 128 KiB text path
  const evidence: Record<string, unknown> = { head: HEAD, environment: "family_alpha", pdf: { sha256: SHA, bytes: SIZE }, rootId: ROOT_ID };
  const note = (name: string, value: unknown) => { evidence[name] = value; writeFileSync(join(RUN, "evidence.json"), JSON.stringify(evidence, null, 2)); };
  let csrf = "";

  await test.step("the destination is marked and empty before anything is requested", async () => {
    const before = filed(DEST);
    note("destinationBefore", before);
    expect(before.files).toEqual([]); expect(before.other.sort()).toContain(".butler-filing-pilot-root-v1");
  });

  await test.step("sign in and start from Home", async () => {
    await page.goto("/");
    await page.getByLabel("Username", { exact: true }).fill(OWNER);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    const login = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    const response = await login; expect(response.status()).toBe(200);
    csrf = (await response.json()).csrf_token; expect(csrf).toMatch(/\S{16,}/);
    await expect(nav(page)).toBeVisible();
    await expect(nav(page).getByRole("button", { name: "Home", exact: true })).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("region", { name: "Home dashboard", exact: true })).toBeVisible();
  });

  let documentId = "";
  await test.step("upload the PDF as raw bytes from Documents", async () => {
    await nav(page).getByRole("button", { name: "Documents", exact: true }).click();
    await page.getByLabel("Document scope", { exact: true }).selectOption("household_shared");
    await expect(page.getByRole("button", { name: "Reload documents", exact: true })).toBeEnabled();
    await page.getByRole("button", { name: "Upload document", exact: true }).click();
    await page.getByLabel("Document title", { exact: true }).fill(TITLE);
    await page.getByLabel("Original file", { exact: true }).setInputFiles({ name: "synthetic-alpha-invoice.pdf", mimeType: "application/pdf", buffer: original });
    const upload = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/documents/upload" && r.request().method() === "POST");
    await page.getByRole("button", { name: "Save document", exact: true }).click();
    const response = await upload; expect(response.status()).toBe(201);
    expect(response.request().headers()["content-type"]).toBe("application/pdf");
    expect((await response.request().allHeaders())["content-length"]).toBe(String(SIZE));
    const row = await response.json();
    expect(row.byte_size).toBe(SIZE); expect(row.sha256).toBe(SHA); expect(row.reviewed).toBe(false);
    expect(row.extraction.status).toBe("ready");
    documentId = row.id; note("document", { id: row.id, sha256: row.sha256, byte_size: row.byte_size, extraction: row.extraction.status });
  });

  await test.step("review the document, accept the invoice fields and approve the plan (no file is written)", async () => {
    await page.getByRole("button", { name: TITLE, exact: true }).click();
    await page.getByRole("button", { name: "Correct and review", exact: true }).click();
    await page.getByRole("form", { name: "Correct document form", exact: true }).getByRole("checkbox").check();
    await page.getByRole("button", { name: "Save document", exact: true }).click();
    await page.getByRole("button", { name: TITLE, exact: true }).click();
    await page.getByRole("button", { name: "Load invoice review", exact: true }).click();
    await page.getByRole("button", { name: "Prepare invoice candidates", exact: true }).click();
    for (const [name, line] of [["Issuer", 1], ["Invoice number", 2], ["Issue date", 3], ["Total", 5], ["Currency", 6]] as const)
      await page.getByRole("button", { name: `Use ${name} candidate at line ${line}`, exact: true }).click();
    await expect(page.getByLabel("Due date decision", { exact: true })).toHaveValue("unknown");
    await page.getByLabel("I compared these fields with the original and accept the confirmed/unknown decisions.", { exact: true }).check();
    await page.getByRole("button", { name: "Save invoice field review", exact: true }).click();
    const plan = page.getByRole("region", { name: "Invoice filing plan", exact: true });
    await plan.getByRole("button", { name: "Suggest filing plan", exact: true }).click();
    await expect(plan).toContainText("Plan status: proposed");
    await expect(page.getByRole("region", { name: "Synthetic filing execution", exact: true })).toHaveCount(0); // a plan alone offers no filing
    await plan.getByLabel("I approve only this saved plan; no filing or future execution is authorized.", { exact: true }).check();
    await plan.getByLabel("I understand duplicate hints do not verify destination collisions.", { exact: true }).check();
    await plan.getByRole("button", { name: "Approve filing plan only", exact: true }).click();
    await expect(plan).toContainText("Plan status: approved");
  });

  const panel = page.getByRole("region", { name: "Synthetic filing execution", exact: true });
  const pilot = panel.getByRole("group", { name: "Write one synthetic test PDF into the pilot folder", exact: true });
  const alpha = panel.getByRole("group", { name: "File this exact reviewed PDF (family alpha)", exact: true });
  let body: Record<string, unknown> = {}, consent: Record<string, unknown> = {};
  await test.step("the panel names the exact record and root, and nothing is filed yet", async () => {
    await expect(panel).toBeVisible();
    await panel.getByRole("button", { name: "Refresh filing status", exact: true }).click();
    await expect(panel).toContainText("No filing requested for this document");
    await expect(pilot).toBeVisible(); await expect(alpha).toBeVisible();
    await expect(alpha).toContainText(ROOT_ID); await expect(alpha).toContainText(SHA); await expect(alpha).toContainText(`${SIZE} bytes`);
    const text = (await panel.innerText()).replace(/\s+/g, " ");
    const revisions = { source: Number(/source revision (\d+)/.exec(text)?.[1]), review: Number(/review revision (\d+)/.exec(text)?.[1]) };
    expect(revisions.source).toBeGreaterThan(0); expect(revisions.review).toBeGreaterThan(0);
    const path = /(invoices\/[^\s]+\.pdf)/.exec(await alpha.innerText())?.[1]; expect(path, "the approved plan path is shown in the consent").toBeTruthy();
    body = { scope: "household_shared", document_id: documentId, expected_document_revision: revisions.source, expected_review_revision: revisions.review, destination: "local_folder", acknowledge_local_folder: true, acknowledge_exact_plan: true };
    consent = { acknowledge_exact_pdf: true, source_sha256: SHA, source_byte_size: SIZE, relative_path: path, folder_root_id: ROOT_ID };
    note("plan", { relative_path: path, revisions });
  });

  const post = (page_: Page, payload: object) => page_.evaluate(async ([token, data]) => {
    const r = await fetch("/api/v1/filing/request", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF-Token": token as string }, body: JSON.stringify(data) });
    return { status: r.status, json: await r.json().catch(() => null) };
  }, [csrf, payload] as const);

  await test.step("refusal before consent: no consent, a wrong consent, the synthetic destination, an unticked consent", async () => {
    // 1. The pilot offer carries no alpha consent, and this PDF's hash is on no list (the list is empty on family_alpha).
    for (const box of await pilot.getByRole("checkbox").all()) await box.check();
    const refusal = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/filing/request");
    await pilot.getByRole("button", { name: "Write synthetic PDF to pilot folder", exact: true }).click();
    const refused = await refusal; expect(refused.status()).toBe(422);
    expect(refused.request().postDataJSON().alpha_consent).toBeUndefined();
    await expect(panel.getByRole("alert")).toContainText("Nothing was requested or written");
    // 2. A direct request without the consent, and ones whose consent names other bytes or another root, are refused.
    expect((await post(page, body)).status).toBe(422);
    expect((await post(page, { ...body, alpha_consent: { ...consent, source_sha256: "0".repeat(64) } })).status).toBe(409);
    expect((await post(page, { ...body, alpha_consent: { ...consent, folder_root_id: "00000000-0000-4000-8000-000000000000" } })).status).toBe(409);
    // 3. Spec 117 row 6: the family install has no synthetic destination, whatever the page still renders.
    const simulated = await post(page, { scope: "household_shared", document_id: documentId, expected_document_revision: body.expected_document_revision, expected_review_revision: body.expected_review_revision, destination: "synthetic", acknowledge_synthetic_destination: true, acknowledge_exact_plan: true });
    expect(simulated.status).toBe(422);
    // 4. The consent button stays disabled until both of its own boxes are ticked.
    const send = alpha.getByRole("button", { name: "File this exact reviewed PDF", exact: true });
    await expect(send).toBeDisabled();
    await alpha.getByRole("checkbox").nth(0).check(); await expect(send).toBeDisabled();
    await alpha.getByRole("checkbox").nth(0).uncheck(); await alpha.getByRole("checkbox").nth(1).check(); await expect(send).toBeDisabled();
    await alpha.getByRole("checkbox").nth(0).uncheck(); await alpha.getByRole("checkbox").nth(1).uncheck();
    // Nothing was recorded and nothing reached the folder.
    await panel.getByRole("button", { name: "Refresh filing status", exact: true }).click();
    await expect(panel).toContainText("No filing requested for this document");
    const after = filed(DEST); note("destinationAfterRefusals", after);
    expect(after.files).toEqual([]); expect(after.evidence).toEqual([]);
  });

  let entry: Entry;
  await test.step("give the separate exact consent; the folder worker files it", async () => {
    await alpha.getByRole("checkbox").nth(0).check(); await alpha.getByRole("checkbox").nth(1).check();
    const send = alpha.getByRole("button", { name: "File this exact reviewed PDF", exact: true });
    await expect(send).toBeEnabled();
    const created = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/filing/request");
    await send.click();
    const response = await created; expect(response.ok()).toBe(true);
    expect(response.request().postDataJSON()).toEqual({ ...body, alpha_consent: consent }); // the browser sent exactly the record it showed
    const made = await response.json(); expect(made.replayed).toBe(false); expect(made.filing.destination).toBe("local_folder");
    note("filing", { id: made.filing.id, stateAtRequest: made.filing.state });
    // The API only records the request; the separate worker (every 5 s) writes the file, and this page polls the status.
    await expect(panel).toContainText("Filed: one synthetic test PDF published in the pilot folder", { timeout: 150_000 });
    await expect(panel.getByRole("button", { name: /^Show filing history/ })).toHaveCount(1);
    await panel.getByRole("button", { name: /^Show filing history/ }).first().click();
    await expect(panel.getByRole("list", { name: /^Filing history/ })).toContainText("filed");
  });

  await test.step("the copy in the marked folder is byte for byte the uploaded PDF", async () => {
    const result = filed(DEST); note("destinationAfterFiling", result);
    expect(result.files).toHaveLength(1);
    [entry] = result.files;
    expect(entry.size).toBe(SIZE); expect(entry.sha256).toBe(SHA);
    expect(readFileSync(join(DEST, entry.path)).equals(original)).toBe(true);
    expect(entry.path).toMatch(/^invoices\/.+\.pdf$/);
    expect(entry.links).toBeGreaterThanOrEqual(2); // the name was link(2)ed from its evidence file, never copied over another
    expect(result.evidence.length).toBeGreaterThanOrEqual(1);
    await expect(panel.getByRole("status", { name: /^Filing receipt/ }).first()).toContainText(entry.path); // the page names the same path the folder holds
  });

  await test.step("asking again with the same consent replays it and writes nothing new", async () => {
    const again = await post(page, { ...body, alpha_consent: consent });
    expect(again.status).toBe(200); expect(again.json.replayed).toBe(true);
    const result = filed(DEST);
    expect(result.files).toEqual([entry]); // same name, bytes, inode and link count: no second or replaced file
    await testInfo.attach("destination-after.json", { body: JSON.stringify(result, null, 2), contentType: "application/json" });
  });
});
