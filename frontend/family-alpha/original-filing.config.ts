// Real-browser configuration for the Spec 119 "File original" case on a disposable family_alpha stack. Not part of the
// default e2e run (`./e2e`) and not started by any hosted-CI script: only scripts/original-filing-browser/run.sh starts it,
// twice (S119_PHASE=file, then S119_PHASE=restart after it restarted the whole stack), inside its Node 26 browser container.
// Video + trace are on for each test through the shared recording config.
import { defineConfig } from "@playwright/test";
import { recording } from "../recording.config";

for (const name of ["S119_RUN", "S119_REPORT", "S119_SPKI_LIST", "S119_HOST_ALIAS", "S119_PHASE", "BUTLER_E2E_ORIGIN"]) if (!process.env[name]) throw new Error(`${name} is required: start this through scripts/original-filing-browser/run.sh`);
if (process.env.BUTLER_BROWSER_TESTS !== "1" || process.env.S119_ENV !== "family_alpha") throw new Error("This case runs only against the disposable family_alpha stack of run.sh");
const { use, outputDir } = recording(`family-alpha-spec119-${process.env.S119_PHASE}`);
export default defineConfig({
  testDir: ".", testMatch: "original-filing.spec.ts",
  workers: 1, retries: 0, timeout: 420_000, forbidOnly: true, failOnFlakyTests: true, outputDir,
  expect: { timeout: 30_000 },
  reporter: [["line"], ["json", { outputFile: process.env.S119_REPORT }]],
  use: {
    baseURL: process.env.BUTLER_E2E_ORIGIN, ignoreHTTPSErrors: false, browserName: "chromium", timezoneId: "UTC", ...use,
    launchOptions: {
      // The container's `localhost` is not the host: keep the page's origin `https://localhost:<port>` (the API checks it)
      // and only resolve that name to the host's published loopback port. Certificate verification stays on: only a
      // certificate whose public key is this run's Caddy development CA (or its leaf) is accepted; no trust store is changed.
      args: [`--host-resolver-rules=MAP localhost ${process.env.S119_HOST_ALIAS}`, `--ignore-certificate-errors-spki-list=${process.env.S119_SPKI_LIST}`],
      chromiumSandbox: false, // a throwaway root container without the capabilities the sandbox needs
    },
  },
});
