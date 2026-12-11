import { afterEach, expect, it, vi } from "vitest";
import type { Document } from "./documents-api";
import { collectHistory, historyMarkdown, historyPackage } from "./history-export";
import { storedEntries } from "./test-support/stored-zip";

const id = "11111111-1111-4111-8111-111111111111", owner = "22222222-2222-4222-8222-222222222222", stamp = "2026-12-01T10:00:00Z";
const hash = (n: number) => n.toString(16).padStart(64, "0");
const snapshot = (revision: number, change: Record<string, unknown> = {}) => ({
  id, owner_id: owner, scope: "member_a_private", state: "active", revision, created_at: stamp, updated_at: stamp, title: `Synthetic title ${revision}`,
  filename: "synthetic.txt", source_reference: "Synthetic source", reviewed: revision % 2 === 0, sha256: hash(revision), byte_size: 20, line_count: 1,
  text_origin: "original_utf8", content_text: `Synthetic text of revision ${revision}`, ...change,
});
const row = (revision: number): Document => ({ ...snapshot(revision), can_edit: true } as unknown as Document);
const item = (revision: number, change: Record<string, unknown> = {}) => ({ revision, actor_id: owner, operation: revision === 1 ? "uploaded" : "corrected", created_at: stamp, snapshot: snapshot(revision, change) });
// Server-shaped pages: 25 revisions per page, `next_cursor` the last revision of a full page that has more.
function server(total: number, tweak: (after: number, body: Record<string, unknown>) => Record<string, unknown> | number = (_a, b) => b) {
  const calls: number[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: { body: string }) => {
    const { after } = JSON.parse(init.body) as { after: number };
    calls.push(after);
    const items = Array.from({ length: Math.max(0, Math.min(25, total - after)) }, (_, i) => item(after + i + 1));
    const body = { schema_version: 1, document_id: id, current_revision: total, state: "active", items, next_cursor: total - after > 25 ? after + 25 : null };
    const reply = tweak(after, body);
    return typeof reply === "number" ? { ok: false, status: reply, json: async () => ({}) } : { ok: true, status: 200, json: async () => reply };
  }));
  return calls;
}
const collect = (revision: number) => collectHistory(row(revision), "csrf", new AbortController().signal);
afterEach(() => vi.unstubAllGlobals());

it("reads every page and exports 27 revisions in order, with an original reference and no original bytes", async () => {
  const calls = server(27);
  const c = await collect(27);
  expect(calls).toEqual([0, 25]);
  expect(c.complete).toBe(true);
  if (!c.complete) return;
  const pack = historyPackage(c), entries = storedEntries(pack.bytes);
  expect(pack.filename).toBe(`${id}-history.zip`);
  expect(entries.map(e => e.name)).toEqual([`${id}-history.json`, `${id}-history.md`]);
  const json = JSON.parse(new TextDecoder().decode(entries[0].data));
  expect(json).toMatchObject({ schema_version: 1, kind: "butler-document-history", document_id: id, current_revision: 27, revision_count: 27, complete: true, managed_copy: false });
  expect(json.items.map((x: { revision: number }) => x.revision)).toEqual(Array.from({ length: 27 }, (_, i) => i + 1));
  expect(json.items[26]).toMatchObject({ operation: "corrected", snapshot: { title: "Synthetic title 27", content_text: "Synthetic text of revision 27" }, original: { sha256: hash(27), download_filename: `${id}-v27.txt`, included: false } });
  const markdown = new TextDecoder().decode(entries[1].data);
  expect(markdown.indexOf("## Revision 2 ")).toBeGreaterThan(markdown.indexOf("## Revision 1 "));
  expect(markdown.indexOf("## Revision 27 ")).toBeGreaterThan(markdown.indexOf("## Revision 26 "));
  expect(markdown).toContain(hash(27));
  // No identifiers of people, no original payload field, no export time.
  const all = new TextDecoder().decode(entries[0].data) + markdown;
  for (const forbidden of [owner, "actor_id", "owner_id", "original_base64", "exported_at", "checked_at"]) expect(all).not.toContain(forbidden);
});

it("keeps a PDF's extraction summary and derived-text checksum and names its original .pdf", async () => {
  server(1, (_a, body) => ({ ...body, items: [item(1, { filename: "synthetic.pdf", text_origin: "pdf_text", text_sha256: hash(99), extraction: { engine: "poppler-text-v1", version: "25.03.0", status: "ready", pages: 1, page_spans: [{ page: 1, start_line: 1, end_line: 1 }], empty_pages: [] } })] }));
  const c = await collect(1);
  if (!c.complete) throw new Error(c.reason);
  const json = JSON.parse(new TextDecoder().decode(storedEntries(historyPackage(c).bytes)[0].data));
  expect(json.items[0]).toMatchObject({ snapshot: { text_sha256: hash(99), extraction: { status: "ready", pages: 1 } }, original: { download_filename: `${id}-v1.pdf` } });
});

it("renders stored values as inert code that its own text cannot close", async () => {
  server(1, (_a, body) => ({ ...body, items: [item(1, { title: "A `tick` and ``double`` <b>x</b>", content_text: "```\n# not a heading\n````\n<script>source only</script>" })] }));
  const c = await collect(1);
  if (!c.complete) throw new Error(c.reason);
  const markdown = historyMarkdown(c);
  expect(markdown).toContain("- Title: ``` A `tick` and ``double`` <b>x</b> ```");
  expect(markdown).toContain("`````text\n```\n# not a heading\n````\n<script>source only</script>\n`````");
});

it.each([
  ["a gap in the revisions", (_a: number, b: Record<string, unknown>) => ({ ...b, items: [item(1), item(3)], current_revision: 3 }), 3],
  ["a record that changed between pages", (a: number, b: Record<string, unknown>) => (a === 25 ? { ...b, current_revision: 28 } : b), 27],
  ["a page that ends early", (a: number, b: Record<string, unknown>) => (a === 25 ? { ...b, items: [item(26)], current_revision: 27 } : b), 27],
  ["a last revision that is not the open record", (_a: number, b: Record<string, unknown>) => ({ ...b, items: [item(1, { sha256: hash(500) })] }), 1],
  ["a never-ending cursor", (a: number, b: Record<string, unknown>) => ({ ...b, items: Array.from({ length: 25 }, (_, i) => item(a + i + 1)), next_cursor: a + 25, current_revision: 100 }), 100],
])("saves nothing for %s", async (_name, tweak, revision) => {
  server(revision, tweak as never);
  // Malformed pages are rejected by the history reader itself; well-formed but inconsistent ones by the completeness checks.
  const outcome = await collect(revision).then(c => c.complete, () => false);
  expect(outcome).toBe(false);
});

it("saves nothing for a forgotten record and says so", async () => {
  server(2, (_a, body) => ({ ...body, state: "forgotten", items: [{ ...item(1), snapshot: null }, { ...item(2), operation: "forgotten", snapshot: null }] }));
  const c = await collect(2);
  expect(c).toMatchObject({ complete: false, forgotten: true });
});

it("lets a refusal on the second page reject, discarding the first page", async () => {
  server(27, a => (a === 25 ? 503 : ({} as never)));
  vi.mocked(fetch).mockImplementationOnce(async () => ({ ok: true, status: 200, json: async () => ({ schema_version: 1, document_id: id, current_revision: 27, state: "active", items: Array.from({ length: 25 }, (_, i) => item(i + 1)), next_cursor: 25 }) }) as Response);
  await expect(collect(27)).rejects.toMatchObject({ status: 503 });
});
