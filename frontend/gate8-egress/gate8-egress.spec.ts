import { expect, test, type Page } from "@playwright/test";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

// Gate 8 case G8-A: the parent-facing local journey while the api container is cut from a synthetic "external" network.
// Started only by scripts/gate8-egress/run.sh, which owns every Docker action (create, connect, disconnect, remove) and
// proves reachability from inside the api container. This test only does what a parent does in a browser, and takes turns
// with the shell through marker files in G8_HANDSHAKE:
//   test: ready -> shell: cut-ok -> test: journey-done -> shell: reconnected -> test: finished.   Either side: abort.
// It does NOT show queued external work, pending/unavailable external-destination states, or exactly-once delivery after
// reconnect: the app has no outbound integration besides the local model relay (Gates 5 and 7). Synthetic data only.
const need = (name: string): string => { const v = process.env[name]; if (!v) throw new Error(`${name} is required: start this through scripts/gate8-egress/run.sh`); return v; };
const RUN = need("G8_RUN"), RUN_ID = need("G8_RUN_ID"), HS = need("G8_HANDSHAKE"), PASSWORD = need("G8_OWNER_PASSWORD");
const TASK = `Gate 8 cut-time task ${RUN_ID}`;
const nav = (page: Page) => page.getByRole("navigation", { name: "Local records" });
const taskPanel = (page: Page) => page.getByRole("region", { name: "Tasks and agenda", exact: true });
const controls = (page: Page) => page.getByRole("region", { name: "Private task reminder", exact: true });

const mark = (name: string) => writeFileSync(join(HS, name), new Date().toISOString());
async function waitFor(name: string, seconds = 180) {
  for (let i = 0; i < seconds * 2; i++) {
    if (existsSync(join(HS, "abort"))) throw new Error(`the shell aborted the case (waiting for ${name}): ${readFileSync(join(HS, "abort"), "utf8")}`);
    if (existsSync(join(HS, name))) return;
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error(`timed out waiting for the shell marker ${name}`);
}

async function openTasks(page: Page) {
  await nav(page).getByRole("button", { name: "Tasks and agenda", exact: true }).click();
  await taskPanel(page).getByLabel("Task access", { exact: true }).selectOption("member_a_private");
  await expect(page.getByRole("button", { name: "Add task", exact: true })).toBeEnabled();
}
const readTask = async (page: Page) => {
  await page.getByRole("button", { name: TASK, exact: true }).click();
  await expect(page.getByRole("article", { name: "Selected task", exact: true })).toContainText(TASK);
};
async function openReminder(page: Page) {
  await nav(page).getByRole("button", { name: "My reminders", exact: true }).click();
  await page.getByLabel("Reminder access", { exact: true }).selectOption("member_a_private");
  await expect(page.getByRole("button", { name: "My reminder preferences", exact: true })).toBeEnabled();
  // The inbox opens on "Delivered"; a freshly scheduled reminder is listed only under "Scheduled" (as in e2e/reminders.spec.ts).
  await page.getByLabel("Reminder state", { exact: true }).selectOption("scheduled");
  const row = page.getByRole("button", { name: TASK, exact: true });
  await expect(row).toBeEnabled();   // bounded by the 30 s expect timeout: a missing row fails fast instead of hanging in click()
  await row.click();
  await expect(page.getByRole("article", { name: "Selected private reminder", exact: true })).toContainText(/scheduled/i);
}
async function signedIn(page: Page) {
  await expect(nav(page)).toBeVisible();
  await openTasks(page);
}

test("Gate 8 G8-A: the local task and reminder journey works, survives reload and exists once while the api is cut from the external sentinel network", async ({ page }) => {
  const evidence: Record<string, unknown> = { runId: RUN_ID, task: TASK, notShown: ["queued external work", "pending or unavailable external-destination states", "exactly-once delivery after reconnect"] };
  const note = (name: string, value: unknown) => { evidence[name] = value; writeFileSync(join(RUN, "evidence.json"), JSON.stringify(evidence, null, 2)); };
  try {
    await test.step("sign in and open Tasks before the cut", async () => {
      await page.goto("/");
      await page.getByLabel("Username", { exact: true }).fill("g8-owner");
      await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
      const login = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login") && r.request().method() === "POST");
      await page.getByRole("button", { name: "Sign in", exact: true }).click();
      expect((await login).status()).toBe(200);
      await signedIn(page);
      await expect(page.getByRole("button", { name: TASK, exact: true })).toHaveCount(0);
      mark("ready");
    });

    await test.step("wait while the shell proves the control, cuts the attachment and proves it is cut", async () => {
      await waitFor("cut-ok");
      note("cutSeenAt", new Date().toISOString());
    });

    await test.step("while cut: create a private task through the real form", async () => {
      await page.getByRole("button", { name: "Add task", exact: true }).click();
      const form = page.getByRole("form", { name: "New task", exact: true });
      await form.getByLabel("Task title", { exact: true }).fill(TASK);
      await form.getByLabel("Task details", { exact: true }).fill("Synthetic Gate 8 task made while the external network is cut");
      const response = page.waitForResponse(r => r.url().endsWith("/api/v1/tasks") && r.request().method() === "POST");
      await form.getByRole("button", { name: "Save task", exact: true }).click();
      const created = await response;
      expect(created.status()).toBe(201);
      const row = await created.json();
      note("taskId", row.id);
      await expect(form).toHaveCount(0);
      await expect(page.getByRole("button", { name: TASK, exact: true })).toBeEnabled();
      await readTask(page);
    });

    await test.step("while cut: schedule and read a private reminder for it", async () => {
      await expect(controls(page).getByRole("button", { name: "Schedule reminder", exact: true })).toBeEnabled();
      await controls(page).getByRole("button", { name: "Schedule reminder", exact: true }).click();
      const form = page.getByRole("form", { name: "Schedule task reminder", exact: true });
      const when = new Date(Date.now() + 3600_000);
      await form.getByLabel("Remind me at (your local time)", { exact: true }).fill(new Date(when.getTime() - when.getTimezoneOffset() * 60000).toISOString().slice(0, 16));
      const response = page.waitForResponse(r => r.url().endsWith("/api/v1/reminders/schedule"));
      await form.getByRole("button", { name: "Save reminder", exact: true }).click();
      const scheduled = await response;
      expect(scheduled.status()).toBeLessThan(300);
      expect((await scheduled.json()).state).toBe("scheduled");
      await expect(form).toHaveCount(0);
      await openReminder(page);
    });

    await test.step("while cut: a page reload keeps the task and the reminder", async () => {
      await page.reload();
      await signedIn(page);
      await readTask(page);
      await openReminder(page);
      mark("journey-done");
    });

    await test.step("after reconnect: reload again, the task and the reminder are there once", async () => {
      await waitFor("reconnected");
      await page.reload();
      await signedIn(page);
      await expect(page.getByRole("button", { name: TASK, exact: true })).toHaveCount(1);
      await readTask(page);
      await openReminder(page);
      mark("finished");
    });
  } catch (error) {
    try { writeFileSync(join(HS, "abort-from-test"), String(error)); } catch { /* the shell also sees the failed exit code */ }
    throw error;
  }
});
