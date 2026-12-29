/// <reference types="node" />
// Sections of the journal that share a key are mixed up by React: the import lost its preview at every refresh
// (hosted run 52627124712). This reads the panel as text; it does not render it.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

it("gives every journal section its own key", () => {
  const panel = readFileSync(fileURLToPath(new URL("./CarePanel.tsx", import.meta.url)), "utf8");
  const keys = Array.from(panel.matchAll(/<Care\w+ key=\{([^\s]+)\}/g), m => m[1]);
  expect(keys.length).toBeGreaterThan(1);
  expect(new Set(keys).size).toBe(keys.length);
});
