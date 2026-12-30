import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

test.skip(process.env.BUTLER_CARE_BROWSER_TESTS !== "1", "Requires the fresh synthetic care journal phase");

// Spec 121 on a phone-sized viewport. Real application, real API, the synthetic accounts and journal
// created by scripts/care-browser-fixtures.py. Two parents use separate browser contexts (separate
// sessions). No real family data and no audio are involved.
const PASSWORD = "synthetic-browser-password-only-0123456789";
test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

const journal = (page: Page) => page.getByRole("region", { name: "Childcare journal", exact: true });
const timeline = (page: Page) => page.getByRole("region", { name: "Today's timeline", exact: true });
const latest = (page: Page) => page.getByRole("region", { name: "Latest entry", exact: true });
const reviewing = (page: Page) => page.getByRole("region", { name: "Review before saving", exact: true });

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
  await expect(journal(page).getByLabel("What happened?", { exact: true })).toBeVisible();
}
async function review(page: Page, text: string) {
  await journal(page).getByLabel("What happened?", { exact: true }).fill(text);
  await journal(page).getByRole("button", { name: "Review entries", exact: true }).click();
  await expect(reviewing(page)).toBeVisible();
}
async function save(page: Page, expected: string) {
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/care/confirm") && r.request().method() === "POST");
  await journal(page).getByRole("button", { name: expected, exact: true }).click();
  const result = await response;
  expect(result.status()).toBe(201);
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
async function secondParent(browser: Browser, page: Page) {
  const context = await browser.newContext({ baseURL: new URL(page.url()).origin, viewport: { width: 390, height: 844 }, hasTouch: true });
  return { context, page: await context.newPage() };
}

test("two parents share one typed journal on one phone screen", async ({ page, browser }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  await expect(latest(page)).toContainText("No entry yet.");
  const url = page.url();

  // One sentence, several events, one review and one Save; the timeline stays on the same screen.
  await review(page, "Bottle 120 ml, wet diaper");
  await expect(reviewing(page)).toContainText("Feeding");
  await expect(reviewing(page)).toContainText("Diaper");
  await expect(journal(page).getByLabel("What happened?", { exact: true })).toBeVisible();
  await expect(timeline(page)).toBeVisible();
  expect(page.url()).toBe(url);
  expect(await fitsTheScreen(page)).toBe(true);
  await page.screenshot({ path: "test-results/care-mobile-review.png" });
  await save(page, "Save confirmed entries (2)");
  await expect(journal(page).getByRole("status")).toContainText("Saved 2 entries.");
  await expect(timeline(page).getByRole("button", { name: /Feeding/ })).toHaveCount(1);
  await expect(timeline(page).getByRole("button", { name: /Diaper/ })).toHaveCount(1);
  await expect(reviewing(page)).toHaveCount(0);

  // An explicitly backdated entry lands on its own day. The latest entry is what happened last, so the
  // old sleep is listed as the last sleep, not as the latest entry.
  await review(page, "Slept 45 min yesterday at 21:00");
  await expect(reviewing(page)).toContainText("21:00");
  await save(page, "Save confirmed entries (1)");
  await expect(timeline(page).getByRole("button", { name: /Sleep/ })).toHaveCount(0);
  await expect(latest(page).getByRole("heading", { name: "Last of each kind", exact: true })).toBeVisible();
  await expect(latest(page)).toContainText("Sleep");
  await expect(latest(page).getByRole("list").first()).not.toContainText("Sleep");
  await timeline(page).getByRole("button", { name: "Previous day", exact: true }).click();
  await expect(timeline(page).getByRole("button", { name: /21:00 Sleep/ })).toBeVisible();
  await timeline(page).getByRole("button", { name: "Today", exact: true }).click();
  await expect(timeline(page).getByRole("button", { name: /Feeding/ })).toBeVisible();

  // A clear item is saved while an unclear one stays in review with an inline question.
  await review(page, "Wet diaper. She looked at the snow");
  await expect(reviewing(page)).toContainText("Needs your choice");
  await expect(journal(page).getByRole("group", { name: "What should this be saved as?" })).toBeVisible();
  await save(page, "Save confirmed entries (1)");
  await expect(reviewing(page)).toContainText("She looked at the snow");
  await journal(page).getByRole("group", { name: "What should this be saved as?" }).getByRole("button", { name: "Observation", exact: true }).click();
  await save(page, "Save confirmed entries (1)");
  await expect(timeline(page).getByRole("button", { name: /Observation · She looked at the snow/ })).toBeVisible();
  await expect(timeline(page).getByRole("button", { name: /Diaper/ })).toHaveCount(2);

  // A correction appends a revision and the earlier one stays in the history.
  await timeline(page).getByRole("button", { name: /Feeding/ }).click();
  const selected = page.getByRole("article", { name: "Selected entry", exact: true });
  await selected.getByLabel("Note", { exact: true }).fill("browser-care-note-marker");
  await selected.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(journal(page).getByRole("status")).toContainText("Correction saved");
  await expect(selected).toContainText("revision 2");
  await selected.getByRole("button", { name: "Entry history", exact: true }).click();
  await expect(page.getByRole("region", { name: "Entry history", exact: true })).toContainText("Revision 1");
  await expect(page.getByRole("region", { name: "Entry history", exact: true })).toContainText("Revision 2");

  // The second parent sees the same journal, is asked about likely duplicates, and both
  // contributions stay visible.
  const other = await secondParent(browser, page);
  try {
    await signIn(other.page, "browser-care-parent-b");
    await openJournal(other.page);
    await expect(timeline(other.page).getByRole("button", { name: /Feeding/ })).toHaveCount(1);
    await expect(latest(other.page)).toContainText("Observation");

    await review(other.page, "Bottle 120 ml");
    const duplicate = other.page.getByRole("group", { name: "Possible duplicate", exact: true });
    await expect(duplicate).toContainText("Synthetic parent A saved Feeding");
    await expect(other.page.getByRole("button", { name: /^Save confirmed entries/ })).toBeDisabled();
    await duplicate.getByRole("button", { name: "Same event", exact: true }).click();
    await save(other.page, "Save confirmed entries (1)");
    await expect(timeline(other.page).getByRole("button", { name: /Feeding/ })).toHaveCount(1);
    await expect(timeline(other.page).getByRole("button", { name: /Feeding.*revision 3/ })).toContainText("Synthetic parent A + Synthetic parent B");

    await review(other.page, "Wet diaper");
    await other.page.getByRole("group", { name: "Possible duplicate", exact: true }).getByRole("button", { name: "Different event", exact: true }).click();
    await save(other.page, "Save confirmed entries (1)");
    await expect(timeline(other.page).getByRole("button", { name: /Diaper/ })).toHaveCount(3);
    expect(await fitsTheScreen(other.page)).toBe(true);
    await other.page.screenshot({ path: "test-results/care-mobile-second-parent.png" });
  } finally {
    await other.context.close();
  }

  // The first parent sees the second parent's saves after a reload; nothing was kept in the browser.
  await page.reload();
  await openJournal(page);
  await expect(timeline(page).getByRole("button", { name: /Diaper/ })).toHaveCount(3);
  await expect(timeline(page).getByRole("button", { name: /Feeding.*revision 3/ })).toBeVisible();
  expect(await page.evaluate(() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) }))).toEqual({ local: [], session: [] });
});

