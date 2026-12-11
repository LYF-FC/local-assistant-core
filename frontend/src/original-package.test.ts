import { expect, it } from "vitest";
import { originalPackage } from "./original-package";
import { storedEntries } from "./test-support/stored-zip";

const id = "11111111-1111-4111-8111-111111111111", sha = "ab".repeat(32);

it("packages only the unchanged original and its checksum line under generated names", () => {
  const original = new Uint8Array([0xef, 0xbb, 0xbf, 13, 10, 0, 255, 37]);
  const pack = originalPackage(`${id}-v3.pdf`, original, sha);
  expect(pack.filename).toBe(`${id}-v3-original-with-checksum.zip`);
  const entries = storedEntries(pack.bytes);
  expect(entries.map(e => e.name)).toEqual([`${id}-v3.pdf`, "SHA256SUMS"]);
  expect([...entries[0].data]).toEqual([...original]);
  expect(new TextDecoder().decode(entries[1].data)).toBe(`${sha}  ${id}-v3.pdf\n`);
});

it("is deterministic and writes the standard CRC-32", () => {
  const bytes = new TextEncoder().encode("123456789");
  const first = originalPackage(`${id}-v1.txt`, bytes, sha);
  expect(originalPackage(`${id}-v1.txt`, bytes, sha).bytes).toEqual(first.bytes);
  expect(storedEntries(first.bytes)[0].crc).toBe(0xcbf43926);
});
