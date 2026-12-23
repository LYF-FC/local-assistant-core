import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

test.skip(process.env.BUTLER_CARE_BROWSER_TESTS !== "1", "Requires the fresh synthetic care journal phase");

// Spec 121 note import on a phone-sized viewport. Real application, real API, the synthetic accounts and
// journal created by scripts/care-browser-fixtures.py. It runs after care-journal.spec.ts in the same phase
// (see scripts/test-containers.sh) and only adds entries on the day before today and on two fixed past
// dates, so it does not disturb that test. The .docx files are built here from synthetic text.
const PASSWORD = "synthetic-browser-password-only-0123456789";
test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

const journal = (page: Page) => page.getByRole("region", { name: "Childcare journal", exact: true });
const importer = (page: Page) => page.getByRole("region", { name: "Import a note", exact: true });
const previewing = (page: Page) => page.getByRole("region", { name: "Import preview", exact: true });
const timeline = (page: Page) => page.getByRole("region", { name: "Today's timeline", exact: true });

const CRC = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    table[n] = c >>> 0;
  }
  return (data: Buffer) => {
    let crc = 0xffffffff;
    for (const byte of data) crc = table[(crc ^ byte) & 0xff] ^ (crc >>> 8);
    return (crc ^ 0xffffffff) >>> 0;
  };
})();
function zip(files: Record<string, string>): Buffer {
  const parts: Buffer[] = [];
  const central: Buffer[] = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = Buffer.from(text, "utf8");
    const label = Buffer.from(name, "utf8");
    const crc = CRC(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4); local.writeUInt16LE(0x21, 12);
    local.writeUInt32LE(crc, 14); local.writeUInt32LE(data.length, 18); local.writeUInt32LE(data.length, 22); local.writeUInt16LE(label.length, 26);
    const entry = Buffer.alloc(46);
    entry.writeUInt32LE(0x02014b50, 0); entry.writeUInt16LE(20, 4); entry.writeUInt16LE(20, 6); entry.writeUInt16LE(0x21, 14);
    entry.writeUInt32LE(crc, 16); entry.writeUInt32LE(data.length, 20); entry.writeUInt32LE(data.length, 24); entry.writeUInt16LE(label.length, 28); entry.writeUInt32LE(offset, 42);
    parts.push(local, label, data);
    central.push(entry, label);
    offset += local.length + label.length + data.length;
  }
  const directory = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(Object.keys(files).length, 8); end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(directory.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...parts, directory, end]);
}
const escapeXml = (text: string) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
function docx(paragraphs: string[]): Buffer {
  const body = paragraphs.map(p => `<w:p><w:r><w:t>${escapeXml(p)}</w:t></w:r></w:p>`).join("");
  return zip({
    "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>',
    "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>',
    "word/document.xml": `<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${body}</w:body></w:document>`,
  });
}
const file = (paragraphs: string[]) => ({ name: "synthetic-note.docx", mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", buffer: docx(paragraphs) });
// "Yesterday" in the journal's zone, so the lines are in the past whenever the test runs and show after one "Previous day".
const yesterday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(new Date(Date.now() - 24 * 3600 * 1000));
const NOTE = (day: string) => [day, "08:30 bottle 120 ml", "09:10 wet diaper", "12:15 ate carrot and chicken", "05/06/2026", "07:45 vitamin D 2 drops"];

async function signIn(page: Page, slug: string): Promise<string> {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(slug);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  return (await (await response).json()).csrf_token;
}
async function openJournal(page: Page) {
  await page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Childcare journal", exact: true }).click();
  await expect(importer(page).getByLabel("Note file", { exact: true })).toBeVisible();
}
async function choose(page: Page, paragraphs: string[]) {
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/care/import/preview") && r.request().method() === "POST");
  await importer(page).getByLabel("Note file", { exact: true }).setInputFiles(file(paragraphs));
  expect((await response).status()).toBe(200);
  await expect(previewing(page)).toBeVisible();
}
async function runImport(page: Page, expected: number, name: string) {
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/care/import/confirm") && r.request().method() === "POST");
  await importer(page).getByRole("button", { name, exact: true }).click();
  expect((await response).status()).toBe(expected);
}
async function api(page: Page, csrf: string, path: string, body: object) {
  return page.evaluate(
    async ({ csrf, path, body }) => {
      const response = await fetch(`/api/v1/care${path}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body) });
      return { status: response.status, text: await response.text() };
    },
    { csrf, path, body },
  );
}
const fitsTheScreen = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
async function stranger(browser: Browser, page: Page) {
  const context = await browser.newContext({ baseURL: new URL(page.url()).origin, viewport: { width: 390, height: 844 }, hasTouch: true });
  return { context, page: await context.newPage() };
}

test("a parent previews, answers, imports and repeats a synthetic note on the journal home", async ({ page }) => {
  test.setTimeout(150000);
  const day = yesterday();
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  await expect(importer(page)).toContainText("The file itself is not kept");
  const url = page.url();

  // Preview: three clear lines and one date that could be read two ways. Nothing is saved yet.
  await choose(page, NOTE(day));
  await expect(previewing(page)).toContainText("4 to review · 0 already imported");
  await expect(previewing(page)).toContainText("the date could be read two ways");
  await expect(importer(page).getByRole("button", { name: "Import selected (3)", exact: true })).toBeVisible();
  expect(page.url()).toBe(url);
  expect(await fitsTheScreen(page)).toBe(true);
  await page.screenshot({ path: "test-results/care-import-preview.png" });

  // The ambiguous date is chosen by the parent, never guessed.
  await previewing(page).getByRole("radio", { name: "Month first (2026-05-06)" }).check();
  await expect(importer(page).getByRole("button", { name: "Import selected (4)", exact: true })).toBeVisible();
  await runImport(page, 201, "Import selected (4)");
  await expect(journal(page).getByRole("status").first()).toContainText("Imported 4 entries.");
  await expect(previewing(page)).toHaveCount(0);

  // The entries are on yesterday's timeline with their times and typed foods.
  await timeline(page).getByRole("button", { name: "Previous day", exact: true }).click();
  await expect(timeline(page).getByRole("button", { name: /08:30 Feeding · bottle · 120 ml/ })).toBeVisible();
  await expect(timeline(page).getByRole("button", { name: /12:15 Feeding · solid · carrot, chicken/ })).toBeVisible();
  await expect(timeline(page).getByRole("button", { name: /Diaper/ })).toBeVisible();

  // The same file again changes nothing.
  await choose(page, NOTE(day));
  await expect(previewing(page)).toContainText("0 to review · 4 already imported");
  await expect(importer(page).getByRole("button", { name: /^Import selected/ })).toBeDisabled();

  // An updated snapshot with one appended line imports only that line.
  await choose(page, [...NOTE(day), "16:00 sleep 30 min"]);
  await expect(previewing(page)).toContainText("1 to review · 4 already imported");
  await runImport(page, 201, "Import selected (1)");
  await expect(journal(page).getByRole("status").first()).toContainText("Imported 1 entry.");

  // An edited line next to its old entry asks; the parent answers and decides the conflict.
  await choose(page, [day, "08:30 bottle 150 ml", "09:10 wet diaper"]);
  const duplicate = previewing(page).getByRole("group", { name: "Possible duplicate of line 2", exact: true });
  await expect(duplicate).toContainText("saved Feeding");
  await expect(importer(page).getByRole("button", { name: /^Import selected/ })).toBeDisabled();
  await duplicate.getByRole("button", { name: "Same event", exact: true }).click();
  await runImport(page, 409, "Import selected (1)");
  await expect(previewing(page).getByText("amount ml differs")).toBeVisible();
  for (const radio of await previewing(page).getByRole("radio", { name: /^Use the note/ }).all()) await radio.check();
  await runImport(page, 201, "Import selected (1)");
  await expect(timeline(page).getByRole("button", { name: /08:30 Feeding.*revision 2/ })).toBeVisible();
  await expect(timeline(page).getByRole("button", { name: /Feeding/ })).toHaveCount(2);

  // The history keeps both values and says where the entry came from.
  await timeline(page).getByRole("button", { name: /08:30 Feeding/ }).click();
  await page.getByRole("article", { name: "Selected entry", exact: true }).getByRole("button", { name: "Entry history", exact: true }).click();
  const history = page.getByRole("region", { name: "Entry history", exact: true });
  await expect(history).toContainText("imported from note, line 2");
  await expect(history).toContainText("120 ml");
  await expect(history).toContainText("150 ml");

  // A file that is not a Word document is refused in plain words and saves nothing.
  await importer(page).getByLabel("Note file", { exact: true }).setInputFiles({ name: "synthetic.docx", mimeType: "text/plain", buffer: Buffer.from("not a word file") });
  await expect(importer(page).getByRole("status")).toContainText("That is not a readable Word (.docx) file.");
  expect(await fitsTheScreen(page)).toBe(true);

  expect(await page.evaluate(() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) }))).toEqual({ local: [], session: [] });
});

test("household, administrator and non-member accounts cannot import into the journal", async ({ page, browser }) => {
  test.setTimeout(120000);
  const csrf = await signIn(page, "browser-care-parent-a");
  const journalId: string = JSON.parse((await api(page, csrf, "/journals", {})).text).journals[0].id;
  const content = docx(NOTE(yesterday())).toString("base64");
  for (const slug of ["browser-care-household", "browser-care-admin", "browser-care-outsider"]) {
    const other = await stranger(browser, page);
    try {
      const token = await signIn(other.page, slug);
      for (const [path, body] of [
        ["/import/preview", { journal_id: journalId, content_base64: content }],
        ["/import/confirm", { journal_id: journalId, submission_key: "abcdefgh12345678", content_base64: content, choices: [{ ref: "a".repeat(64) }] }],
        ["/import/preview", { journal_id: journalId, content_base64: Buffer.from("garbage").toString("base64") }],
      ] as const) {
        const denied = await api(other.page, token, path, body);
        expect(denied.status).toBe(403);
        expect(JSON.parse(denied.text)).toEqual({ detail: "Access denied" });
      }
    } finally {
      await other.context.close();
    }
  }
});