test("a mistaken medicine entry is corrected, voided on the phone screen and both parents see the void in its history", async ({ page, browser }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  await review(page, "Gave paracetamol 5 ml");
  await expect(reviewing(page)).toContainText("Medicine");
  await save(page, "Save confirmed entries (1)");
  const live = timeline(page).getByRole("button", { name: /Medicine/ }).filter({ hasNotText: "Voided" });
  await expect(live).toHaveCount(1);
  await expect(latest(page)).toContainText("Medicine");

  // A value that was missing is added, then another value is cleared explicitly; both stay in the history.
  const selected = page.getByRole("article", { name: "Selected entry", exact: true });
  await live.click();
  await selected.getByLabel("name", { exact: true }).fill("synthetic-syrup");
  await selected.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(journal(page).getByRole("status")).toContainText("Correction saved");
  await expect(selected).toContainText("revision 2");
  await expect(selected).toContainText("synthetic-syrup");
  await selected.getByLabel("amount", { exact: true }).fill("");
  await selected.getByLabel("unit", { exact: true }).selectOption("");
  await selected.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(selected).toContainText("revision 3");
  // The unit menu always lists "ml", so the cleared values are read from the fields, not from the text.
  await expect(selected.getByLabel("amount", { exact: true })).toHaveValue("");
  await expect(selected.getByLabel("unit", { exact: true })).toHaveValue("");
  await expect(selected.getByLabel("name", { exact: true })).toHaveValue("synthetic-syrup");
  expect(await fitsTheScreen(page)).toBe(true);
  await page.screenshot({ path: "test-results/care-mobile-void-form.png" });

  // The mistaken entry is voided with a reason. It leaves the timeline and the latest entry.
  await selected.getByLabel("Reason for voiding", { exact: true }).fill("browser-care-void-marker");
  const voided = page.waitForResponse(r => r.url().endsWith("/void") && r.request().method() === "POST");
  await selected.getByRole("button", { name: "Void entry", exact: true }).click();
  expect((await voided).status()).toBe(200);
  await expect(journal(page).getByRole("status")).toContainText("Entry voided");
  await expect(selected).toHaveCount(0);
  await expect(live).toHaveCount(0);
  await expect(latest(page)).not.toContainText("Medicine");
  await expect(timeline(page).getByRole("heading", { name: "Voided entries", exact: true })).toBeVisible();

  // The second parent sees it as voided, is not offered it as a duplicate, and reads the history.
  const other = await secondParent(browser, page);
  try {
    await signIn(other.page, "browser-care-parent-b");
    await openJournal(other.page);
    await expect(timeline(other.page).getByRole("button", { name: /Medicine/ }).filter({ hasNotText: "Voided" })).toHaveCount(0);
    await expect(latest(other.page)).not.toContainText("Medicine");
    await review(other.page, "Gave paracetamol 5 ml");
    await expect(other.page.getByRole("group", { name: "Possible duplicate", exact: true })).toHaveCount(0);
    await timeline(other.page).getByRole("button", { name: /Medicine.*Voided: browser-care-void-marker/ }).click();
    const there = other.page.getByRole("article", { name: "Selected entry", exact: true });
    await expect(there).toContainText("voided");
    await expect(there.getByRole("button", { name: "Save correction", exact: true })).toHaveCount(0);
    await there.getByRole("button", { name: "Entry history", exact: true }).click();
    const history = other.page.getByRole("region", { name: "Entry history", exact: true });
    await expect(history).toContainText("Revision 1");
    await expect(history).toContainText("Revision 3");
    await expect(history).toContainText("Revision 4 · void");
    await expect(history).toContainText("Voided: browser-care-void-marker");
    expect(await fitsTheScreen(other.page)).toBe(true);
    await other.page.screenshot({ path: "test-results/care-mobile-void-history.png" });
  } finally {
    await other.context.close();
  }
});

