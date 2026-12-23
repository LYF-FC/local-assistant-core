/// <reference types="node" />
// Spec 121: static proof that the import preview is a named landmark. The mobile browser tests find it with
// getByRole("region", { name: "Import preview" }); a generic div with aria-label has no region role, so the
// preview was invisible to them (recorded browser failure at d2fab60b). This reads the component and the spec as
// text; it does not render the component or run a browser.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, it } from "vitest";

const read = (path: string) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), "utf8");
const component = read("./CareImport.tsx"), spec = read("../e2e/care-import.spec.ts");

it("renders the import preview as a section with an accessible name, opened and closed as a section", () => {
  expect(component.match(/<section aria-label="Import preview">/g)).toHaveLength(1);
  expect(component).not.toMatch(/<div aria-label="Import preview"/);
  const open = component.indexOf('<section aria-label="Import preview">');
  expect(component.indexOf("</section>}", open)).toBeGreaterThan(open);
});

it("is still found by the browser spec as a region by exact name", () => {
  expect(spec).toContain('page.getByRole("region", { name: "Import preview", exact: true })');
});
