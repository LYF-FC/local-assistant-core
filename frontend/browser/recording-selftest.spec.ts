import { expect, test } from "@playwright/test";

// Proves, in every CI run, that the shared recording configuration is live: this synthetic test passes and must leave a
// video and a trace behind (the index lists both). It opens only the local synthetic harness page.
test("recording self-test: a passing synthetic page is recorded", async ({ page }) => {
  await test.step("open the local synthetic harness", async () => { await page.goto("/test-harness/meeting.html"); });
  await test.step("the harness page is present", async () => { await expect(page).toHaveTitle("Synthetic meeting component test"); });
  await page.waitForTimeout(500);
});
