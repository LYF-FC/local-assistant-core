import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

// Spec 127: which sign-in the page offers, by address and by what the server answered. A real browser with a mocked API:
// evidence about the page only, not about the server. The page is served under synthetic HTTPS names without any network.
const OUTSIDE = "https://butler.example.test", HOME = "https://localhost:8443", DEV = "http://127.0.0.1:15547";
type Answer = { status: number; body?: unknown } | "never";

async function open(page: Page, origin: string, first: Answer) {
  const server = { answer: first };
  await page.route(`${origin}/**`, async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v1/auth/oidc/status") {
      if (server.answer === "never") return;
      return route.fulfill({ status: server.answer.status, contentType: "application/json", body: JSON.stringify(server.answer.body ?? {}) });
    }
    if (url.pathname === "/api/v1/auth/session") return route.fulfill({ status: 401, contentType: "application/json", body: "{}" });
    if (url.pathname.startsWith("/api/")) return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "ok" }) });
    const asset = await fetch(DEV + url.pathname + url.search, { headers: { accept: route.request().headers().accept ?? "*/*" } });
    return route.fulfill({ status: asset.status, contentType: asset.headers.get("content-type") ?? "text/plain", body: Buffer.from(await asset.arrayBuffer()) });
  });
  await page.goto(origin + "/", { waitUntil: "domcontentloaded" });
  return server;
}
const password = (page: Page) => page.getByLabel("Password", { exact: true });
const outsideOnly = { status: 200, body: { enabled: true, browser: "unknown", local_sign_in: false } };

test("outside, no password field appears while the server has not answered", async ({ page }) => {
  await open(page, OUTSIDE, "never");
  await expect(page.getByText("Checking how to sign in…")).toBeVisible();
  await expect(password(page)).toHaveCount(0);
});

for (const status of [429, 500, 503]) {
  test(`outside, a failed check (${status}) shows no password field and can be repeated`, async ({ page }) => {
    const server = await open(page, OUTSIDE, { status });
    const again = page.getByRole("button", { name: "Try again", exact: true });
    await expect(again).toBeVisible();
    await expect(password(page)).toHaveCount(0);
    server.answer = outsideOnly;
    await again.click();
    await expect(page.getByText("Sign in with your household account.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Request approval for this browser", exact: true })).toBeVisible();
    await expect(password(page)).toHaveCount(0);
  });
}

test("outside, the server's answer removes the password field for good", async ({ page }) => {
  await open(page, OUTSIDE, outsideOnly);
  await expect(page.getByText("Sign in with your household account.")).toBeVisible();
  await expect(password(page)).toHaveCount(0);
});

test("another address keeps its password form when provider sign-in is off", async ({ page }) => {
  await open(page, OUTSIDE, { status: 404 });
  await expect(password(page)).toBeVisible();
});

for (const answer of ["never", { status: 503 }, { status: 403 }] as Answer[]) {
  test(`the home computer always offers the password (${answer === "never" ? "no answer" : answer.status})`, async ({ page }) => {
    await open(page, HOME, answer);
    await expect(password(page)).toBeVisible();
  });
}
