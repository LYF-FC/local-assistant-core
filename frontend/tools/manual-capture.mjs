// One headed, explicitly recorded manual session against a synthetic stack. Started only by scripts/record-manual.sh.
// A fresh private context is used (never a personal browser profile, cookies or extensions); video and trace go to the
// invocation folder that the index reads. Close the browser window (or press Ctrl-C) to finish.
import { chromium } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const [, , url, label, directory, extraHost] = process.argv;
if (process.env.BUTLER_ENV !== "test") throw new Error("Manual capture requires the synthetic test environment (BUTLER_ENV=test)");
const target = new URL(url);
const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(target.hostname);
if (!loopback && target.hostname !== extraHost) throw new Error(`Refusing ${target.hostname}: only loopback or the explicitly allowed synthetic host may be recorded`);

const viewport = { width: 1280, height: 720 };
mkdirSync(directory, { recursive: true, mode: 0o700 });
const videos = join(directory, "video");
const browser = await chromium.launch({ headless: false });
const context = await browser.newContext({ viewport, recordVideo: { dir: videos, size: viewport }, ignoreHTTPSErrors: false });
await context.tracing.start({ screenshots: true, snapshots: true, sources: false });
const page = await context.newPage();
const started = new Date().toISOString();
await page.goto(url);
console.error(`Recording ${label}: close the browser window or press Ctrl-C to finish.`);
let finished = false;
async function finish() {
  if (finished) return;
  finished = true;
  const video = page.video();
  await context.tracing.stop({ path: join(directory, "trace.zip") }).catch(() => {});
  await context.close().catch(() => {});
  const videoPath = video ? await video.path().catch(() => "") : "";
  await browser.close().catch(() => {});
  writeFileSync(join(directory, "manual.json"), JSON.stringify({ schema_version: 1, label, url, started, ended: new Date().toISOString(), viewport, video_file: videoPath ? videoPath.split("/").pop() : "" }, null, 2));
  process.exit(0);
}
process.on("SIGINT", finish);
process.on("SIGTERM", finish);
browser.on("disconnected", finish);
page.on("close", finish);
await new Promise(() => {});
