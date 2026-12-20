// Real-browser configuration for the Spec 117 family_alpha filing case. Not part of the default e2e run (`./e2e`) and
// not started by any hosted-CI script: only scripts/family-alpha-browser/run.sh starts it, inside its Node 26 browser
// container, against its own disposable stack. Video + trace are on for the test through the shared recording config.
import { defineConfig } from "@playwright/test";
import { recording } from "../recording.config";

for (const name of ["S117_RUN", "S117_SPKI_LIST", "S117_HOST_ALIAS", "BUTLER_E2E_ORIGIN"]) if (!process.env[name]) throw new Error(`${name} is required: start this through scripts/family-alpha-browser/run.sh`);
if (process.env.BUTLER_BROWSER_TESTS !== "1" || process.env.S117_ENV !== "family_alpha") throw new Error("This case runs only against the disposable family_alpha stack of run.sh");
const { use, outputDir } = recording("family-alpha-spec117");
export default defineConfig({
  testDir: __dirname, testMatch: "family-filing.spec.ts",
  workers: 1, retries: 0, timeout: 420_000, forbidOnly: true, failOnFlakyTests: true, outputDir,
  expect: { timeout: 30_000 },
  reporter: [["line"], ["json", { outputFile: `${process.env.S117_RUN}/report.json` }]],
  use: {
    baseURL: process.env.BUTLER_E2E_ORIGIN, ignoreHTTPSErrors: false, browserName: "chromium", timezoneId: "UTC", ...use,
    launchOptions: {
      // The container's `localhost` is not the host: keep the page's origin `https://localhost:<port>` (the API checks it)
      // and only resolve that name to the host's published loopback port. Certificate verification stays on: only a
      // certificate whose public key is this run's Caddy development CA (or its leaf) is accepted; no trust store is changed.
      args: [`--host-resolver-rules=MAP localhost ${process.env.S117_HOST_ALIAS}`, `--ignore-certificate-errors-spki-list=${process.env.S117_SPKI_LIST}`],
      chromiumSandbox: false, // a throwaway root container without the capabilities the sandbox needs
    },
  },
});
