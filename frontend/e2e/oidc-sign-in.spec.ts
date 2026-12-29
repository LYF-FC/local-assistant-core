import { devices, expect, test } from "@playwright/test";
import type { BrowserContext, Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { connect } from "node:tls";

// Spec 122 (provisional number): OIDC sign-in with locally linked accounts and approved browsers, on the real stack
// (browser, Caddy over TLS, API, PostgreSQL restricted role) against a fake provider behind its own throwaway authority.
// Switched on in the `oidc` phase of scripts/test-containers.sh. Desktop and phone run as separate approved browsers.
test.skip(process.env.BUTLER_OIDC_BROWSER_TESTS !== "1", "Requires the isolated OIDC phase");
test.describe.configure({ mode: "serial" });
test.setTimeout(120000);

const files = ["-f", resolve("../infra/core/compose.yml"), "-f", resolve("../infra/core/oidc-fake-provider.override.yml")];
const compose = (...args: string[]) => execFileSync("docker", ["compose", ...files, ...args], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
const admin = (...args: string[]) => compose("run", "--rm", "-T", "--no-deps", "migrate", "python", "-m", "app.oidc_admin", "--environment", "test", ...args);
// The disposable request-limit windows are cleared before each test (the limiter itself is unchanged; the last
// tests prove it still refuses). The fixture script is fed through the privileged migration container.
const freshBudget = () => execFileSync("docker", ["compose", ...files, "run", "--rm", "-T", "--no-deps", "migrate", "python", "-", "fresh-budget"], { input: readFileSync(resolve("../scripts/oidc-browser-fixtures.py")), stdio: ["pipe", "pipe", "pipe"] });
const { defaultBrowserType: _ignored, ...phone } = devices["Pixel 7"];

const PASSWORD = "synthetic-browser-password-only-0123456789";
const SESSION = "__Host-butler_session";
const DEVICE = "__Host-butler_browser";
const PROVIDER = "Synthetic household sign-in";
const credentials: string[] = []; // every code and state that crossed the callback, to be searched for in the logs

// --- restart diagnosis (cause unproven) -----------------------------------------------------------------------
// A hosted run failed with net::ERR_CERT_AUTHORITY_INVALID right after the API restart. Locally the restart leaves
// the fake provider's container and CA untouched, so these helpers only record facts, read-only, for the next run.
// The browser's certificate checks stay on; nothing here changes trust or sends application data.
const sha256 = (data: Buffer | string) => createHash("sha256").update(data).digest("hex");
type Unit = { id: string; startedAt: string };
function containerState(service: string): Unit {
  try {
    const id = compose("ps", "-a", "-q", service).trim().split("\n")[0];
    if (!id) return { id: "none", startedAt: "none" };
    const [full, startedAt] = execFileSync("docker", ["inspect", "--format", "{{.Id}} {{.State.StartedAt}}", id], { encoding: "utf8" }).trim().split(" ");
    return { id: full, startedAt };
  } catch (error) { return { id: `unreadable: ${(error as Error).message.split("\n")[0]}`, startedAt: "unreadable" }; }
}
/** SHA-256 of the certificate a server presents. The connection verifies against the given file, as the browser's copy does. */
function servedCertificate(host: string, port: number, servername: string, caFile: string | undefined): Promise<string> {
  return new Promise(done => {
    if (!caFile) { done("no CA file in the environment"); return; }
    const socket = connect({ host, port, servername, ca: readFileSync(caFile), rejectUnauthorized: true });
    const finish = (verdict: string) => {
      const peer = socket.getPeerCertificate();
      socket.destroy();
      done(`${peer && peer.raw ? sha256(peer.raw) : "no certificate readable"} (${verdict})`);
    };
    socket.on("error", (error: NodeJS.ErrnoException) => finish(`not verified: ${error.code ?? error.message}`));
    socket.once("secureConnect", () => finish("verified against the browser's copy"));
    socket.setTimeout(10000, () => finish("timeout"));
  });
}
function providerCaInContainer(): string {
  const dir = mkdtempSync(join(tmpdir(), "idp-ca-"));
  try {
    compose("cp", "fake_idp:/var/lib/butler-synthetic-filing/ca.crt", join(dir, "ca.crt"));
    return sha256(readFileSync(join(dir, "ca.crt")));
  } catch (error) { return `unreadable: ${(error as Error).message.split("\n")[0]}`; } finally { rmSync(dir, { recursive: true, force: true }); }
}
function fileHash(path: string | undefined) { try { return path ? sha256(readFileSync(path)) : "no file in the environment"; } catch { return "unreadable"; } }
async function snapshot(label: string) {
  const butler = new URL(process.env.BUTLER_E2E_ORIGIN ?? "https://localhost:18443");
  const state = {
    fake_idp: containerState("fake_idp"), api: containerState("api"), caddy: containerState("caddy"),
    idp_served_127_0_0_1_19443: await servedCertificate("127.0.0.1", 19443, "idp.localhost", process.env.BUTLER_CI_EXTRA_CA_FILE),
    butler_served: await servedCertificate(butler.hostname, Number(butler.port || 443), butler.hostname, process.env.BUTLER_CI_CA_FILE),
    idp_ca_in_container_sha256: providerCaInContainer(),
    idp_ca_browser_copy_sha256: fileHash(process.env.BUTLER_CI_EXTRA_CA_FILE),
    butler_ca_browser_copy_sha256: fileHash(process.env.BUTLER_CI_CA_FILE),
  };
  console.log(`[restart-diagnosis] ${label} ${JSON.stringify(state)}`);
  return state;
}
type Snapshot = Awaited<ReturnType<typeof snapshot>>;
function reportChanges(before: Snapshot, after: Snapshot) {
  const changed = (Object.keys(before) as (keyof Snapshot)[]).filter(key => JSON.stringify(before[key]) !== JSON.stringify(after[key]));
  console.log(`[restart-diagnosis] changed between before and after the restart: ${changed.length ? changed.join(", ") : "nothing"}`);
}
/** Origin and path only: no query string, so no code or state can be printed. */
const withoutQuery = (raw: string) => { try { const url = new URL(raw); return url.origin + url.pathname; } catch { return "unparseable URL"; } };

// The containers present when the run started: the log test must not read the logs of a recreated container.
const started: Record<string, string> = {};
const watched = ["api", "caddy", "fake_idp"];
test.beforeAll(() => { for (const service of watched) started[service] = containerState(service).id; });

type Jar = Awaited<ReturnType<BrowserContext["cookies"]>>;
const jars: Record<string, Jar> = {};
const shared = { desktopTask: "", phoneTask: "", privateTask: "" };

test.beforeEach(() => { freshBudget(); });

function watchCallbacks(page: Page) {
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.pathname !== "/api/v1/auth/oidc/callback") return;
    for (const key of ["code", "state"]) { const value = url.searchParams.get(key); if (value && value.length >= 20) credentials.push(value); }
  });
}
async function restore(page: Page, who: string) { if (jars[who]) await page.context().addCookies(jars[who]); }
async function keep(page: Page, who: string) { jars[who] = await page.context().cookies(); }
async function cookie(page: Page, name: string) { return (await page.context().cookies()).find(c => c.name === name); }
const session = (page: Page) => page.getByRole("region", { name: "Your session", exact: true });
const provider = (page: Page) => page.getByRole("heading", { name: PROVIDER, exact: true });
const denied = (page: Page) => page.getByRole("heading", { name: "Access denied", exact: true });

