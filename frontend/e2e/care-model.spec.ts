import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

test.skip(process.env.BUTLER_CARE_MODEL_BROWSER_TESTS !== "1", "Requires the childcare model phase with the invented Ollama");

// Spec 143: the real page, API, relay and networks against scripts/synthetic-ollama.py. No real model and no family data.
const PASSWORD = "synthetic-browser-password-only-0123456789";
const OLLAMA = "http://127.0.0.1:11434";
test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });
test.describe.configure({ mode: "serial" });

const settings = (page: Page) => page.getByRole("region", { name: "AI model settings", exact: true });
const journal = (page: Page) => page.getByRole("region", { name: "Childcare journal", exact: true });
const reviewing = (page: Page) => page.getByRole("region", { name: "Review before saving", exact: true });
async function signIn(page: Page, slug: string) {
  await page.goto("/");
  await page.getByLabel("Username", { exact: true }).fill(slug);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Local records" })).toBeVisible();
}
const go = (page: Page, view: string) => page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: view, exact: true }).click();
async function write(page: Page, text: string) {
  await journal(page).getByLabel("What happened?", { exact: true }).fill(text);
  await journal(page).getByRole("button", { name: "Review entries", exact: true }).click();
}

test("before a model is chosen the simple rules read, and say so", async ({ page }) => {
  await signIn(page, "browser-care-parent-a");
  await expect(page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "AI model settings", exact: true })).toHaveCount(0);
  await go(page, "Childcare journal");
  await write(page, "wet diaper");
  await expect(reviewing(page)).toContainText("No AI model is chosen in the settings");
});

