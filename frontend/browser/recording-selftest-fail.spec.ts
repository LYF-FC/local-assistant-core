import { expect, test } from "@playwright/test";

// A deliberate failure, to prove that a failing test is recorded too. It is never part of CI: run it by hand with
// BUTLER_RECORDING_SELFTEST=fail scripts/test-local-browser.sh recording-selftest-fail.spec.ts (exit status 1 is the expected result).
test("recording self-test: a failing synthetic page is recorded", async ({ page }) => {
  test.skip(process.env.BUTLER_RECORDING_SELFTEST !== "fail", "Only runs when BUTLER_RECORDING_SELFTEST=fail");
  await test.step("open the local synthetic harness", async () => { await page.goto("/test-harness/meeting.html"); });
  await test.step("expect a title that is not there (deliberate)", async () => { await expect(page).toHaveTitle("This title does not exist", { timeout: 1000 }); });
});
