import { expect, test, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";
test.skip(process.env.BUTLER_APPROVALS_BROWSER_TESTS !== "1", "Requires a fresh synthetic browser fixture phase with no other pending household approvals");

// Real application, real API and the synthetic accounts from scripts/browser-fixtures.py. Requests are
// created through the API (the screen has no create control).
const PASSWORD = "synthetic-browser-password-only-0123456789";
let cookies: Awaited<ReturnType<BrowserContext["cookies"]>> | null = null;
const panel = (page: Page) => page.getByRole("region", { name: "Approvals", exact: true });
const detail = (page: Page) => panel(page).getByRole("article", { name: "Selected approval", exact: true });
const status = (page: Page) => panel(page).getByRole("status");

async function screen(page: Page) {
  await page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Approvals", exact: true }).click();
  await panel(page).getByLabel("Approval scope", { exact: true }).selectOption("household_shared");
}
async function login(page: Page) {
  if (cookies) { await page.context().addCookies(cookies); await page.goto("/"); }
  else {
    await page.goto("/");
    await page.getByLabel("Username", { exact: true }).fill("browser-routines-flow");
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
  }
  await expect(page.getByRole("navigation", { name: "Local records" })).toBeVisible();
  cookies = await page.context().cookies();
}
async function create(page: Page, note: string, expires_in: number): Promise<string> {
  return page.evaluate(async ({ note, expires_in }) => {
    const session = await (await fetch("/api/v1/auth/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json();
    const response = await fetch("/api/v1/approvals", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrf_token }, body: JSON.stringify({ scope: "household_shared", payload: { note }, expires_in }) });
    if (response.status !== 201) throw new Error(`Synthetic approval setup failed: ${response.status}`);
    return (await response.json()).id as string;
  }, { note, expires_in });
}
async function seeded(page: Page, note: string, expires_in = 900) {
  await login(page);
  const id = await create(page, note, expires_in);
  // Resuming the session rotates the CSRF token, so reload before using the screen.
  await page.reload();
  await expect(page.getByRole("navigation", { name: "Local records" })).toBeVisible();
  cookies = await page.context().cookies();
  await screen(page);
  await panel(page).getByRole("button", { name: "Load pending approvals", exact: true }).click();
  await panel(page).getByRole("button", { name: `Open request ${id}`, exact: true }).click();
  await expect(detail(page)).toContainText(note);
  return id;
}

for (const [button, confirmation, result] of [["Approve", "Confirm approval", "approved"], ["Reject", "Confirm rejection", "rejected"], ["Cancel request", "Confirm cancellation", "cancelled"]]) {
  test(`a pending synthetic request reaches ${result} after explicit confirmation`, async ({ page }) => {
    const id = await seeded(page, `Synthetic ${result} request`);
    await expect(detail(page)).toContainText("pending");
    await expect(detail(page)).toContainText("v0.1-record-only-1");
    await expect(detail(page).getByRole("button", { name: /consume/i })).toHaveCount(0);
    await detail(page).getByRole("button", { name: button, exact: true }).click();
    await detail(page).getByRole("button", { name: confirmation, exact: true }).click();
    await expect(status(page)).toContainText(`Server confirmed status: ${result}.`);
    await expect(detail(page)).toContainText(result);
    await expect(panel(page).getByRole("button", { name: `Open request ${id}`, exact: true })).toHaveCount(0);
  });
}

test("a request outside current access shows the denial message and no content", async ({ page, playwright, baseURL }) => {
  const peer: APIRequestContext = await playwright.request.newContext({ baseURL, extraHTTPHeaders: { Origin: new URL(baseURL!).origin } });
  const signedIn = await peer.post("/api/v1/auth/login", { data: { slug: "browser-inbox-flow", password: PASSWORD } });
  expect(signedIn.status()).toBe(200);
  const created = await peer.post("/api/v1/approvals", { headers: { "X-CSRF-Token": (await signedIn.json()).csrf_token }, data: { scope: "member_b_private", payload: { note: "Synthetic peer-only payload" } } });
  expect(created.status()).toBe(201);
  const foreign = (await created.json()).id as string;
  await peer.dispose();

  const mine = await seeded(page, "Synthetic visible request");
  // The screen only lists granted scopes, so point one read at the peer's id; the server answers it.
  await page.route(`**/api/v1/approvals/${mine}`, async route => route.fulfill({ response: await route.fetch({ url: route.request().url().replace(mine, foreign) }) }));
  await detail(page).getByRole("button", { name: "Read request again", exact: true }).click();
  await expect(status(page)).toContainText("outside your current access");
  await expect(detail(page)).toHaveCount(0);
  await expect(panel(page)).not.toContainText("Synthetic peer-only payload");
});

test("an expired request shows its expiry state and offers no decision", async ({ page }) => {
  test.setTimeout(120_000);
  await seeded(page, "Synthetic expiring request", 60);
  await expect(detail(page)).toContainText("expiry time passed", { timeout: 75_000 });
  await expect(detail(page).getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await detail(page).getByRole("button", { name: "Read request again", exact: true }).click();
  await expect(status(page)).toContainText("This request has expired.");
  await expect(detail(page)).toContainText("expired");
});
