import { afterEach, expect, it, vi } from "vitest";
import { FilingError, originalPath, requestOriginal, type Filing } from "./filing-api";
import { ORIGINAL_NOT_READ, originalExplanation, originalReceipt, originalRefusal } from "./filing-reasons";
import type { Document } from "./documents-api";

const id = "11111111-1111-4111-8111-111111111111", owner = "22222222-2222-4222-8222-222222222222", exec = "33333333-3333-4333-8333-333333333333";
const root = "44444444-4444-4444-8444-444444444444", sha = "ab".repeat(32);
const doc = { id, owner_id: owner, scope: "household_shared", state: "active", revision: 2, can_edit: true, reviewed: false, sha256: sha, byte_size: 1234, filename: "synthetic.pdf", extraction: { status: "encrypted", engine: "poppler-text-v1", pages: 0, empty_pages: [] } } as unknown as Document;
const signal = new AbortController().signal;
function row(change: Partial<Filing> = {}): Filing {
  return { id: exec, document_id: id, owner_id: owner, scope: "household_shared", destination: "local_folder", state: "pending", revision: 1, plan_revision: 1, source_revision: 2, attempts: 0, next_attempt_at: "2026-11-22T10:00:00+00:00", resolved_at: null, reason: null, created_at: "2026-11-22T10:00:00+00:00", updated_at: "2026-11-22T10:00:00+00:00", scrubbed: false, ...change };
}
const reply = (body: unknown, status = 200) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
afterEach(() => vi.unstubAllGlobals());

it("sends one exact request bound to the document, revision, digest, size, derived path and root", async () => {
  const fetch = reply({ schema_version: 1, replayed: false, filing: row() }, 201); vi.stubGlobal("fetch", fetch);
  const created = await requestOriginal(doc, root, "csrf", signal);
  expect(created.replayed).toBe(false); expect(fetch).toHaveBeenCalledTimes(1);
  const [url, init] = fetch.mock.calls[0];
  expect(url).toBe("/api/v1/filing/request-original"); expect(init.credentials).toBe("same-origin"); expect(init.redirect).toBe("error"); expect(init.headers["X-CSRF-Token"]).toBe("csrf");
  expect(JSON.parse(init.body)).toEqual({
    scope: "household_shared", document_id: id, expected_document_revision: 2, acknowledge_local_folder: true, acknowledge_unchanged_original: true,
    consent: { acknowledge_exact_original: true, source_sha256: sha, source_byte_size: 1234, relative_path: `invoices/originals/${id}.pdf`, folder_root_id: root },
  });
  expect(originalPath(doc)).toBe(`invoices/originals/${id}.pdf`);
});

it.each([
  ["a document that is not copy-restricted", { extraction: { status: "ready" } }],
  ["no extraction record", { extraction: undefined }],
  ["a reviewed document", { reviewed: true }],
  ["a forgotten document", { state: "forgotten" }],
  ["a missing digest", { sha256: undefined }],
  ["a malformed digest", { sha256: "ABC" }],
  ["a missing size", { byte_size: undefined }],
])("never calls the server for %s", async (_name, change) => {
  const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
  await expect(requestOriginal({ ...doc, ...change } as unknown as Document, root, "c", signal)).rejects.toBeInstanceOf(FilingError);
  expect(fetch).not.toHaveBeenCalled();
});

it("refuses a root that is not a UUID without calling the server", async () => {
  const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
  await expect(requestOriginal(doc, "not-a-root", "c", signal)).rejects.toBeInstanceOf(FilingError);
  expect(fetch).not.toHaveBeenCalled();
});

it("does not retry a refusal and hides server text", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response("Private path invoices/originals/x", { status: 409 })); vi.stubGlobal("fetch", fetch);
  const error = await requestOriginal(doc, root, "c", signal).catch(e => e);
  expect(error).toBeInstanceOf(FilingError); expect(error.status).toBe(409); expect(error.message).not.toContain("originals/x"); expect(fetch).toHaveBeenCalledTimes(1);
});

it.each([
  ["another document", { document_id: "55555555-5555-4555-8555-555555555555" }],
  ["another revision", { source_revision: 3 }],
  ["the simulated destination", { destination: "synthetic" as const }],
  ["a scrubbed record", { scrubbed: true, document_id: null, plan_revision: null, source_revision: null }],
  ["another owner", { owner_id: "66666666-6666-4666-8666-666666666666" }],
])("rejects an answer for %s", async (_name, change) => {
  vi.stubGlobal("fetch", reply({ schema_version: 1, replayed: false, filing: { ...row(), ...change } }, 201));
  await expect(requestOriginal(doc, root, "c", signal)).rejects.toThrow("Invalid synthetic filing response");
});

it("rejects a malformed envelope", async () => {
  vi.stubGlobal("fetch", reply({ schema_version: 2, replayed: false, filing: row() }, 201));
  await expect(requestOriginal(doc, root, "c", signal)).rejects.toThrow("Invalid synthetic filing response");
});

it("words each state honestly: a copy only when filed, never a claim about content", () => {
  const name = "11111111-1111-4111-8111-111111111111.pdf";
  expect(originalReceipt({ state: "filed", reason: null, attempts: 1 }, name).headline).toMatch(/unchanged copy/);
  expect(originalReceipt({ state: "pending", reason: null, attempts: 0 }, name).where).toMatch(/Nothing has been written yet/);
  expect(originalReceipt({ state: "pending", reason: null, attempts: 1 }, name).where).toMatch(/may be being written/);
  expect(originalReceipt({ state: "unknown", reason: "ambiguous_outcome", attempts: 1 }, name).where).toMatch(/may or may not/);
  for (const state of ["failed", "cancelled"]) {
    const text = originalReceipt({ state, reason: "authority_expired", attempts: 0 }, name);
    expect(text.headline).toMatch(/Not filed/); expect(text.where).toMatch(/wrote no copy/); expect(text.next).toMatch(/never revived/);
  }
  expect(originalReceipt({ state: "failed", reason: "collision", attempts: 1 }, name).next).toMatch(/left unchanged/);
  expect(originalExplanation({ state: "cancelled", reason: "authority_expired", attempts: 0 })).toMatch(/fresh request/);
  expect(originalExplanation({ state: "failed", reason: "collision", attempts: 1 })).toMatch(/nothing was overwritten/);
  expect(ORIGINAL_NOT_READ).toMatch(/does not read, extract, convert or change/);
  expect(originalRefusal(409)).toMatch(/^Nothing was requested or written\./);
  expect(originalRefusal(422)).toMatch(/not set up or released/);
  expect(originalRefusal(null)).toMatch(/could not confirm/);
});
