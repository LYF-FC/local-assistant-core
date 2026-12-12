import { expect, test } from "@playwright/test";
import type { BrowserContext, Page } from "@playwright/test";
test.skip(process.env.BUTLER_INBOX_BROWSER_TESTS !== "1", "Requires the inbox fixture phase with a fresh login budget");

// Real stack: built UI, API under the restricted runtime role and PostgreSQL, real login sessions and the
// synthetic records from scripts/inbox-browser-fixtures.py (member_b_private: 26 pending approvals, one failed
// filing, one unconfirmed notification, one delivered reminder, one overdue task). Runs in the inbox phase of
// scripts/test-containers.sh, whose `check` step then proves the run changed no approval, filing, notification,
// reminder or document row. The accounts are synthetic: browser-inbox-flow holds only member_b_private (no
// technical_admin); browser-installation-admin holds technical_admin and household_shared.
const PASSWORD = "synthetic-browser-password-only-0123456789";
const sessions = new Map<string, Awaited<ReturnType<BrowserContext["cookies"]>>>();
const READS = ["/api/v1/approvals/query", "/api/v1/calendars/briefing", "/api/v1/reminders/query", "/api/v1/filing/query", "/api/v1/notifications/query", "/api/v1/operations/read"];
const nav = (page: Page) => page.getByRole("navigation", { name: "Local records" });
const home = (page: Page) => page.getByRole("region", { name: "Home dashboard", exact: true });
const widget = (page: Page, name: string) => home(page).getByRole("region", { name, exact: true });
const status = (page: Page) => home(page).getByRole("status");
const refresh = (page: Page) => home(page).getByRole("button", { name: "Refresh Home", exact: true }).click();
function record(page: Page) {
  const seen: { method: string; path: string }[] = [];
  page.on("request", request => { const url = new URL(request.url()); if (url.pathname.startsWith("/api/")) seen.push({ method: request.method(), path: url.pathname }); });
  return seen;
}
const reads = (seen: { path: string }[]) => seen.filter(r => READS.includes(r.path));
async function login(page: Page, slug: string) {
  const cookies = sessions.get(slug);
  if (cookies) {
    await page.context().addCookies(cookies);
    const restored = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/session") && r.request().method() === "POST");
    await page.goto("/");
    await restored;
  } else {
    await page.goto("/");
    await page.getByLabel("Username", { exact: true }).fill(slug);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    const response = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/login") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await response;
    sessions.set(slug, await page.context().cookies());
  }
  await expect(nav(page)).toBeVisible();
}
const member = (page: Page) => login(page, "browser-inbox-flow");
const administrator = (page: Page) => login(page, "browser-installation-admin");

