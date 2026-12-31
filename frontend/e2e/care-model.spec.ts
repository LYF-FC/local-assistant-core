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