test("the day is set in review and corrected afterwards, and a repeated medicine asks both parents", async ({ page, browser }) => {
  test.setTimeout(120000);
  const csrf = await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  const journalId: string = JSON.parse((await api(page, csrf, "/journals", {})).text).journals[0].id;
  // Far enough back that this is a past day in the journal's zone whatever the time of the run.
  const past = new Date(Date.now() - 36 * 3600 * 1000).toISOString().slice(0, 10);
  const earlier = new Date(Date.now() - 60 * 3600 * 1000).toISOString().slice(0, 10);

  // Date and time are edited in the review step before saving.
  await review(page, "Wet diaper");
  const item = reviewing(page).getByRole("listitem").first();
  await item.getByLabel("Date", { exact: true }).fill(past);
  await item.getByLabel("Time", { exact: true }).fill("08:15");
  await save(page, "Save confirmed entries (1)");
  const thatDay = JSON.parse((await api(page, csrf, "/timeline", { journal_id: journalId, day: past })).text);
  expect(thatDay.entries.filter((e: { type: string }) => e.type === "diaper")).toHaveLength(1);

  // A wrong day is corrected on the entry itself; the time stays.
  await review(page, "Bottle 77 ml");
  await save(page, "Save confirmed entries (1)");
  const bottle = timeline(page).getByRole("button", { name: /Feeding.*77 ml/ });
  await expect(bottle).toHaveCount(1);
  await bottle.click();
  const selected = page.getByRole("article", { name: "Selected entry", exact: true });
  await selected.getByLabel("Date", { exact: true }).fill(earlier);
  await selected.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(journal(page).getByRole("status")).toContainText("Correction saved");
  await expect(timeline(page).getByRole("button", { name: /Feeding.*77 ml/ })).toHaveCount(0);
  const before = JSON.parse((await api(page, csrf, "/timeline", { journal_id: journalId, day: earlier })).text);
  expect(before.entries.filter((e: { type: string }) => e.type === "feeding")).toHaveLength(1);

  // The same parent is asked before a second medicine entry; it can still be saved as a separate dose.
  await review(page, "Gave paracetamol 5 ml");
  await save(page, "Save confirmed entries (1)");
  await review(page, "Gave paracetamol 5 ml");
  const repeated = page.getByRole("group", { name: "Possible duplicate", exact: true });
  await expect(repeated).toContainText("You already saved Medicine");
  await expect(repeated.getByRole("button", { name: "Same entry", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Save confirmed entries/ })).toBeDisabled();
  await repeated.getByRole("button", { name: "Separate dose", exact: true }).click();
  await save(page, "Save confirmed entries (1)");
  await expect(timeline(page).getByRole("button", { name: /Medicine/ }).filter({ hasNotText: "Voided" })).toHaveCount(2);
  expect(await fitsTheScreen(page)).toBe(true);

  // The other parent is asked as well, under another name for the same medicine. Nothing is saved here.
  const other = await secondParent(browser, page);
  try {
    await signIn(other.page, "browser-care-parent-b");
    await openJournal(other.page);
    await review(other.page, "Gave Doliprane 5 ml");
    const ask = other.page.getByRole("group", { name: "Possible duplicate", exact: true });
    await expect(ask).toContainText("already saved Medicine");
    await expect(ask).toContainText("Is this the same dose, or a new one?");
    await expect(ask.getByRole("button", { name: "Same dose", exact: true })).toBeVisible();
    await expect(other.page.getByRole("button", { name: /^Save confirmed entries/ })).toBeDisabled();
    await ask.getByRole("button", { name: "New dose", exact: true }).click();
    await expect(other.page.getByRole("button", { name: "Save confirmed entries (1)", exact: true })).toBeEnabled();
    expect(await fitsTheScreen(other.page)).toBe(true);
  } finally {
    await other.context.close();
  }
});