test("the administrator sees the local models, tests one, chooses it and finds a newly added one", async ({ page, request }) => {
  test.setTimeout(90000);
  await signIn(page, "browser-care-admin");
  await go(page, "AI model settings");
  const list = settings(page).getByRole("list", { name: "Local models" });
  await expect(list).toContainText("qwen4:synthetic");
  await expect(list).toContainText("22.4 GB");
  await expect(list).not.toContainText("cloud");
  await expect(list).not.toContainText("embed");
  await settings(page).getByRole("button", { name: "Test qwen4:synthetic", exact: true }).click();
  await expect(list).toContainText("3 of 3 test sentences right", { timeout: 30000 });
  await settings(page).getByRole("button", { name: "Use qwen4:synthetic", exact: true }).click();
  await expect(settings(page)).toContainText("qwen4:synthetic now reads the childcare journal.");

  await expect(list).not.toContainText("someone/brand-new:12b");
  expect((await request.post(`${OLLAMA}/synthetic/add`)).ok()).toBe(true);
  await settings(page).getByRole("button", { name: "Reload the list", exact: true }).click();
  await settings(page).getByRole("button", { name: "Use someone/brand-new:12b", exact: true }).click();
  await expect(settings(page)).toContainText("someone/brand-new:12b now reads the childcare journal.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("a parent writes freely, checks what the model read and saves it", async ({ page }) => {
  await signIn(page, "browser-care-parent-a");
  await go(page, "Childcare journal");
  await write(page, "synthetic pear and rice at lunch wet diaper at 0:05");
  await expect(reviewing(page)).toContainText("Read by someone/brand-new:12b");
  await expect(reviewing(page).getByRole("listitem")).toHaveCount(2);
  await expect(reviewing(page)).toContainText("synthetic pear");
  await reviewing(page).getByRole("button", { name: /^Save confirmed entries/ }).click();
  await expect(journal(page)).toContainText(/Saved [12] entr/);
});

test("a parent does not have to wait for a slow model", async ({ page }) => {
  await signIn(page, "browser-care-parent-b");
  await go(page, "Childcare journal");
  await write(page, "slow wet diaper");
  await journal(page).getByRole("button", { name: "Don't wait", exact: true }).click();
  await expect(reviewing(page)).toContainText("Diaper", { timeout: 5000 });
  await expect(journal(page).getByRole("button", { name: "Review entries", exact: true })).toBeEnabled();
});

test("everyday entries are saved at once with Undo, medicines wait, and a text from the address always waits (specs 145 and 148)", async ({ page }) => {
  // Before the other parent saves a bottle: a feed of the last half hour by the other parent is asked about, not saved.
  test.setTimeout(180000);
  await signIn(page, "browser-care-parent-a");
  await go(page, "Childcare journal");
  const saved = page.getByRole("region", { name: "Saved at once", exact: true });
  await journal(page).getByRole("checkbox", { name: /^Save milk, meals, diapers/ }).check();
  await write(page, "bottle 37 ml");
  // The slow model of the test before is still reading for up to 25 seconds, and this reading waits for its turn.
  await expect(saved).toContainText("37 ml", { timeout: 40000 });
  await expect(reviewing(page)).toHaveCount(0);
  await saved.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(saved).toContainText("Undone: Feeding");
  await write(page, "doliprane 2.5 ml");
  await expect(reviewing(page)).toBeVisible();
  await expect(saved).toHaveCount(0);

  // The answer to a save is lost and the page is closed: the reloaded page finds out by itself, and saves nothing twice.
  await journal(page).getByLabel("What happened?", { exact: true }).fill("");
  await page.route("**/api/v1/care/confirm", async route => { await route.fetch(); await route.abort(); });
  await write(page, "bottle 39 ml");
  await expect(journal(page)).toContainText("The connection was lost");
  await page.unroute("**/api/v1/care/confirm");
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage }))).not.toContain("bottle");
  await page.reload();
  await go(page, "Childcare journal");
  await expect(saved).toContainText("39 ml");
  await saved.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(saved).toContainText("Undone: Feeding");
  await page.route("**/api/v1/care/confirm", route => route.abort());
  await write(page, "bottle 38 ml");
  await expect(journal(page)).toContainText("The connection was lost");
  await page.unroute("**/api/v1/care/confirm");
  await page.reload();
  await go(page, "Childcare journal");
  await expect(journal(page)).toContainText("It is not known yet");
  await expect(journal(page)).not.toContainText("was not saved before the page closed");
  await expect(journal(page)).toContainText("was not saved before the page closed", { timeout: 75000 });

  // Butler is already open when the phone opens the address: the box is empty again, so the text is read alone.
  await journal(page).getByLabel("What happened?", { exact: true }).fill("");
  await page.evaluate(() => { location.hash = "#say=bottle%2041%20ml"; });
  await expect(reviewing(page)).toContainText("41 ml");
  await expect(saved).toHaveCount(0);
  expect(new URL(page.url()).hash).toBe("");

  // A text that is too long is shown as cut and is not read by itself.
  await journal(page).getByLabel("What happened?", { exact: true }).fill("");
  await page.evaluate(() => { location.hash = `#say=${"bottle%2044%20ml%20".repeat(90)}`; });
  await expect(journal(page)).toContainText("What was said is too long");
  await expect(reviewing(page)).not.toContainText("44 ml");

  // Butler is opened by the address, with the session of this phone.
  await page.goto("about:blank");
  await page.goto("/#say=bottle%2043%20ml");
  await expect(reviewing(page)).toContainText("43 ml", { timeout: 30000 });
  await expect(saved).toHaveCount(0);
  expect(new URL(page.url()).hash).toBe("");
});

test("a parent asks a question, reads the handover and prepares the doctor's page (specs 144 and 149)", async ({ page }) => {
  // The slow model of the test before is still reading for up to 25 seconds, and this reading waits for its turn.
  test.setTimeout(90000);
  await signIn(page, "browser-care-parent-b");
  await go(page, "Childcare journal");
  await write(page, "bottle 90 ml");
  // The other parent just saved a meal: the question about a possible duplicate comes with the reading.
  await expect(reviewing(page)).toContainText("90 ml", { timeout: 40000 });
  const saved = page.waitForResponse(r => r.url().endsWith("/api/v1/care/confirm"));
  const different = reviewing(page).getByRole("button", { name: "Different event", exact: true });
  if (await different.isVisible().catch(() => false)) await different.click();
  await reviewing(page).getByRole("button", { name: /^Save confirmed entries/ }).click();
  await saved;

  await journal(page).getByLabel("What happened?", { exact: true }).fill("How much milk today?");
  await journal(page).getByRole("button", { name: "Ask", exact: true }).click();
  const answer = page.getByRole("region", { name: "Answer", exact: true });
  await expect(answer).toContainText(/\d+ ml today/);
  await expect(answer.getByRole("listitem").first()).toBeVisible();
  await answer.getByRole("button", { name: "It is an entry, not a question", exact: true }).click();
  await expect(reviewing(page)).toBeVisible();

  const handover = page.getByRole("region", { name: "Handover", exact: true });
  await handover.getByRole("button", { name: "Last 2 h", exact: true }).click();
  await expect(handover.getByRole("group", { name: "What happened" })).toContainText("Medicines");
  await handover.getByRole("button", { name: "Page for the doctor", exact: true }).click();
  await handover.getByLabel("Questions to ask", { exact: true }).fill("Synthetic question?");
  await handover.getByRole("button", { name: "Prepare the page", exact: true }).click();
  const printed = page.getByRole("article", { name: "Printed page" });
  await expect(printed).toContainText("As recorded by the parents.");
  await expect(printed).toContainText("Synthetic question?");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.emulateMedia({ media: "print" });
  await expect(printed).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Local records" })).toBeHidden();
});

