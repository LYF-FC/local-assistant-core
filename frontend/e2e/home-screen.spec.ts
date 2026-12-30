import { expect, test } from "@playwright/test";

// Spec 133: what a phone reads when Butler is added to the Home Screen, served by the real web container and proxy.
// It does not show how an iPhone behaves: that needs a real phone.
test("the page names its Home Screen icon and the server delivers each file with its real type", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute("href", "/apple-touch-icon.png");
  const manifest = await request.get("/manifest.webmanifest");
  expect(manifest.status()).toBe(200);
  expect(manifest.headers()["content-type"]).toContain("application/manifest+json");
  expect(manifest.headers()["x-content-type-options"]).toBe("nosniff");
  const body = await manifest.json() as { name: string; display: string; start_url: string; scope: string; icons: { src: string; sizes: string }[] };
  expect(body).toMatchObject({ name: "Butler", display: "standalone", start_url: "/", scope: "/" });
  for (const [src, size] of [...body.icons.map(icon => [icon.src, Number(icon.sizes.split("x")[0])] as const), ["/apple-touch-icon.png", 180] as const]) {
    const icon = await request.get(src), bytes = await icon.body();
    expect(icon.headers()["content-type"], src).toContain("image/png");
    expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)], src).toEqual([size, size]);
  }
  // Nothing runs in the background and nothing asks to notify.
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)).toBe(0);
});