test("a medicine is not saved without its name unless the parent says so, and an uncertain dose is not saved as given", async ({ page }) => {
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  // Nothing is saved in this test: every item is left out at the end.
  await review(page, "Gave drops yesterday at 00:01");
  const item = reviewing(page).getByRole("listitem").first();
  const saveButton = journal(page).getByRole("button", { name: /^Save confirmed entries/ });
  const name = item.getByLabel("Which medicine was it?", { exact: true });
  await expect(name).toBeVisible();
  await expect(saveButton).toBeDisabled();
  await name.pressSequentially("vitamin D");
  await expect(name).toHaveValue("vitamin D");
  await expect(saveButton).toBeEnabled();
  await name.fill("");
  await expect(saveButton).toBeDisabled();
  await item.getByRole("button", { name: "Save without the name", exact: true }).click();
  await expect(item).toContainText("This entry will not say which medicine was given.");
  await expect(saveButton).toBeEnabled();
  expect(await fitsTheScreen(page)).toBe(true);

  await review(page, "Il doit prendre du Doliprane 5 ml");
  await expect(item).toContainText("Needs your choice");
  await expect(saveButton).toBeDisabled();
  await item.getByRole("button", { name: "Medicine", exact: true }).click();
  await expect(name).toBeVisible();
  await expect(saveButton).toBeDisabled();

  await review(page, "Gave paracetamol 250 ml");
  await expect(item).toContainText("Check the amount: “250 ml”. Is it right?");
  await expect(item).toContainText("Paracetamol");
  await expect(saveButton).toBeDisabled();
  await item.getByRole("button", { name: "Leave out", exact: true }).click();
  await expect(saveButton).toBeDisabled();
});

