import { defineConfig } from "@playwright/test";
import { recording } from "./recording.config";

if (process.env.BUTLER_BROWSER_TESTS !== "1" || process.env.BUTLER_ENV !== "test") throw new Error("Browser acceptance requires the disposable test environment");
const { use, ...shared } = recording("e2e");
export default defineConfig({
  testDir: "./e2e", workers: 1, retries: 0, timeout: 30000, ...shared,
  use: { baseURL: process.env.BUTLER_E2E_ORIGIN, ignoreHTTPSErrors: false, browserName: "chromium", ...use },
});