test("a parent corrects by saying it, sees before and after, and removes an entry (spec 146)", async ({ page }) => {
  await signIn(page, "browser-care-parent-b");
  await go(page, "Childcare journal");
  const correction = page.getByRole("region", { name: "Correction", exact: true });
  await write(page, "bottle 61 ml");
  const different = reviewing(page).getByRole("button", { name: "Different event", exact: true });
  await expect(reviewing(page)).toContainText("61 ml");
  if (await different.isVisible().catch(() => false)) await different.click();
  await reviewing(page).getByRole("button", { name: /^Save confirmed entries/ }).click();
  await expect(journal(page)).toContainText(/Saved 1 entr/);

  await write(page, "no, it was 67");
  await expect(correction).toContainText("Before:");
  await expect(correction).toContainText("61 ml");
  await expect(correction).toContainText("67 ml");
  await correction.getByRole("button", { name: "Change", exact: true }).click();
  await expect(journal(page)).toContainText("Changed. Earlier values stay in the history.");
  await expect(correction).toHaveCount(0);

  await write(page, "delete the last bottle");
  await expect(correction).toContainText("67 ml");
  await correction.getByRole("button", { name: "It is a new entry", exact: true }).click();
  await expect(correction).toHaveCount(0);
  await expect(reviewing(page)).toBeVisible();
  await write(page, "delete the last bottle");
  await correction.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(journal(page)).toContainText("Removed. It stays in the history.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("a phone adds a note with its key, a parent checks it, and the key is ended (spec 148 step B)", async ({ page, playwright, baseURL }) => {
  await signIn(page, "browser-care-parent-b");
  await go(page, "Childcare journal");
  await journal(page).getByText("Speak without opening Butler", { exact: true }).click();
  await journal(page).getByLabel("Name of the phone", { exact: true }).fill("Synthetic phone");
  await journal(page).getByRole("button", { name: "Make a key", exact: true }).click();
  const key = (await journal(page).locator("code").textContent())!.trim();
  await journal(page).getByRole("button", { name: "I have copied it", exact: true }).click();
  await expect(journal(page)).not.toContainText(key);

  // What the Shortcut sends: no session, no Origin, only the key.
  const phone = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true });
  const note = (text: string) => phone.post("/api/v1/care/note", { headers: { Authorization: `Bearer ${key}` }, data: { text } });
  expect((await note("wet diaper")).status()).toBe(201);
  expect((await phone.post("/api/v1/care/journals", { headers: { Authorization: `Bearer ${key}` }, data: {} })).status()).toBeGreaterThanOrEqual(400);

  await page.reload();
  await go(page, "Childcare journal");
  const waiting = page.getByRole("region", { name: "To check", exact: true });
  await expect(waiting).toContainText("wet diaper");
  await expect(waiting).toContainText("Synthetic phone");
  await waiting.getByRole("button", { name: "Check", exact: true }).click();
  await expect(reviewing(page)).toContainText("Diaper", { timeout: 40000 });
  const different = reviewing(page).getByRole("button", { name: "Different event", exact: true });
  if (await different.isVisible().catch(() => false)) await different.click();
  await reviewing(page).getByRole("button", { name: /^Save confirmed entries/ }).click();
  await expect(journal(page)).toContainText(/Saved 1 entr/);
  await expect(waiting).toHaveCount(0);

  await journal(page).getByText("Speak without opening Butler", { exact: true }).click();
  await journal(page).getByRole("button", { name: "End the key of Synthetic phone", exact: true }).click();
  await expect(journal(page)).toContainText("Synthetic phone can no longer send notes.");
  expect((await note("dry diaper")).status()).toBe(401);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await phone.dispose();
});
