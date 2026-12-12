import { defineConfig } from "@playwright/test";
import { recording } from "./recording.config";
if (process.env.BUTLER_LOCAL_UI_TESTS !== "1" || process.env.BUTLER_ENV !== "test") throw new Error("Local browser checks require explicit synthetic test mode");
const { use, ...shared } = recording("local");
export default defineConfig({ testDir: "./browser", workers: 1, retries: 0, timeout: 30000, ...shared, use: { baseURL: "http://127.0.0.1:15547", browserName: "chromium", timezoneId: "UTC", ...use }, webServer: { command: "npm run dev -- --host 127.0.0.1 --port 15547 --strictPort", url: "http://127.0.0.1:15547/test-harness/meeting.html", reuseExistingServer: false, timeout: 30000 } });
