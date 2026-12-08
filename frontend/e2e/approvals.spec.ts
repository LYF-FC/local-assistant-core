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

// Safety behaviour of the screen. Only the named response is replaced; everything else is the real stack.
const decisions = (id: string) => `**/api/v1/approvals/${id}/decide`;
const pendingList = (page: Page) => panel(page).getByRole("region", { name: "Pending requests", exact: true });
async function approve(page: Page) {
  await detail(page).getByRole("button", { name: "Approve", exact: true }).click();
  await detail(page).getByRole("button", { name: "Confirm approval", exact: true }).click();
}
async function hide(page: Page) {
  await page.evaluate(() => { Object.defineProperty(document, "hidden", { configurable: true, value: true }); document.dispatchEvent(new Event("visibilitychange")); });
}
async function gone(page: Page) {
  await expect(detail(page)).toHaveCount(0);
  await expect(pendingList(page)).toHaveCount(0);
}

test("a refused decision withdraws the decision controls", async ({ page }) => {
  const id = await seeded(page, "Synthetic refused request");
  await page.route(decisions(id), route => route.fulfill({ status: 409, json: { detail: "synthetic" } }));
  await approve(page);
  await expect(status(page)).toContainText("The server refused this action");
  await expect(detail(page)).toContainText("Synthetic refused request");
  for (const name of ["Approve", "Reject", "Cancel request"]) await expect(detail(page).getByRole("button", { name, exact: true })).toHaveCount(0);
});

test("an unconfirmed decision clears the screen and is not retried", async ({ page }) => {
  const id = await seeded(page, "Synthetic unconfirmed request");
  let sent = 0;
  await page.route(decisions(id), route => { sent += 1; return route.fulfill({ status: 500, json: { detail: "synthetic" } }); });
  await approve(page);
  await expect(status(page)).toContainText("The outcome is unknown");
  await gone(page);
  expect(sent).toBe(1);
});

for (const code of [403, 401]) {
  test(`a decision denied with ${code} clears the screen`, async ({ page }) => {
    const id = await seeded(page, `Synthetic denied ${code} request`);
    await page.route(decisions(id), route => route.fulfill({ status: code, json: { detail: "synthetic" } }));
    await approve(page);
    if (code === 401) await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
    else {
      await expect(status(page)).toContainText("outside your current access");
      await gone(page);
    }
  });
}

test("changing scope clears the shown content", async ({ page }) => {
  await seeded(page, "Synthetic scope request");
  await panel(page).getByLabel("Approval scope", { exact: true }).selectOption("member_a_private");
  await gone(page);
});

test("hiding the tab clears the shown content", async ({ page }) => {
  await seeded(page, "Synthetic hidden request");
  await hide(page);
  await expect(status(page)).toContainText("Approvals hidden.");
  await gone(page);
});

test("a read that answers after the tab was hidden is discarded", async ({ page }) => {
  const id = await seeded(page, "Synthetic late request");
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  let reached = false, answered = false;
  await page.route(`**/api/v1/approvals/${id}`, async route => {
    reached = true;
    const response = await route.fetch();
    await held;
    // The browser may already have aborted the request.
    await route.fulfill({ response }).catch(() => {});
    answered = true;
  });
  await detail(page).getByRole("button", { name: "Read request again", exact: true }).click();
  await expect.poll(() => reached).toBe(true);
  await hide(page);
  release();
  await expect.poll(() => answered).toBe(true);
  await expect(status(page)).toContainText("Approvals hidden.");
  await gone(page);
});

test("another member's request offers no cancellation", async ({ page }) => {
  const id = await seeded(page, "Synthetic other requester");
  await page.route(`**/api/v1/approvals/${id}`, async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), requested_by: "00000000-0000-4000-8000-000000000000" } });
  });
  await detail(page).getByRole("button", { name: "Read request again", exact: true }).click();
  await expect(detail(page)).toContainText("Only the requester can cancel this request.");
  await expect(detail(page).getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  await expect(detail(page).getByRole("button", { name: "Cancel request", exact: true })).toHaveCount(0);
});

test("an inbox card opens that request in the Approvals screen", async ({ page }) => {
  await seeded(page, "Synthetic inbox link request");
  await page.getByRole("navigation", { name: "Local records" }).getByRole("button", { name: "Attention inbox", exact: true }).click();
  const inbox = page.getByRole("region", { name: "Attention inbox", exact: true });
  await inbox.getByRole("combobox", { name: /^Inbox scope/ }).selectOption("household_shared");
  await inbox.getByRole("button", { name: "Refresh inbox", exact: true }).click();
  const read = page.waitForRequest(request => request.method() === "GET" && /\/api\/v1\/approvals\/[0-9a-f-]{36}$/.test(request.url()));
  await inbox.getByRole("region", { name: "Pending approvals", exact: true }).getByRole("button", { name: "Open in Approvals", exact: true }).first().click();
  const id = (await read).url().split("/").pop()!;
  await expect(detail(page)).toContainText(`Request ${id}`);
});

test("hiding the tab after a confirmed decision does not report it as unknown", async ({ page }) => {
  await seeded(page, "Synthetic confirmed then hidden");
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/v1/approvals/query", async route => { await held; await route.continue().catch(() => {}); });
  await approve(page);
  await expect(status(page)).toContainText("Server confirmed status: approved.");
  await hide(page);
  await expect(status(page)).toContainText("Approvals hidden.");
  release();
});