test("Home is the landing view, reads nothing until refreshed, then shows the real records without any decision control", async ({ page }) => {
  const seen = record(page);
  await member(page);
  await expect(home(page)).toBeVisible();
  await expect(nav(page).getByRole("button", { name: "Home", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("region", { name: "Memory", exact: true })).toHaveCount(0);
  for (const name of ["Agenda", "Pending approvals", "Reminders", "Failures", "Authorized search", "Infrastructure status"]) await expect(widget(page, name)).toBeVisible();
  await expect(widget(page, "Pending approvals")).toContainText("Not read yet. Press Refresh Home");
  await expect(home(page).getByLabel(/^Home scope/).locator("option")).toHaveText(["Member B — private"]);
  expect(reads(seen)).toHaveLength(0);

  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await expect(widget(page, "Agenda")).toContainText("Open due tasks shown:");
  await expect(widget(page, "Agenda")).not.toContainText("Agenda unavailable");
  const approvals = widget(page, "Pending approvals");
  await expect(approvals).toContainText("Awaiting a decision");
  await expect(approvals).toContainText("More pending approvals exist than are shown");
  await expect(approvals.getByRole("listitem")).toHaveCount(5);
  await expect(approvals.getByRole("button")).toHaveCount(1);
  await expect(approvals.getByRole("button", { name: "Open Approvals view", exact: true })).toBeVisible();
  await expect(home(page).getByRole("button", { name: /approve|reject|cancel|snooze|consume|acknowledge|retry|file|complete|send/i })).toHaveCount(0);
  await expect(widget(page, "Reminders")).toContainText("Synthetic inbox delivered reminder");
  await expect(widget(page, "Reminders")).toContainText("Delivered in-app; awaiting acknowledgement");
  await expect(widget(page, "Failures")).toContainText("Filing failed: 1 shown on the first page");
  await expect(widget(page, "Failures")).toContainText("Reminder notification delivery not confirmed: 1 shown on the first page");
  await expect(widget(page, "Failures")).toContainText("Filing outcome not confirmed: 0 shown on the first page");
  const text = await home(page).innerText();
  for (const hidden of ["SYNTHETIC-APPROVAL-PAYLOAD-MARKER", "synthetic-policy-1", "synthetic-other-member"]) expect(text).not.toContain(hidden);

  // One refresh: seven reads (no operations read for an account without technical_admin), all POST.
  const made = reads(seen);
  expect(made).toHaveLength(7);
  expect(made.every(r => r.method === "POST")).toBe(true);
  expect(made.filter(r => r.path === "/api/v1/filing/query")).toHaveLength(2);
  expect(made.filter(r => r.path === "/api/v1/notifications/query")).toHaveLength(2);
  expect(seen.some(r => r.path.startsWith("/api/v1/operations"))).toBe(false);
  expect(seen.some(r => /\/approvals\/[0-9a-f-]{36}|decide|cancel|consume|acknowledge|retry|schedule|action/.test(r.path))).toBe(false);
  expect(await page.evaluate(() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage), url: location.href }))).toEqual({ local: [], session: [], url: new URL(page.url()).origin + "/" });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("an account without technical_admin sees an explicit note, never an infrastructure read or inferred health", async ({ page }) => {
  const seen = record(page);
  await member(page);
  const infra = widget(page, "Infrastructure status");
  await expect(infra).toContainText("Not available for this account");
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await expect(infra).toContainText("Not available for this account");
  await expect(infra).toContainText("no health is inferred");
  await expect(infra.getByRole("button")).toHaveCount(0);
  await expect(infra).not.toContainText("Observed for this request");
  expect(seen.filter(r => r.path.includes("operations"))).toEqual([]);
});

test("a technical administrator sees the real observations with the same wording as Operations, and the link opens it", async ({ page }) => {
  const seen = record(page);
  await administrator(page);
  const infra = widget(page, "Infrastructure status");
  await expect(infra).toContainText("Not read yet");
  expect(seen.filter(r => r.path.includes("operations"))).toEqual([]);
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await expect(infra).toContainText("Observed for this request");
  await expect(infra).toContainText("Unknown does not mean healthy");
  await expect(infra).not.toContainText("Not available for this account");
  expect(seen.filter(r => r.path === "/api/v1/operations/read")).toHaveLength(1);
  expect(seen.filter(r => r.path.includes("operations") && r.path !== "/api/v1/operations/read")).toEqual([]);
  await infra.getByRole("button", { name: "Open Operations overview", exact: true }).click();
  await expect(page.getByRole("region", { name: "Operations overview", exact: true })).toBeVisible();
  await expect(home(page)).toHaveCount(0);
});

test("an expired view clears every widget and reads nothing more; leaving or hiding Home also discards it", async ({ page }) => {
  await page.clock.install();
  const seen = record(page);
  await member(page);
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await expect(widget(page, "Pending approvals")).toContainText("Awaiting a decision");
  const before = reads(seen).length;
  await page.clock.fastForward(61000);
  await expect(status(page)).toContainText("expired");
  for (const name of ["Agenda", "Pending approvals", "Reminders", "Failures"]) await expect(widget(page, name)).toContainText("This view expired");
  await expect(home(page)).not.toContainText("Awaiting a decision");
  await expect(home(page)).not.toContainText("Synthetic inbox delivered reminder");
  expect(reads(seen)).toHaveLength(before);

  // A new read, then another view: Home keeps nothing.
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await nav(page).getByRole("button", { name: "Memory", exact: true }).click();
  await nav(page).getByRole("button", { name: "Home", exact: true }).click();
  await expect(widget(page, "Pending approvals")).toContainText("Not read yet");
  await expect(home(page)).not.toContainText("Awaiting a decision");

  // A hidden tab clears too.
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await page.evaluate(() => { Object.defineProperty(document, "hidden", { configurable: true, value: true }); document.dispatchEvent(new Event("visibilitychange")); });
  await expect(status(page)).toContainText("Home hidden");
  await expect(home(page)).not.toContainText("Awaiting a decision");
  await page.evaluate(() => Object.defineProperty(document, "hidden", { configurable: true, value: false }));
});

test("a failed source is shown as unavailable, never empty, and does not hide the others", async ({ page }) => {
  await member(page);
  await page.route("**/api/v1/reminders/query", route => route.fulfill({ status: 500, json: { detail: "Synthetic injected source failure" } }));
  await refresh(page);
  await expect(status(page)).toContainText("Home loaded.");
  await expect(widget(page, "Reminders")).toContainText("Reminders unavailable. Delivery state is unknown.");
  await expect(widget(page, "Reminders")).not.toContainText("No scheduled or delivered reminder");
  await expect(widget(page, "Pending approvals")).toContainText("Awaiting a decision");
  await expect(widget(page, "Failures")).toContainText("Filing failed: 1 shown");
});

test("the search widget carries the keywords into Search records without running anything", async ({ page }) => {
  const seen = record(page);
  await member(page);
  await widget(page, "Authorized search").getByRole("button", { name: "Search from Home", exact: true }).click();
  await expect(status(page)).toContainText("Enter printable keywords");
  await expect(home(page)).toBeVisible();
  await home(page).getByLabel("Home search keywords", { exact: true }).fill("Synthetic home needle");
  await widget(page, "Authorized search").getByRole("button", { name: "Search from Home", exact: true }).click();
  const search = page.getByRole("region", { name: "Scoped record search", exact: true });
  await expect(search).toBeVisible();
  await expect(home(page)).toHaveCount(0);
  await expect(search.getByLabel("Search keywords", { exact: true })).toHaveValue("Synthetic home needle");
  await expect(search.getByLabel("Search scope", { exact: true })).toHaveValue("member_b_private");
  await expect(search.getByRole("status")).toContainText("have not been searched");
  expect(seen.filter(r => r.path.endsWith("/query") || r.path.includes("search"))).toEqual([]);
  await search.getByRole("button", { name: "Search records", exact: true }).click();
  await expect(search.getByRole("region", { name: "Task search results", exact: true })).toBeVisible();
  // Back on Home the box is empty again.
  await nav(page).getByRole("button", { name: "Home", exact: true }).click();
  await expect(home(page).getByLabel("Home search keywords", { exact: true })).toHaveValue("");
});

test("each widget link opens the view that owns its records", async ({ page }) => {
  await member(page);
  const back = async () => { await nav(page).getByRole("button", { name: "Home", exact: true }).click(); await expect(home(page)).toBeVisible(); };
  await widget(page, "Pending approvals").getByRole("button", { name: "Open Approvals view", exact: true }).click();
  await expect(page.getByRole("region", { name: "Approvals", exact: true })).toBeVisible();
  await back();
  await widget(page, "Failures").getByRole("button", { name: "Open Attention inbox", exact: true }).click();
  await expect(page.getByRole("region", { name: "Attention inbox", exact: true })).toBeVisible();
  await back();
  await widget(page, "Reminders").getByRole("button", { name: "Open my scoped reminders", exact: true }).click();
  await expect(page.getByRole("region", { name: "Private reminder inbox", exact: true })).toBeVisible();
  await back();
  await widget(page, "Agenda").getByRole("button", { name: "Open agenda in Calendar and briefing", exact: true }).click();
  await expect(page.getByRole("region", { name: "Calendar and briefing", exact: true })).toBeVisible();
});
