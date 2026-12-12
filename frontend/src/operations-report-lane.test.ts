/// <reference types="node" />
// Spec 107: static proof that the existing container browser lane selects the operations report cases.
// This reads the lane script and the spec file as text. It shows the cases are named, are inside the group the
// lane enables, and are not skipped or focused; it does not run a browser.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const read = (path: string) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), "utf8");
const lane = read("../../scripts/test-containers.sh"), runner = read("../../scripts/test-ci-browser.sh"), spec = read("../e2e/calendars.spec.ts");
const titles = [
  "operations audit report is explicit, makes exactly four reads and shows fixed counts, states and limits",
  "operations audit report shows a missing stream as unavailable and never as zero",
  "operations audit report shows one fixed message and no report when all four reads fail",
  "operations audit report expires after sixty seconds and is cleared",
  "operations audit report discards a response that arrives after the tab is hidden",
  "operations audit report clears everything when one read returns 403 while another is in flight",
  "operations audit report is not shown, and nothing is requested, without technical administration",
  "operations audit report is discarded when the session is signed out while a read is in flight",
];

it("runs calendars.spec.ts in the container lane with the variable that file requires", () => {
  const line = lane.split("\n").find(l => l.includes("calendars.spec.ts") && l.includes("test-ci-browser.sh"));
  expect(line).toContain("BUTLER_CALENDAR_BROWSER_TESTS=1");
  expect(runner).toContain('npm run test:e2e -- "$@"');
  expect(spec).toContain('test.skip(process.env.BUTLER_CALENDAR_BROWSER_TESTS!=="1"');
});
it("keeps every report case inside the operations overview group, named once, and neither skipped nor focused", () => {
  const start = spec.indexOf("test.describe.serial('operations overview'"), end = spec.indexOf("test.describe.serial('scoped record search'");
  expect(start).toBeGreaterThan(0);
  expect(end).toBeGreaterThan(start);
  const group = spec.slice(start, end);
  for (const title of titles) expect(group.split(`test('${title}'`).length - 1, title).toBe(1);
  expect(spec).not.toMatch(/\btest\.(only|fixme|fail)\b|\bdescribe\.(only|skip)\b/);
  expect(spec.match(/test\.skip\(/g)).toHaveLength(1);
});