test("household, administrator and non-member accounts cannot reach the journal", async ({ page, browser }) => {
  test.setTimeout(120000);
  const csrf = await signIn(page, "browser-care-parent-a");
  const listed = await api(page, csrf, "/journals", {});
  expect(listed.status).toBe(200);
  const journalId: string = JSON.parse(listed.text).journals[0].id;

  for (const slug of ["browser-care-household", "browser-care-admin", "browser-care-outsider"]) {
    const stranger = await secondParent(browser, page);
    try {
      const token = await signIn(stranger.page, slug);
      if (slug === "browser-care-outsider") {
        // Holds the parent scope, so the entry point exists, but no membership: nothing is shown.
        await stranger.page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Childcare journal", exact: true }).click();
        await expect(journal(stranger.page)).toContainText("not available to this account");
        await expect(journal(stranger.page).getByLabel("What happened?", { exact: true })).toHaveCount(0);
      } else {
        await expect(stranger.page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Childcare journal", exact: true })).toHaveCount(0);
      }
      for (const [path, body] of [
        ["/timeline", { journal_id: journalId }],
        ["/draft", { journal_id: journalId, text: "wet diaper", language: "en" }],
        ["/confirm", { journal_id: journalId, submission_key: "abcdefgh12345678", items: [{ type: "diaper" }] }],
      ] as const) {
        const denied = await api(stranger.page, token, path, body);
        expect(denied.status).toBe(403);
        expect(JSON.parse(denied.text)).toEqual({ detail: "Access denied" });
      }
    } finally {
      await stranger.context.close();
    }
  }
});

test("a parent downloads one deterministic export that holds no unsaved text, and strangers are refused", async ({ page, browser }) => {
  test.setTimeout(120000);
  const csrf = await signIn(page, "browser-care-parent-b");
  await openJournal(page);
  // Text that is reviewed but never saved must not reach the file.
  await review(page, "Bottle 60 ml browser-care-draft-only-marker");
  const downloading = page.waitForEvent("download");
  await journal(page).getByRole("button", { name: "Export journal", exact: true }).click();
  const download = await downloading;
  const journalId: string = JSON.parse((await api(page, csrf, "/journals", {})).text).journals[0].id;
  expect(download.suggestedFilename()).toBe(`butler-care-journal-${journalId}.json`);
  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(chunk as Buffer);
  const file = Buffer.concat(chunks).toString("utf8");
  await expect(journal(page).getByRole("status")).toContainText("Journal file downloaded");
  const document = JSON.parse(file);
  expect(document.format).toBe("butler-care-journal-export");
  expect(document.journal.id).toBe(journalId);
  expect(document.entries.length).toBeGreaterThan(0);
  expect(document.entries.every((e: { revisions: unknown[] }) => e.revisions.length > 0)).toBe(true);
  expect(file).not.toContain("browser-care-draft-only-marker");
  // The same data gives the same bytes.
  expect((await api(page, csrf, "/export", { journal_id: journalId })).text).toBe(file);
  expect(await fitsTheScreen(page)).toBe(true);

  for (const slug of ["browser-care-household", "browser-care-admin", "browser-care-outsider"]) {
    const stranger = await secondParent(browser, page);
    try {
      const token = await signIn(stranger.page, slug);
      const denied = await api(stranger.page, token, "/export", { journal_id: journalId });
      expect(denied.status).toBe(403);
      expect(JSON.parse(denied.text)).toEqual({ detail: "Access denied" });
    } finally {
      await stranger.context.close();
    }
  }
});

test("the food history follows what was saved and corrected, on a phone screen (spec 134)", async ({ page }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  await review(page, "ate mashed pear and rolled oats");
  // The other parent may have saved a feeding minutes ago in an earlier test; this one is another meal.
  const different = reviewing(page).getByRole("button", { name: "Different event", exact: true });
  if (await different.count()) await different.click();
  await save(page, "Save confirmed entries (1)");
  const foods = journal(page).getByRole("region", { name: "Foods", exact: true });
  await foods.getByRole("button", { name: "Show foods", exact: true }).click();
  await expect(foods).toContainText("mashed pear");
  await expect(foods).toContainText("eaten once");
  // A wrong name is corrected on the entry, and the open history follows.
  await timeline(page).getByRole("button", { name: /mashed pear/ }).click();
  const entry = page.getByRole("article", { name: "Selected entry", exact: true });
  await entry.getByLabel("foods, separated by commas", { exact: true }).fill("baked apple, rolled oats");
  await entry.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(foods).toContainText("baked apple");
  await expect(foods).not.toContainText("mashed pear");
  // Slice B: a food left out is in its own list only, until it is brought back.
  await foods.getByRole("button", { name: "Leave out: rolled oats", exact: true }).first().click();
  await expect(foods.getByRole("status")).toContainText("rolled oats: saved for both parents.");
  await expect(foods.getByRole("button", { name: "Leave out: rolled oats", exact: true })).toHaveCount(0);
  await foods.getByRole("button", { name: "Bring back: rolled oats", exact: true }).click();
  await expect(foods.getByRole("button", { name: "Leave out: rolled oats", exact: true }).first()).toBeVisible();
  expect(await fitsTheScreen(page)).toBe(true);
  // Spec 135: the day summary counts this meal and fits the phone.
  const summary = page.getByRole("region", { name: "Day summary", exact: true });
  await expect(summary).toContainText("Feeding");
  await expect(summary.getByRole("img", { name: /^feeding at \d\d:\d\d/ })).toBeVisible();
  expect(await fitsTheScreen(page)).toBe(true);
});

test("a planned vaccine is written down, then marked as given with its lot, on a phone screen (spec 138)", async ({ page }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  const record = journal(page).getByRole("region", { name: "Vaccines", exact: true });
  await record.getByRole("button", { name: "Show vaccines", exact: true }).click();
  await expect(record).toContainText("None written down.");
  await record.getByLabel("Status", { exact: true }).selectOption("planned");
  await record.getByLabel("Vaccine date", { exact: true }).fill("2090-01-10");
  await record.getByLabel("Vaccine name", { exact: true }).fill("Synthetic vaccine");
  await record.getByLabel("Doctor", { exact: true }).fill("Dr Synthetic");
  await record.getByLabel("Doctor's phone", { exact: true }).fill("+33 1 00 00 00 00");
  await record.getByRole("button", { name: "Add to review", exact: true }).click();
  await expect(record).toContainText("It is not saved yet.");
  await save(page, "Save confirmed entries (1)");
  const planned = record.getByRole("button", { name: /2090-01-10.*Synthetic vaccine/ });
  await expect(planned).toContainText("+33 1 00 00 00 00");
  await planned.click();
  const entry = page.getByRole("article", { name: "Selected entry", exact: true });
  await entry.getByLabel("status", { exact: true }).selectOption("given");
  await entry.getByLabel("lot number", { exact: true }).fill("SYN-001");
  // The day has not come: the server refuses, and nothing changes.
  await entry.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(journal(page).getByRole("alert")).toBeVisible();
  await entry.getByLabel("Date", { exact: true }).fill("2026-01-10");
  await entry.getByRole("button", { name: "Save correction", exact: true }).click();
  await expect(record.getByRole("button", { name: /2026-01-10.*lot SYN-001/ })).toBeVisible();
  await expect(record).toContainText("None written down.");
  expect(await fitsTheScreen(page)).toBe(true);
});

test("a day keeps one emoji, which either parent can change (spec 139)", async ({ page }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  // Two days back: no other test writes there.
  for (let i = 0; i < 2; i++) { const before = await timeline(page).getByRole("heading", { level: 3 }).innerText(); await timeline(page).getByRole("button", { name: "Previous day", exact: true }).click(); await expect(timeline(page).getByRole("heading", { level: 3 })).not.toHaveText(before); }
  await timeline(page).getByRole("button", { name: "Choose the day's emoji", exact: true }).click();
  await timeline(page).getByRole("button", { name: "celebration", exact: true }).click();
  await expect(timeline(page).getByRole("heading", { level: 3 })).toContainText("🥳");
  await timeline(page).getByRole("button", { name: "Change the day's emoji", exact: true }).click();
  await timeline(page).getByRole("button", { name: "no poo", exact: true }).click();
  await expect(timeline(page).getByRole("heading", { level: 3 })).toContainText("🚫💩");
  await expect(timeline(page).getByRole("heading", { level: 3 })).not.toContainText("🥳");
  expect(await fitsTheScreen(page)).toBe(true);
});

test("a night is told in sentences and shown as last night (spec 141)", async ({ page }) => {
  test.setTimeout(120000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  const nights = journal(page).getByRole("region", { name: "Night sleep", exact: true });
  await expect(nights).toContainText("Not logged.");
  // Dates are written out, so the test does not depend on the hour it runs.
  await review(page, "asleep for the night on 2026-01-10 at 20:30. up for the day on 2026-01-11 at 7:00. awake from 2:00 to 2:40 on 2026-01-11");
  await expect(reviewing(page)).toContainText("night");
  await expect(reviewing(page)).toContainText("waking");
  await save(page, "Save confirmed entries (3)");
  // That night is long past: it is neither last night nor part of the last 28 days.
  await nights.getByRole("button", { name: "Nights and trends", exact: true }).click();
  await expect(nights).toContainText("Last 7 days: 0 nights");
  await expect(nights).toContainText("Typical values appear from 4 complete nights.");
  // A start without its end is under way, not a night.
  await review(page, "asleep for the night");
  await save(page, "Save confirmed entries (1)");
  await expect(nights).toContainText("Asleep since");
  expect(await fitsTheScreen(page)).toBe(true);
});

test("both parents share a vitamin reminder: given clears it, and clearing is not a dose (spec 140)", async ({ page, browser }) => {
  test.setTimeout(180000);
  await signIn(page, "browser-care-parent-a");
  await openJournal(page);
  const reminders = journal(page).getByRole("region", { name: "Reminders", exact: true });
  await reminders.getByRole("button", { name: "Medicine plans", exact: true }).click();
  await reminders.getByRole("button", { name: "Add a plan", exact: true }).click();
  const form = reminders.getByRole("form", { name: "New medicine plan", exact: true });
  await form.getByLabel("Kind", { exact: true }).selectOption("vitamin");
  await form.getByLabel("Name of the medicine or vitamin", { exact: true }).fill("Vitamin K");
  await form.getByLabel("When", { exact: true }).selectOption("daily");
  await form.getByLabel("Instruction", { exact: true }).selectOption("leaflet");
  await form.getByLabel("Shortest time between two doses, in hours", { exact: true }).fill("20");
  await form.getByRole("button", { name: "Save plan", exact: true }).click();
  await expect(form.getByRole("alert")).toContainText("Tick that you checked the instruction.");
  await form.getByLabel("I checked this on the prescription, the leaflet or with the doctor", { exact: true }).check();
  await form.getByRole("button", { name: "Save plan", exact: true }).click();
  await expect(reminders.getByRole("status")).toContainText("Plan saved for both parents.");
  await expect(reminders).toContainText("at least 20 h between two doses");
  expect(await fitsTheScreen(page)).toBe(true);

  // Clear is not a dose, and can be undone.
  await reminders.getByRole("button", { name: "Clear: Vitamin K, any time", exact: true }).click();
  await expect(reminders).toContainText("no dose recorded");
  await reminders.getByRole("button", { name: "Show again: Vitamin K, any time", exact: true }).click();
  await reminders.getByRole("button", { name: "Given: Vitamin K, any time", exact: true }).click();
  await expect(reviewing(page)).toContainText("Vitamin K");
  await save(page, "Save confirmed entries (1)");
  await expect(reminders.getByRole("button", { name: /^Given · \d\d:\d\d · Synthetic parent A$/ })).toBeVisible();
  await expect(reminders).toContainText("Next possible from");

  // The other parent sees the same, without a "Given" to press.
  const other = await secondParent(browser, page);
  try {
    await signIn(other.page, "browser-care-parent-b");
    await openJournal(other.page);
    const theirs = journal(other.page).getByRole("region", { name: "Reminders", exact: true });
    await expect(theirs.getByRole("button", { name: /^Given · \d\d:\d\d · Synthetic parent A$/ })).toBeVisible();
    await expect(theirs.getByRole("button", { name: "Given: Vitamin K, any time", exact: true })).toHaveCount(0);
  } finally {
    await other.context.close();
  }
  await reminders.getByRole("button", { name: "Dose history", exact: true }).click();
  await reminders.getByLabel("Medicine", { exact: true }).selectOption({ index: 1 });
  await expect(reminders.getByRole("region", { name: "Dose history", exact: true })).toContainText("Vitamin K");
  expect(await fitsTheScreen(page)).toBe(true);
});