/** The person signs in at the provider's own page, then the browser returns to the callback. */
async function chooseAtProvider(page: Page, person: string) {
  await expect(provider(page)).toBeVisible();
  await page.getByRole("link", { name: person, exact: true }).click();
}
async function requestApproval(page: Page, tap: boolean) {
  await page.goto("/");
  const click = (name: string) => tap ? page.getByRole("link", { name, exact: true }).tap() : page.getByRole("link", { name, exact: true }).click();
  await click("Request approval for this browser");
  const button = page.getByRole("button", { name: "Request approval for this browser", exact: true });
  await (tap ? button.tap() : button.click());
  await expect(page.getByRole("heading", { name: "Approval requested", exact: true })).toBeVisible();
  const code = (await page.locator("strong").innerText()).trim();
  expect(code).toMatch(/^[A-Z0-9]{8}$/);
  // From a Home Screen icon there is no Back or Reload button (spec 133).
  await click("Back to Butler");
  await expect(page.getByRole("link", { name: "Check again", exact: true })).toBeVisible();
  return code;
}
async function enrolAndLink(page: Page, slug: string, person: string, tap: boolean) {
  const code = /code (\S+)/.exec(admin("enroll", "--slug", slug))![1];
  await page.goto("/");
  const link = page.getByRole("link", { name: "Link my account", exact: true });
  await (tap ? link.tap() : link.click());
  await page.getByLabel("Enrolment code").fill(code);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await chooseAtProvider(page, person);
  await expect(page.getByRole("heading", { name: "Pairing recorded", exact: true })).toBeVisible();
  // Recording the pairing links nothing: the person still cannot sign in until the operator confirms it.
  const pairings = admin("pairings");
  const match = new RegExp(`enrollment (\\S+) account ${slug} `).exec(pairings);
  expect(match, pairings).not.toBeNull();
  expect(pairings).not.toContain("synthetic-subject");
  admin("confirm-link", "--enrollment", match![1]);
}
async function signInAs(page: Page, person: string, tap: boolean) {
  await page.goto("/");
  const link = page.getByRole("link", { name: "Sign in with the household provider", exact: true });
  await expect(link).toBeVisible();
  await (tap ? link.tap() : link.click());
  await chooseAtProvider(page, person);
}
async function csrf(page: Page) {
  return page.evaluate(async () => (await (await fetch("/api/v1/auth/session", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json()).csrf_token as string);
}
async function call(page: Page, token: string, path: string, body: object) {
  return page.evaluate(async ({ token, path, body }) => {
    const response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": token }, body: JSON.stringify(body) });
    return { status: response.status, body: await response.json().catch(() => null) };
  }, { token, path, body });
}
async function status(page: Page, path: string) {
  return page.evaluate(async path => (await fetch(path, { credentials: "same-origin" })).status, path);
}
// Asked through the page's request context (same cookies, no page script): the API's own 403 page is served with
// `default-src 'none'`, so a fetch run inside it is blocked by the browser, correctly.
async function approvalState(page: Page) {
  const response = await page.request.get("/api/v1/auth/oidc/status");
  expect(response.status()).toBe(200);
  return (await response.json()).browser as string;
}
async function expectSignedOut(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
  await expect(session(page)).toHaveCount(0);
}

// --- desktop ------------------------------------------------------------------------------------------------

test.describe("desktop", () => {
  test("an unapproved browser sees the approval request only and cannot approve itself", async ({ page }) => {
    watchCallbacks(page);
    await page.goto("/");
    await expect(page.getByRole("region", { name: "Sign in with the household provider", exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Sign in with the household provider", exact: true })).toHaveCount(0);
    const code = await requestApproval(page, false);
    // Starting a sign-in before approval is refused before the provider is contacted.
    const refused = await page.goto("/api/v1/auth/oidc/login");
    expect(refused!.status()).toBe(403);
    await expect(denied(page)).toBeVisible();
    // The page cannot approve anything: its own status stays pending until the local operator acts.
    expect(await approvalState(page)).toBe("pending");
    admin("approve-browser", "--code", code, "--slug", "oidc-parent-a", "--label", "Synthetic desktop");
    expect(await approvalState(page)).toBe("approved");
    const device = await cookie(page, DEVICE);
    expect(device).toMatchObject({ secure: true, httpOnly: true, sameSite: "Lax", path: "/" });
    await keep(page, "desktop");
  });

  test("a valid provider account is not linked until the local operator confirms it", async ({ page }) => {
    watchCallbacks(page);
    await restore(page, "desktop");
    // Before confirmation the provider account is real but unlinked: no session, no user, no link.
    await signInAs(page, "Continue as Synthetic Parent A", false);
    await expect(denied(page)).toBeVisible();
    expect(await cookie(page, SESSION)).toBeUndefined();
    await enrolAndLink(page, "oidc-parent-a", "Continue as Synthetic Parent A", false);
    await keep(page, "desktop");
  });

  test("the linked parent signs in on an approved desktop with a normal session", async ({ page }) => {
    watchCallbacks(page);
    await restore(page, "desktop");
    await signInAs(page, "Continue as Synthetic Parent A", false);
    await expect(session(page)).toBeVisible();
    await expect(session(page)).toContainText("Synthetic Parent A");
    await expect(page.getByText("household_shared", { exact: true })).toBeVisible();
    await expect(page.getByText("member_a_private", { exact: true })).toBeVisible();
    await expect(page.getByText("member_b_private", { exact: true })).toHaveCount(0);
    expect(await cookie(page, SESSION)).toMatchObject({ secure: true, httpOnly: true, sameSite: "Strict", path: "/" });
    expect(await cookie(page, "__Host-butler_oidc")).toBeUndefined(); // the transaction cookie is gone
    expect(await page.evaluate(() => ({ local: localStorage.length, session: sessionStorage.length, cookie: document.cookie }))).toEqual({ local: 0, session: 0, cookie: "" });
    await page.reload();
    await expect(session(page)).toBeVisible();
    await page.screenshot({ path: "test-results/oidc-desktop-signed-in.png" });
    const token = await csrf(page);
    const created = await call(page, token, "/api/v1/tasks", { scope: "household_shared", title: "Synthetic shared update from desktop" });
    expect(created.status).toBe(201);
    shared.desktopTask = created.body.id;
    const own = await call(page, token, "/api/v1/tasks", { scope: "member_a_private", title: "Synthetic private task of parent A" });
    expect(own.status).toBe(201);
    shared.privateTask = own.body.id;
    // Provider sign-in never confers technical administration.
    expect(await status(page, "/api/v1/auth/scopes/technical_admin")).toBe(403);
    await keep(page, "desktop");
  });

  test("an older session is ended across the callback, but a refused callback leaves it alone", async ({ page, browser }) => {
    watchCallbacks(page);
    await restore(page, "desktop");
    await page.goto("/");
    await expect(session(page)).toBeVisible();
    const before = (await cookie(page, SESSION))!.value;
    // A failed provider answer must not sign the person out: the old session is kept.
    await page.goto("/api/v1/auth/oidc/login");
    await chooseAtProvider(page, "Continue as Synthetic Parent A with a wrong nonce");
    await expect(denied(page)).toBeVisible();
    expect((await cookie(page, SESSION))!.value).toBe(before);
    await page.goto("/");
    await expect(session(page)).toBeVisible();
    // A successful sign-in started while the old session is held ends that session although the Strict cookie is
    // not sent on the provider's cross-site redirect.
    await page.goto("/api/v1/auth/oidc/login");
    await chooseAtProvider(page, "Continue as Synthetic Parent A");
    await expect(session(page)).toBeVisible();
    const after = (await cookie(page, SESSION))!.value;
    expect(after).not.toBe(before);
    const probe = await browser.newContext({ baseURL: new URL(page.url()).origin });
    try {
      await probe.addCookies([{ name: SESSION, value: before, url: new URL(page.url()).origin, secure: true, httpOnly: true, sameSite: "Strict" }]);
      const old = await probe.newPage();
      await old.goto("/");
      expect(await status(old, "/api/v1/auth/me")).toBe(401);
    } finally { await probe.close(); }
    await keep(page, "desktop");
  });

  test("broken provider answers, unlinked people and replayed callbacks grant nothing", async ({ page }) => {
    watchCallbacks(page);
    await restore(page, "desktop");
    await page.goto("/");
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
    for (const person of [
      "Continue as Synthetic Stranger",
      "Continue as Synthetic Parent B",
      "Continue as Synthetic Parent A with a wrong nonce",
      "Continue as Synthetic Parent A with a wrong audience",
      "Continue as Synthetic Parent A with an expired token",
      "Decline to sign in",
    ]) {
      await page.goto("/api/v1/auth/oidc/login");
      await chooseAtProvider(page, person);
      await expect(denied(page), person).toBeVisible();
      expect(await cookie(page, SESSION), person).toBeUndefined();
      await expectSignedOut(page);
    }
    // A forged callback and an unknown state fail before any provider contact.
    for (const query of ["code=forged&state=forged", "state=forged", "error=access_denied&state=forged"]) {
      expect((await page.goto(`/api/v1/auth/oidc/callback?${query}`))!.status()).toBe(403);
    }
    // A good sign-in, then its callback replayed: the state is spent and nothing new is created.
    let callback = "";
    page.on("request", request => { if (new URL(request.url()).pathname === "/api/v1/auth/oidc/callback") callback = request.url(); });
    await signInAs(page, "Continue as Synthetic Parent A", false);
    await expect(session(page)).toBeVisible();
    const live = (await cookie(page, SESSION))!.value;
    expect(callback).not.toBe("");
    expect((await page.goto(callback))!.status()).toBe(403);
    await page.goto("/");
    await expect(session(page)).toBeVisible();
    expect((await cookie(page, SESSION))!.value).toBe(live);
    await keep(page, "desktop");
  });
});

// --- phone --------------------------------------------------------------------------------------------------

test.describe("phone", () => {
  test.use(phone);

  test("a phone is approved separately, linked to the other parent and signs in on a small screen", async ({ page }) => {
    watchCallbacks(page);
    const code = await requestApproval(page, true);
    admin("approve-browser", "--code", code, "--slug", "oidc-parent-b", "--label", "Synthetic phone");
    await enrolAndLink(page, "oidc-parent-b", "Continue as Synthetic Parent B", true);
    await signInAs(page, "Continue as Synthetic Parent B", true);
    await expect(session(page)).toBeVisible();
    await expect(session(page)).toContainText("Synthetic Parent B");
    await expect(page.getByText("member_b_private", { exact: true })).toBeVisible();
    await expect(page.getByText("member_a_private", { exact: true })).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: "test-results/oidc-phone-signed-in.png" });
    expect(await cookie(page, SESSION)).toMatchObject({ secure: true, httpOnly: true, sameSite: "Strict" });
    await keep(page, "phone");
  });

  test("the sign-in controls are large enough to tap and fit the screen", async ({ browser, baseURL }) => {
    const context = await browser.newContext({ ...phone, baseURL });
    try {
      const fresh = await context.newPage();
      await fresh.goto("/");
      const link = fresh.getByRole("link", { name: "Request approval for this browser", exact: true });
      const box = (await link.boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(phone.viewport!.width);
      expect(await fresh.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    } finally { await context.close(); }
  });

  test("the other parent's phone reads the shared update, keeps its own private scope and is denied the rest", async ({ page }) => {
    watchCallbacks(page);
    await restore(page, "phone");
    await page.goto("/");
    await expect(session(page)).toBeVisible();
    const token = await csrf(page);
    const seen = await call(page, token, `/api/v1/tasks/${shared.desktopTask}/read`, { scope: "household_shared" });
    expect(seen.status).toBe(200);
    expect(seen.body.title).toBe("Synthetic shared update from desktop");
    const own = await call(page, token, "/api/v1/tasks", { scope: "member_b_private", title: "Synthetic private task of parent B" });
    expect(own.status).toBe(201);
    const update = await call(page, token, "/api/v1/tasks", { scope: "household_shared", title: "Synthetic shared update from phone" });
    expect(update.status).toBe(201);
    shared.phoneTask = update.body.id;
    // The other parent's private scope, technical administration and a write into either are denied.
    expect([403, 404]).toContain((await call(page, token, `/api/v1/tasks/${shared.privateTask}/read`, { scope: "member_a_private" })).status);
    expect((await call(page, token, "/api/v1/tasks", { scope: "member_a_private", title: "Synthetic forbidden write" })).status).toBe(403);
    expect(await status(page, "/api/v1/auth/scopes/member_a_private")).toBe(403);
    expect(await status(page, "/api/v1/auth/scopes/technical_admin")).toBe(403);
  });

  test("a phone approved for one parent cannot sign in as the other", async ({ page }) => {
    watchCallbacks(page);
    await restore(page, "phone");
    await page.goto("/");
    await page.getByRole("button", { name: "Sign out", exact: true }).tap();
    await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
    await page.goto("/api/v1/auth/oidc/login");
    await chooseAtProvider(page, "Continue as Synthetic Parent A");
    await expect(denied(page)).toBeVisible();
    expect(await cookie(page, SESSION)).toBeUndefined();
    await signInAs(page, "Continue as Synthetic Parent B", true);
    await expect(session(page)).toContainText("Synthetic Parent B");
    await keep(page, "phone");
  });
});

// --- shared work seen from the first device -------------------------------------------------------------------

test("the desktop sees the update saved on the phone and still has its own private access", async ({ page }) => {
  watchCallbacks(page);
  await restore(page, "desktop");
  await page.goto("/");
  await expect(session(page)).toBeVisible();
  const token = await csrf(page);
  const seen = await call(page, token, `/api/v1/tasks/${shared.phoneTask}/read`, { scope: "household_shared" });
  expect(seen.status).toBe(200);
  expect(seen.body.title).toBe("Synthetic shared update from phone");
  expect((await call(page, token, `/api/v1/tasks/${shared.privateTask}/read`, { scope: "member_a_private" })).status).toBe(200);
});

// --- the provider is lost, the local sign-in remains ----------------------------------------------------------

test("with the provider unreachable sign-in fails closed and the local password still works", async ({ page, browser, baseURL }) => {
  watchCallbacks(page);
  await restore(page, "desktop");
  compose("pause", "fake_idp");
  try {
    const response = await page.goto("/api/v1/auth/oidc/login");
    expect(response!.status()).toBe(503);
    await expect(page.getByRole("heading", { name: "Sign-in unavailable", exact: true })).toBeVisible();
    expect((await cookie(page, "__Host-butler_oidc"))).toBeUndefined();
  } finally { compose("unpause", "fake_idp"); }
  // Recovery path: the existing local sign-in, with no provider involved.
  const other = await browser.newContext({ baseURL });
  try {
    const recovery = await other.newPage();
    await recovery.goto("/");
    await recovery.getByLabel("Username", { exact: true }).fill("oidc-operator");
    await recovery.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await recovery.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(session(recovery)).toBeVisible();
  } finally { await other.close(); }
});

// --- revocation, restart ----------------------------------------------------------------------------------

test("revoking the phone browser ends its session and it cannot return", async ({ browser, baseURL }) => {
  const listing = admin("browsers");
  const row = /browser (\S+) approved code \S+ account oidc-parent-b label Synthetic phone/.exec(listing);
  expect(row, listing).not.toBeNull();
  const context = await browser.newContext({ ...phone, baseURL });
  try {
    await context.addCookies(jars.phone);
    const page = await context.newPage();
    watchCallbacks(page);
    await page.goto("/");
    await expect(session(page)).toBeVisible();
    expect(admin("revoke-browser", "--id", row![1])).toContain("sessions revoked");
    await page.getByRole("button", { name: "Refresh session", exact: true }).click();
    await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
    expect((await page.goto("/api/v1/auth/oidc/login"))!.status()).toBe(403);
    // It does not come back by asking again with the same cookie, either.
    expect((await page.request.post("/api/v1/auth/oidc/browser", { headers: { Origin: new URL(page.url()).origin } })).status()).toBe(403);
  } finally { await context.close(); }
});

test("revoking a link ends the session, and a restart of the API keeps it ended", async ({ page }) => {
  watchCallbacks(page);
  page.on("requestfailed", request => console.log(`[restart-diagnosis] request failed: ${withoutQuery(request.url())} ${request.failure()?.errorText ?? ""}`));
  await restore(page, "desktop");
  await page.goto("/");
  await expect(session(page)).toBeVisible();
  expect(admin("revoke-link", "--slug", "oidc-parent-a")).toContain("sessions revoked");
  await page.getByRole("button", { name: "Refresh session", exact: true }).click();
  await expect(page.getByRole("form", { name: "Sign in", exact: true })).toBeVisible();
  // The product only deletes the session cookie on sign-out, so the revoked desktop cookie stays in the browser.
  const oldSession = (await cookie(page, SESSION))?.value;
  const before = await snapshot("before the restart");
  // --no-deps keeps the restart to the API alone. It is not a proven fix for the failure seen on the hosted runner.
  compose("restart", "--no-deps", "api");
  compose("up", "-d", "--no-deps", "--wait", "--wait-timeout", "120", "api");
  const after = await snapshot("after the restart");
  reportChanges(before, after);
  try {
    await expectSignedOut(page);
    await page.goto("/api/v1/auth/oidc/login");
  } catch (error) {
    reportChanges(before, await snapshot("at the navigation failure"));
    throw error;
  }
  await chooseAtProvider(page, "Continue as Synthetic Parent A");
  await expect(denied(page)).toBeVisible(); // the link is revoked: a valid provider account no longer signs in
  // A denied callback issues no session: the cookie is absent or is exactly the old, already revoked one ...
  const afterDenied = (await cookie(page, SESSION))?.value;
  if (afterDenied !== undefined) expect(afterDenied, "a new session cookie was issued by the denied sign-in").toBe(oldSession);
  // ... and the server refuses whatever the browser still holds (real shape: 401 {"detail":"Access denied"}).
  const check = await page.request.post("/api/v1/auth/session", { headers: { "Content-Type": "application/json", Origin: new URL(page.url()).origin }, data: {} });
  expect(check.status()).toBe(401);
  expect(await check.json()).toEqual({ detail: "Access denied" });
  await expectSignedOut(page);
});

// --- the request limiter, then the logs ------------------------------------------------------------------------

test("the enrolment limiter still refuses a burst of wrong codes", async ({ page }) => {
  await page.goto("/");
  const statuses = await page.evaluate(async () => {
    const results: number[] = [];
    for (let i = 0; i < 14; i += 1) {
      const response = await fetch("/api/v1/auth/oidc/enroll", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: "code=wrong-synthetic-code" });
      results.push(response.status);
    }
    return results;
  });
  expect(statuses.slice(0, 5).every(code => code === 403)).toBe(true);
  expect(statuses).toContain(429);
});

test("no authorization code or state reached the access logs, and the callback path itself is logged redacted", async () => {
  expect(credentials.length).toBeGreaterThan(10);
  // A recreated container starts with empty logs, which would make every "not in the logs" check below pass for nothing.
  for (const service of watched) expect(containerState(service).id, `${service} was recreated since the run started`).toBe(started[service]);
  const logs = compose("logs", "--no-color", "api", "caddy", "web", "fake_idp");
  for (const value of new Set(credentials)) expect(logs.includes(value), "a callback credential appeared in a log").toBe(false);
  expect(logs).toContain("/api/v1/auth/oidc/callback?[redacted]");
  expect(logs).not.toMatch(/oidc\/callback\?(code|state|error)=/);
  expect(logs).not.toContain("synthetic-oidc-client-secret");
});
